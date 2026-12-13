"use client";

/**
 * Read-only data adapter for /studio.
 *
 * The vault is the only source of truth for ownership, titles, clips, media and
 * story scores. Local storage is deliberately not read: a cached project is not
 * proof that the signed-in account still owns it.
 *
 * Polling is limited to the one selected task that is still queued/processing.
 * The loop pauses while the tab is hidden, backs off on transient failures,
 * stops permanently on a terminal state or an authorization error, and aborts
 * on selection changes and unmount.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiPath } from "@/lib/apiBase";
import {
  ClipStudioError,
  fetchTaskStatus,
  type ClipBatch,
} from "@/lib/clip-studio-api";
import type { TaskStatus } from "@/types";

export type StudioProjectStatus = "ready" | "processing" | "failed";
export type StudioClipStatus = "ready" | "processing" | "failed";
export type StudioLoadStatus = "idle" | "loading" | "ready" | "empty" | "error";
export type StudioErrorKind = "session" | "forbidden" | "network" | "server" | "unknown";

export interface StudioError {
  kind: StudioErrorKind;
  status: number;
  message: string;
}

export interface StudioCaptionWord {
  text: string;
  /** Source-video seconds, as supplied by the vault. */
  start: number;
  end: number;
  emphasis: boolean;
}

export interface StudioClip {
  clipId: string;
  taskId: string;
  start: number;
  end: number;
  duration: number;
  caption: string;
  viralTitle: string;
  hashtags: string;
  /** Nullable by contract. Never substitute hook or engagement score. */
  storyScore: number | null;
  thumbnailUrl: string | null;
  captionWords: StudioCaptionWord[];
  status: StudioClipStatus;
  createdAt: string | null;
  /** True only for a clip serialized by the vault, which means media exists. */
  fromVault: boolean;
}

export interface StudioProject {
  id: string;
  taskId: string;
  title: string;
  status: StudioProjectStatus;
  taskStatus: TaskStatus;
  progress: number | null;
  stage: string | null;
  queuePosition: number | null;
  clipsReady: number | null;
  clipsTotal: number | null;
  sourceThumbnailUrl: string | null;
  clips: StudioClip[];
  createdAt: string | null;
}

export interface StudioSelection {
  taskId: string;
  clipId: string | null;
}

interface SelectionHint {
  taskId: string | null;
  clipId: string | null;
}

export interface UseStudioProjectOptions {
  enabled: boolean;
  userId: string | null;
  initialTaskId?: string | null;
  initialClipId?: string | null;
}

export interface UseStudioProjectResult {
  status: StudioLoadStatus;
  projects: StudioProject[];
  error: StudioError | null;
  selection: StudioSelection | null;
  selectedProject: StudioProject | null;
  selectedClip: StudioClip | null;
  refreshing: boolean;
  taskError: StudioError | null;
  taskPolling: boolean;
  reload: () => void;
  retryTask: () => void;
  selectClip: (taskId: string, clipId: string) => void;
  selectProject: (taskId: string) => void;
}

const POLL_INTERVAL_MS = 5_000;
const POLL_MAX_BACKOFF_MS = 30_000;
const ACTIVE_TASK_STATUSES: TaskStatus[] = ["queued", "processing"];

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function optionalText(value: unknown): string | null {
  const next = text(value).trim();
  return next || null;
}

function finiteNumber(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return value;
}

function positiveNumber(value: unknown): number | null {
  const next = finiteNumber(value);
  return next !== null && next > 0 ? next : null;
}

function httpUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const next = value.trim();
  return /^https?:\/\//i.test(next) ? next : null;
}

function projectStatus(value: unknown): StudioProjectStatus {
  const raw = text(value).toLowerCase();
  if (raw === "ready" || raw === "complete" || raw === "completed") return "ready";
  if (raw === "failed" || raw === "error") return "failed";
  return "processing";
}

function taskStatus(value: unknown, fallback: StudioProjectStatus): TaskStatus {
  const raw = text(value).toLowerCase();
  if (raw === "queued" || raw === "pending") return "queued";
  if (raw === "processing" || raw === "running" || raw === "rendering") return "processing";
  if (raw === "complete" || raw === "completed" || raw === "ready") return "complete";
  if (raw === "failed" || raw === "error") return "failed";
  if (fallback === "ready") return "complete";
  if (fallback === "failed") return "failed";
  return "processing";
}

function clipStatus(value: unknown, project: StudioProjectStatus, task: TaskStatus): StudioClipStatus {
  const raw = text(value).toLowerCase();
  if (raw === "failed" || raw === "error") return "failed";
  if (raw === "processing" || raw === "queued" || raw === "rendering") return "processing";
  if (raw === "complete" || raw === "completed" || raw === "ready") return "ready";
  if (task === "complete" || project === "ready") return "ready";
  if (task === "failed" || project === "failed") return "failed";
  return "processing";
}

function clampProgress(value: unknown): number | null {
  const next = finiteNumber(value);
  if (next === null) return null;
  return Math.min(100, Math.max(0, next));
}

function normalizeWords(
  raw: unknown,
  start: number,
  end: number,
  caption: string,
): StudioCaptionWord[] {
  if (Array.isArray(raw)) {
    const words: StudioCaptionWord[] = [];
    for (const item of raw) {
      if (!item || typeof item !== "object") continue;
      const record = item as Record<string, unknown>;
      if (record.deleted === true) continue;
      const label = text(record.w) || text(record.word);
      if (!label.trim()) continue;
      const wordStart = finiteNumber(record.start);
      const wordEnd = finiteNumber(record.end);
      if (wordStart === null) continue;
      words.push({
        text: label,
        start: wordStart,
        end: wordEnd !== null && wordEnd >= wordStart ? wordEnd : wordStart,
        emphasis: (finiteNumber(record.emph) ?? 0) > 0,
      });
    }
    if (words.length) {
      return words.sort((a, b) => a.start - b.start);
    }
  }
  const fallback = caption.trim();
  if (!fallback) return [];
  return [{ text: fallback, start, end, emphasis: false }];
}

function normalizeClip(
  raw: Record<string, unknown>,
  project: StudioProjectStatus,
  task: TaskStatus,
  fromVault: boolean,
): StudioClip | null {
  const clipId = text(raw.clip_id).trim();
  if (!clipId) return null;

  const start = finiteNumber(raw.start) ?? 0;
  const end = finiteNumber(raw.end) ?? start;
  const duration =
    positiveNumber(raw.duration_s) ??
    (end > start ? end - start : 0);
  const caption = text(raw.caption);
  const storyScore = finiteNumber(raw.story_score);
  const cloudThumb =
    httpUrl(raw.thumb_storage_url) ??
    httpUrl(raw.thumbnail_url);
  const thumbnailUrl =
    cloudThumb ??
    apiPath(`/thumbnail/${encodeURIComponent(clipId)}`);

  return {
    clipId,
    taskId: text(raw.task_id).trim(),
    start,
    end,
    duration,
    caption,
    viralTitle: text(raw.viral_title),
    hashtags: text(raw.hashtags),
    storyScore,
    thumbnailUrl,
    captionWords: normalizeWords(raw.caption_words, start, end, caption),
    // A clip serialized by the vault has a durable media record. A clip that
    // only exists in a task-status payload is usable only when it is complete.
    status: fromVault ? "ready" : clipStatus(raw.status, project, task),
    createdAt: optionalText(raw.created_at),
    fromVault,
  };
}

function normalizeProject(raw: unknown): StudioProject | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const taskId = text(item.task_id).trim();
  if (!taskId) return null;

  const status = projectStatus(item.status);
  const task = taskStatus(item.task_status, status);
  const clips = Array.isArray(item.clips)
    ? item.clips
        .filter((clip): clip is Record<string, unknown> => Boolean(clip && typeof clip === "object"))
        .map((clip) => {
          const normalized = normalizeClip(clip, status, task, true);
          return normalized && !normalized.taskId
            ? { ...normalized, taskId }
            : normalized;
        })
        .filter((clip): clip is StudioClip => clip !== null)
        .sort((a, b) => a.start - b.start)
    : [];

  return {
    id: text(item.id).trim() || `task-${taskId}`,
    taskId,
    title: text(item.title).trim() || "Untitled project",
    status,
    taskStatus: task,
    progress: clampProgress(item.progress),
    stage: optionalText(item.current_step) ?? optionalText(item.step_name),
    queuePosition: finiteNumber(item.queue_position),
    clipsReady: finiteNumber(item.clips_ready),
    clipsTotal: finiteNumber(item.clips_total),
    sourceThumbnailUrl: httpUrl(item.source_thumbnail_url),
    clips,
    createdAt: optionalText(item.created_at),
  };
}

function applyTaskBatch(
  projects: StudioProject[],
  taskId: string,
  batch: ClipBatch,
): StudioProject[] {
  return projects.map((project) => {
    if (project.taskId !== taskId) return project;

    const nextTaskStatus = taskStatus(batch.status, project.status);
    const nextStatus: StudioProjectStatus =
      nextTaskStatus === "complete"
        ? "ready"
        : nextTaskStatus === "failed"
          ? "failed"
          : "processing";
    const byId = new Map(project.clips.map((clip) => [clip.clipId, clip]));

    for (const raw of batch.clips ?? []) {
      if (!raw || typeof raw !== "object") continue;
      const record = raw as unknown as Record<string, unknown>;
      const clipId = text(record.clip_id).trim();
      if (!clipId) continue;
      const existing = byId.get(clipId);
      if (existing) {
        byId.set(clipId, {
          ...existing,
          status: existing.fromVault
            ? "ready"
            : nextTaskStatus === "complete"
              ? "ready"
              : nextTaskStatus === "failed"
                ? "failed"
                : "processing",
        });
        continue;
      }
      const incoming = normalizeClip(record, nextStatus, nextTaskStatus, false);
      if (incoming) {
        // A task-status clip without vault media is not proof that a playable
        // render exists. Keep it in the processing lane until the task reaches
        // a terminal state or the vault serializes it.
        byId.set(clipId, {
          ...incoming,
          taskId: incoming.taskId || taskId,
          status:
            nextTaskStatus === "complete"
              ? "ready"
              : nextTaskStatus === "failed"
                ? "failed"
                : "processing",
        });
      }
    }

    return {
      ...project,
      status: nextStatus,
      taskStatus: nextTaskStatus,
      progress:
        clampProgress(batch.progress) ?? project.progress,
      stage:
        optionalText(batch.step_name) ??
        optionalText(batch.current_step) ??
        project.stage,
      queuePosition:
        finiteNumber(batch.queue_position) ?? project.queuePosition,
      clipsReady:
        finiteNumber(batch.clips_ready) ?? project.clipsReady,
      clipsTotal:
        finiteNumber(batch.clips_total) ?? project.clipsTotal,
      clips: [...byId.values()].sort((a, b) => a.start - b.start),
    };
  });
}

function selectionFor(
  projects: StudioProject[],
  hint: SelectionHint | null,
): { project: StudioProject; clip: StudioClip | null } | null {
  if (!projects.length) return null;

  if (hint?.taskId) {
    const project = projects.find((candidate) => candidate.taskId === hint.taskId);
    if (project) {
      const requested = hint.clipId
        ? project.clips.find((clip) => clip.clipId === hint.clipId)
        : undefined;
      return { project, clip: requested ?? project.clips[0] ?? null };
    }
  }

  if (hint?.clipId) {
    for (const project of projects) {
      const clip = project.clips.find((candidate) => candidate.clipId === hint.clipId);
      if (clip) return { project, clip };
    }
  }

  const withClips = projects.find((project) => project.clips.length > 0) ?? projects[0];
  return { project: withClips, clip: withClips.clips[0] ?? null };
}

function errorFromStatus(status: number, message?: string): StudioError {
  if (status === 401) {
    return { kind: "session", status, message: "Your session expired. Sign in again to open your vault." };
  }
  if (status === 403) {
    return { kind: "forbidden", status, message: "This account doesn't have access to that vault." };
  }
  if (status === 0 || status >= 500 || status === 429 || status === 408) {
    return {
      kind: status === 0 ? "network" : "server",
      status,
      message: message || "RelatiV's vault service is unavailable right now.",
    };
  }
  return { kind: "unknown", status, message: message || "Could not load your clip vault." };
}

function errorFromUnknown(error: unknown): StudioError {
  if (error instanceof ClipStudioError) {
    return errorFromStatus(error.status, error.message);
  }
  if (error instanceof Error) {
    return errorFromStatus(0, error.message);
  }
  return errorFromStatus(0);
}

function detailFromBody(body: unknown): string | undefined {
  if (!body || typeof body !== "object") return undefined;
  const record = body as Record<string, unknown>;
  if (typeof record.detail === "string") return record.detail;
  if (record.detail && typeof record.detail === "object") {
    const detail = record.detail as Record<string, unknown>;
    if (typeof detail.message === "string") return detail.message;
  }
  if (typeof record.error === "string") return record.error;
  return undefined;
}

async function readVault(signal: AbortSignal): Promise<StudioProject[]> {
  const response = await fetch(apiPath("/api/v1/vault"), {
    credentials: "include",
    cache: "no-store",
    signal,
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ClipStudioError(response.status, detailFromBody(body) ?? `Request failed (HTTP ${response.status})`);
  }
  if (!body || typeof body !== "object" || !Array.isArray((body as { projects?: unknown }).projects)) {
    throw new ClipStudioError(response.status, "The vault returned an unexpected response.");
  }
  const projects = ((body as { projects: unknown[] }).projects
    .map((item) => normalizeProject(item))
    .filter((item): item is StudioProject => item !== null));

  const byTask = new Map<string, StudioProject>();
  for (const project of projects) {
    if (!byTask.has(project.taskId)) byTask.set(project.taskId, project);
  }
  return [...byTask.values()];
}

export function useStudioProject({
  enabled,
  userId,
  initialTaskId,
  initialClipId,
}: UseStudioProjectOptions): UseStudioProjectResult {
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [status, setStatus] = useState<StudioLoadStatus>("idle");
  const [error, setError] = useState<StudioError | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [taskError, setTaskError] = useState<StudioError | null>(null);
  const [taskPolling, setTaskPolling] = useState(false);
  const [taskRetryToken, setTaskRetryToken] = useState(0);

  const [hint, setHint] = useState<SelectionHint | null>(() => {
    if (!initialTaskId && !initialClipId) return null;
    return {
      taskId: initialTaskId?.trim() || null,
      clipId: initialClipId?.trim() || null,
    };
  });

  const generationRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const projectsRef = useRef<StudioProject[]>([]);

  useEffect(() => {
    projectsRef.current = projects;
  }, [projects]);

  const load = useCallback(
    async ({ preserve = false }: { preserve?: boolean } = {}) => {
      if (!enabled || !userId) return;
      const generation = generationRef.current + 1;
      generationRef.current = generation;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      if (preserve) {
        setRefreshing(true);
      } else {
        setStatus("loading");
      }

      try {
        const next = await readVault(controller.signal);
        if (controller.signal.aborted || generationRef.current !== generation) return;
        setProjects(next);
        setError(null);
        setStatus(next.length ? "ready" : "empty");
      } catch (reason) {
        if (controller.signal.aborted || generationRef.current !== generation) return;
        const nextError = errorFromUnknown(reason);
        setError(nextError);
        if (preserve && projectsRef.current.length > 0) {
          setStatus("ready");
        } else {
          setProjects([]);
          setStatus("error");
        }
      } finally {
        if (generationRef.current === generation) setRefreshing(false);
      }
    },
    [enabled, userId],
  );

  const reloadRef = useRef(load);
  useEffect(() => {
    reloadRef.current = load;
  }, [load]);

  useEffect(() => {
    generationRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;

    if (!enabled || !userId) {
      const timer = window.setTimeout(() => {
        setProjects([]);
        setStatus("idle");
        setError(null);
        setTaskError(null);
        setTaskPolling(false);
      }, 0);
      return () => window.clearTimeout(timer);
    }

    // Account changes must never inherit rows from the previous session.
    const timer = window.setTimeout(() => {
      setProjects([]);
      setStatus("loading");
      setError(null);
      setTaskError(null);
      void load();
    }, 0);

    return () => {
      window.clearTimeout(timer);
      generationRef.current += 1;
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, [enabled, userId, load]);

  const resolved = useMemo(() => selectionFor(projects, hint), [projects, hint]);

  const selection = useMemo<StudioSelection | null>(() => {
    if (!resolved) return null;
    return {
      taskId: resolved.project.taskId,
      clipId: resolved.clip?.clipId ?? null,
    };
  }, [resolved]);

  const activeTaskId =
    resolved && ACTIVE_TASK_STATUSES.includes(resolved.project.taskStatus)
      ? resolved.project.taskId
      : null;

  const pollTaskId = activeTaskId;

  useEffect(() => {
    if (!enabled || !pollTaskId) return;

    let cancelled = false;
    let timer: number | undefined;
    let controller: AbortController | null = null;
    let failures = 0;
    let stopped = false;

    const schedule = (delay: number) => {
      if (cancelled || stopped) return;
      timer = window.setTimeout(() => void poll(), delay);
    };

    const poll = async () => {
      if (cancelled || stopped || controller) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;

      const activeController = new AbortController();
      controller = activeController;
      setTaskPolling(true);
      try {
        const batch = await fetchTaskStatus(pollTaskId, activeController.signal);
        if (cancelled || stopped) return;
        failures = 0;
        setTaskError(null);
        setProjects((current) => applyTaskBatch(current, pollTaskId, batch));

        const batchStatus = taskStatus(batch.status, "processing");
        if (batchStatus === "complete" || batchStatus === "failed") {
          stopped = true;
          setTaskPolling(false);
          void reloadRef.current({ preserve: true });
          return;
        }
        schedule(POLL_INTERVAL_MS);
      } catch (reason) {
        if (cancelled || stopped || activeController.signal.aborted) return;
        const nextError = errorFromUnknown(reason);
        setTaskError(nextError);
        if (
          nextError.status === 401 ||
          nextError.status === 403 ||
          nextError.status === 404
        ) {
          stopped = true;
          setTaskPolling(false);
          return;
        }
        failures += 1;
        schedule(Math.min(POLL_MAX_BACKOFF_MS, POLL_INTERVAL_MS * 2 ** Math.min(failures, 3)));
      } finally {
        if (!cancelled) setTaskPolling(false);
        if (controller === activeController) controller = null;
      }
    };

    const onVisibility = () => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        if (cancelled || stopped || controller) return;
        if (timer !== undefined) {
          window.clearTimeout(timer);
          timer = undefined;
        }
        void poll();
        return;
      }
      if (timer !== undefined) {
        window.clearTimeout(timer);
        timer = undefined;
      }
      controller?.abort();
      controller = null;
      setTaskPolling(false);
    };

    void poll();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled, pollTaskId, taskRetryToken]);

  const selectClip = useCallback((taskId: string, clipId: string) => {
    setTaskError(null);
    setHint({ taskId, clipId });
  }, []);

  const selectProject = useCallback((taskId: string) => {
    setTaskError(null);
    setHint({ taskId, clipId: null });
  }, []);

  const reload = useCallback(() => {
    void load({ preserve: projectsRef.current.length > 0 });
  }, [load]);

  const retryTask = useCallback(() => {
    setTaskError(null);
    setTaskRetryToken((value) => value + 1);
  }, []);

  return {
    status,
    projects,
    error,
    selection,
    selectedProject: resolved?.project ?? null,
    selectedClip: resolved?.clip ?? null,
    refreshing,
    taskError,
    taskPolling: Boolean(pollTaskId) && taskPolling,
    reload,
    retryTask,
    selectClip,
    selectProject,
  };
}
