/**
 * Browser client for the edit document, preference signals and the single
 * final render. Endpoints are the additive edit-engine contract (§4/§5 of the
 * brief); every call has a documented fallback so the GUI keeps working while
 * the backend lands the new routes.
 */

import type {
  Clip,
  FormatAnalyzeResponse,
  FormatApplyResponse,
  FormatBlueprint,
  FormatTaskStatusResponse,
} from "@/types";
import type { ClipRemakePayload } from "@/types/editor";
import { apiPath } from "./apiBase";
import { normalizeMediaUrl } from "./media-url";
import {
  analyzeReferenceFormat,
  applyCopiedFormatToRun,
  getFormatTaskStatus,
  remakeClip,
} from "./api";
import { captionStyleFor } from "./edit-composition";
import type { EditDocument } from "./edit-document";
import type { EditAccess, EditBrief, EditEffort, EditTier } from "./edit-brief";

export type {
  FormatAnalyzeResponse,
  FormatApplyResponse,
  FormatBlueprint,
  FormatTaskStatusResponse,
};
export { analyzeReferenceFormat, applyCopiedFormatToRun, getFormatTaskStatus };

const EDIT_DOC_PATHS = (clipId: string) => [
  `/api/v1/edit/${encodeURIComponent(clipId)}`,
  `/api/v1/clips/${encodeURIComponent(clipId)}/edit`,
];

export interface EditFetchResult {
  ok: boolean;
  status: number;
  doc?: unknown;
  sourceUrl?: string;
  sourceAvailable?: boolean;
  sfxUrls?: Record<string, string>;
  stages?: Array<{ name?: string; stage?: string; at?: string | number }>;
}

export function normalizeEditMediaUrl(raw?: string | null): string | null {
  const trimmed = typeof raw === "string" ? raw.trim() : "";
  if (!trimmed) return null;
  if (/^(blob:|data:)/i.test(trimmed)) return trimmed;
  if (/^https?:\/\//i.test(trimmed)) {
    return typeof window !== "undefined" ? normalizeMediaUrl(trimmed, window.location.origin) : trimmed;
  }
  if (trimmed.startsWith("/api/proxy/")) return trimmed;
  if (
    trimmed.startsWith("/api/") ||
    trimmed.startsWith("/download/") ||
    trimmed.startsWith("/thumbnail/")
  ) {
    return apiPath(trimmed);
  }
  if (trimmed.startsWith("/videos/") || trimmed.startsWith("/demo/")) {
    return trimmed;
  }
  return null;
}

export function isBrowserPlayableSourceUrl(raw?: string | null): boolean {
  return normalizeEditMediaUrl(raw) !== null;
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

export async function fetchEditDocument(clipId: string): Promise<EditFetchResult> {
  let lastStatus = 0;
  for (const path of EDIT_DOC_PATHS(clipId)) {
    try {
      const response = await fetch(apiPath(path), {
        credentials: "include",
        cache: "no-store",
        signal: AbortSignal.timeout(12_000),
      });
      lastStatus = response.status;
      if (response.ok) {
        const body = await readJson(response);
        if (body && typeof body === "object" && !Array.isArray(body)) {
          const record = body as Record<string, unknown>;
          const doc = record.edit && typeof record.edit === "object" ? record.edit : record;
          const sourceUrl =
            typeof record.source_url === "string" && record.source_url.trim()
              ? record.source_url.trim()
              : typeof record.clean_source_url === "string" && record.clean_source_url.trim()
                ? record.clean_source_url.trim()
                : undefined;
          const stages = Array.isArray(record.stages)
            ? (record.stages as Array<{ name?: string; stage?: string; at?: string | number }>)
            : undefined;
          const sfxUrls: Record<string, string> = {};
          if (record.sfx_urls && typeof record.sfx_urls === "object") {
            for (const [id, raw] of Object.entries(record.sfx_urls)) {
              const url = normalizeEditMediaUrl(raw);
              if (url) sfxUrls[id] = url;
            }
          }
          return {
            ok: true, status: response.status, doc, sourceUrl, stages, sfxUrls,
            sourceAvailable: typeof record.source_available === "boolean" ? record.source_available : undefined,
          };
        }
      }
      // Only an explicit 404/405 means "this route is absent"; try the alias.
      if (response.status !== 404 && response.status !== 405) break;
    } catch {
      lastStatus = 0;
      break;
    }
  }
  return { ok: false, status: lastStatus };
}

export async function resolveEditCleanSource(
  clipId: string,
  fetchResult: Pick<EditFetchResult, "ok" | "sourceUrl" | "sourceAvailable">,
  doc?: Pick<EditDocument, "source"> | null,
): Promise<string | null> {
  if (fetchResult.sourceAvailable === false) return null;
  const fromPayload = normalizeEditMediaUrl(fetchResult.sourceUrl);
  if (fromPayload) return fromPayload;

  const fromDoc = normalizeEditMediaUrl(doc?.source?.proxy_path);
  if (fromDoc) return fromDoc;

  if (!fetchResult.ok || !clipId) return null;

  const endpoint = apiPath(`/api/v1/edit/${encodeURIComponent(clipId)}/source`);
  try {
    const head = await fetch(endpoint, {
      method: "HEAD",
      credentials: "include",
      cache: "no-store",
      signal: AbortSignal.timeout(5_000),
    });
    if (head.ok || head.status === 206) return endpoint;
    if (head.status !== 405) return null;

    const ac = new AbortController();
    const timer = typeof window !== "undefined" ? window.setTimeout(() => ac.abort(), 5_000) : null;
    try {
      const probe = await fetch(endpoint, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers: { Range: "bytes=0-0" },
        signal: ac.signal,
      });
      ac.abort();
      if (probe.ok || probe.status === 206) return endpoint;
    } finally {
      if (timer !== null) window.clearTimeout(timer);
    }
  } catch {
    return null;
  }
  return null;
}

export interface RenderExportResult {
  jobId: string;
  endpoint: string;
  fallback: boolean;
  downloadUrl?: string;
}

export interface EditRenderStatus {
  job_id: string;
  status: string;
  progress?: number | null;
  error?: string | null;
  download_url?: string | null;
  output_path?: string | null;
  reused?: boolean;
}

export function isEditRenderComplete(status?: string | null): boolean {
  const norm = (status || "").toLowerCase();
  return norm === "complete" || norm === "completed" || norm === "done" || norm === "succeeded";
}

export function isEditRenderFailed(status?: string | null): boolean {
  const norm = (status || "").toLowerCase();
  return norm === "failed" || norm === "error" || norm === "cancelled";
}

export function editRenderDownloadUrl(jobId: string, serverDownloadUrl?: string | null): string {
  const fallback = apiPath(`/api/v1/edit/renders/${encodeURIComponent(jobId)}/download`);
  const trimmed = typeof serverDownloadUrl === "string" ? serverDownloadUrl.trim() : "";
  if (!trimmed) return fallback;
  if (/^https?:\/\//i.test(trimmed)) return normalizeEditMediaUrl(trimmed) || fallback;
  if (trimmed.endsWith("/download")) {
    return trimmed.startsWith("/api/proxy/") ? trimmed : apiPath(trimmed.startsWith("/") ? trimmed : `/${trimmed}`);
  }
  return fallback;
}

export async function fetchEditRenderStatus(jobId: string): Promise<EditRenderStatus> {
  const response = await fetch(apiPath(`/api/v1/edit/renders/${encodeURIComponent(jobId)}`), {
    credentials: "include",
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") {
    throw new Error("Render status returned no data.");
  }
  const record = body as Record<string, unknown>;
  return {
    job_id: typeof record.job_id === "string" ? record.job_id : jobId,
    status: typeof record.status === "string" ? record.status : "queued",
    progress: typeof record.progress === "number" ? record.progress : null,
    error: typeof record.error === "string" && record.error.trim() ? record.error.trim() : null,
    download_url: typeof record.download_mp4_url === "string" ? record.download_mp4_url
      : typeof record.download_url === "string" ? record.download_url : null,
    output_path: typeof record.output_path === "string" ? record.output_path : null,
    reused: typeof record.reused === "boolean" ? record.reused : undefined,
  };
}

/** Poll sequentially so a late response cannot overwrite a terminal status. */
export function watchEditRender(jobId: string, update: (value: EditRenderStatus) => void) {
  let stopped = false;
  let timer: number | undefined;
  let failures = 0;
  const poll = async () => {
    try {
      const next = await fetchEditRenderStatus(jobId);
      if (stopped) return;
      failures = 0;
      update(next);
      if (isEditRenderComplete(next.status) || isEditRenderFailed(next.status)) return;
    } catch (error) {
      if (stopped) return;
      if (++failures >= 3) {
        update({
          job_id: jobId, status: "failed",
          error: error instanceof Error ? error.message : "Could not check render status.",
        });
        return;
      }
    }
    timer = window.setTimeout(poll, 2000);
  };
  void poll();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
  };
}

export function idempotencyKeyFor(clipId: string, doc: EditDocument): string {
  const payload = JSON.stringify(doc);
  let hash = 2166136261;
  for (let index = 0; index < payload.length; index += 1) {
    hash ^= payload.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return `${clipId}:${(hash >>> 0).toString(16)}`;
}

function renderLayoutFor(doc: EditDocument): ClipRemakePayload["layout"] {
  const type = doc.layout_segments[0]?.type;
  if (type === "stack_2" || type === "stack_n") return "split_stack";
  if (type === "blur_fit") return "blur_fit";
  return "auto_face";
}

function legacyPresetForStyle(styleId?: string): ClipRemakePayload["caption_style"]["preset"] {
  switch (styleId) {
    case "p1":
    case "hormozi":
      return "hormozi";
    case "p2":
    case "karaoke":
      return "karaoke";
    case "p3":
    case "clean":
      return "minimal";
    case "beast":
    case "minimal":
    case "neon":
      return styleId;
    default:
      return "hormozi";
  }
}

/**
 * Fallback payload for the existing POST /api/v1/clips/{id}/remake endpoint.
 * It is only used when the edit-engine render route returns 404/405/501.
 */
export function deriveRemakePayload(doc: EditDocument, styleId?: string): ClipRemakePayload {
  const effectiveId = styleId || doc.meta?.style_overrides?.style || doc.style;
  const style = captionStyleFor(null, effectiveId);
  const preset = legacyPresetForStyle(effectiveId);
  return {
    start: 0,
    end: Math.max(0.5, doc.duration),
    caption_style: {
      preset,
      font: style.id === "hormozi" || style.id === "p1" ? "Montserrat" : "Inter",
      font_size: Math.min(64, Math.max(24, Math.round(style.fontSize * 0.55))),
      primary_color: style.color,
      highlight_color: style.emphasisColor,
      stroke_color: "#000000",
      stroke_width: style.id === "clean" || style.id === "p3" ? 0 : 4,
      position: "bottom",
      uppercase: style.uppercase,
      max_words_per_screen: 3,
    },
    words: doc.captions.flatMap((caption) =>
      caption.words.map((word, index) => ({
        w: word.w,
        start: word.t0,
        end: word.t1,
        emph: caption.emphasis.includes(index) ? 1 : 0,
        deleted: false,
      })),
    ),
    layout: renderLayoutFor(doc),
  };
}

function extractJobId(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const record = body as Record<string, unknown>;
  for (const key of ["job_id", "render_id", "id", "task_id"]) {
    const value = record[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return null;
}

/**
 * Ask the backend for exactly one final render. The in-flight state is guarded
 * by the caller; an idempotency key makes a retried request safe.
 */
export async function exportEditRender(
  clip: Clip,
  doc: EditDocument,
  options: { styleId?: string; idempotencyKey: string; allowFallback?: boolean; requireRemotion?: boolean },
): Promise<RenderExportResult> {
  const allowFallback = !options.requireRemotion && (options.allowFallback ?? true);
  try {
    const response = await fetch(apiPath(`/api/v1/edit/${encodeURIComponent(clip.clip_id)}/render`), {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        edit: doc,
        ...(options.requireRemotion ? { require_remotion: true } : {}),
        idempotency_key: options.idempotencyKey,
        schema_version: doc.meta?.schema_version ?? "1.0.0",
      }),
      signal: AbortSignal.timeout(60_000),
    });
    if (response.ok) {
      const body = await readJson(response);
      const jobId = extractJobId(body);
      if (jobId) {
        const record = body as Record<string, unknown>;
        return {
          jobId,
          endpoint: "edit/render",
          fallback: false,
          ...(typeof record.download_url === "string" ? { downloadUrl: record.download_url } : {}),
        };
      }
      throw new Error("Render queued but the backend returned no job id.");
    }
    if (!allowFallback || ![404, 405, 501].includes(response.status)) {
      const body = await readJson(response);
      const detail =
        body && typeof body === "object" && "detail" in body
          ? String((body as Record<string, unknown>).detail)
          : `Render request failed (HTTP ${response.status})`;
      throw new Error(detail);
    }
  } catch (error) {
    // A network failure should not silently trigger a different renderer:
    // only an absent route falls through to the legacy remake endpoint.
    if (!allowFallback || (error instanceof Error && !/HTTP 404|HTTP 405|HTTP 501|Failed to fetch|NetworkError/i.test(error.message))) {
      throw error;
    }
  }

  const data = await remakeClip(clip.clip_id, deriveRemakePayload(doc, options.styleId));
  const jobId = extractJobId(data) || "remake";
  return {
    jobId,
    endpoint: "clips/remake",
    fallback: true,
    ...(typeof data.download_url === "string" ? { downloadUrl: data.download_url } : {}),
  };
}


/* ------------------------------------------------------------------------- */
/* Edit workspace: access + briefs                                           */
/* ------------------------------------------------------------------------- */

export interface EditBriefInput {
  prompt: string;
  tier?: EditTier;
  effort?: EditEffort;
  sourceUrl?: string | null;
  referenceUrl?: string | null;
  referenceName?: string | null;
  projectId?: string | null;
  clipId?: string | null;
}

async function errorDetail(response: Response): Promise<string> {
  const body = await readJson(response);
  if (body && typeof body === "object" && "detail" in body) {
    return String((body as Record<string, unknown>).detail);
  }
  return `Request failed (HTTP ${response.status})`;
}

export async function fetchEditAccess(): Promise<EditAccess> {
  const response = await fetch(apiPath("/api/v1/edit/access"), {
    credentials: "include",
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") throw new Error("Access check returned no data.");
  return body as EditAccess;
}

function asBrief(value: unknown): EditBrief | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  if (typeof record.prompt !== "string" || !record.prompt.trim()) return null;
  return {
    id: typeof record.id === "string" ? record.id : "",
    prompt: record.prompt,
    tier: record.tier === "pro" ? "pro" : "go",
    effort: record.effort === "high" || record.effort === "low" ? record.effort : "medium",
    source_url: typeof record.source_url === "string" ? record.source_url : null,
    reference_url: typeof record.reference_url === "string" ? record.reference_url : null,
    reference_name: typeof record.reference_name === "string" ? record.reference_name : null,
    project_id: typeof record.project_id === "string" ? record.project_id : null,
    clip_id: typeof record.clip_id === "string" ? record.clip_id : null,
    created_at: typeof record.created_at === "string" ? record.created_at : new Date().toISOString(),
    status: record.status === "queued" || record.status === "sent" ? record.status : "draft",
  };
}

export async function fetchEditBriefs(): Promise<EditBrief[]> {
  const response = await fetch(apiPath("/api/v1/edit/briefs"), {
    credentials: "include",
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  const list = body && typeof body === "object" ? (body as Record<string, unknown>).briefs : null;
  if (!Array.isArray(list)) return [];
  return list.map(asBrief).filter((brief): brief is EditBrief => Boolean(brief));
}

export async function createEditBrief(input: EditBriefInput): Promise<EditBrief> {
  const response = await fetch(apiPath("/api/v1/edit/briefs"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      prompt: input.prompt,
      tier: input.tier,
      effort: input.effort,
      source_url: input.sourceUrl || null,
      reference_url: input.referenceUrl || null,
      reference_name: input.referenceName || null,
      project_id: input.projectId || null,
      clip_id: input.clipId || null,
    }),
    signal: AbortSignal.timeout(15_000),
  });
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  const brief = body && typeof body === "object" ? asBrief((body as Record<string, unknown>).brief) : null;
  if (!brief) throw new Error("The brief was saved but the response was unreadable.");
  return brief;
}

/* ------------------------------------------------------------------------- */
/* Correction ledger (docs/EDIT-PIVOT.md §2)                                 */
/* ------------------------------------------------------------------------- */

export interface EditCorrectionPayload {
  /** Saved document before the creator's change. Send with `after`. */
  before?: object;
  /** Saved document after the change. */
  after?: object;
  /** Explicit events when a document pair is not available. */
  events?: Array<Record<string, unknown>>;
  actor?: "user" | "model" | "system";
  run_id?: string;
}

export interface EditCorrectionAck {
  count: number;
  kinds: Record<string, number>;
}

export async function recordEditCorrections(
  clipId: string,
  payload: EditCorrectionPayload,
): Promise<EditCorrectionAck> {
  const response = await fetch(
    apiPath(`/api/v1/edit/${encodeURIComponent(clipId)}/corrections`),
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(15_000),
    },
  );
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  const record = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const kinds =
    record.kinds && typeof record.kinds === "object"
      ? (record.kinds as Record<string, number>)
      : {};
  return { count: Number(record.count) || 0, kinds };
}

/** Non-edit signals: a finished export, an accepted cut, a rejected cut. */
export async function recordEditSignal(
  clipId: string,
  kind: "export" | "accept" | "reject",
): Promise<EditCorrectionAck> {
  return recordEditCorrections(clipId, {
    events: [{ kind, t_on_timeline: 0 }],
  });
}

/* ------------------------------------------------------------------------- */
/* Look audition, density, range edits & undo (Slice 2/3/4)                  */
/* ------------------------------------------------------------------------- */

export type EditLookName = "original" | "quiet" | "illustrated";

export interface AuditionVariant {
  look: EditLookName;
  label?: string;
  density: number;
  document: EditDocument;
}

export interface AuditionResponse {
  run_id: string;
  passage: { t0: number; t1: number; reason?: string };
  variants: AuditionVariant[];
}

export interface RangeEditPayload {
  t0: number;
  t1: number;
  look?: EditLookName;
  density?: number;
  label?: string;
  push_history?: boolean;
}

export interface RangeEditResponse {
  run_id: string;
  document: EditDocument;
  history_depth?: number;
}

export interface EditHistoryResponse {
  run_id: string;
  snapshots: Array<{ index: number; label?: string; created_at?: string }>;
}

const DENSITY_DROP_ORDER = ["gfx_list_reveal", "gfx_kinetic_stat", "gfx_chapter_card"] as const;

/**
 * Pure client-side Look + density + accessibility filter so Studio previews
 * update immediately even in demo/offline mode or before a server round-trip.
 */
export function applyLocalLookAndDensity(
  doc: EditDocument,
  options: {
    look?: EditLookName;
    density?: number;
    reducedMotion?: boolean;
    muteDecorativeSfx?: boolean;
  },
): EditDocument {
  const look = options.look ?? "illustrated";
  const defaultDensity = look === "original" ? 0 : look === "quiet" ? 0.45 : 1;
  const density = Math.max(0, Math.min(1, options.density ?? defaultDensity));
  const rawOverrides = (doc.meta?.style_overrides || {}) as Record<string, unknown>;
  const existingGraphics = Array.isArray(rawOverrides.graphics)
    ? [...rawOverrides.graphics]
    : [];

  let filteredGraphics = existingGraphics;
  if (density <= 0) {
    filteredGraphics = [];
  } else if (density < 1 && existingGraphics.length > 0) {
    const targetCount = Math.max(1, Math.round(existingGraphics.length * density));
    const dropped = new Set<string>();
    const byDropPriority = [...existingGraphics].sort((a, b) => {
      const ia = DENSITY_DROP_ORDER.indexOf(a.spec_id as (typeof DENSITY_DROP_ORDER)[number]);
      const ib = DENSITY_DROP_ORDER.indexOf(b.spec_id as (typeof DENSITY_DROP_ORDER)[number]);
      const ra = ia === -1 ? 99 : ia;
      const rb = ib === -1 ? 99 : ib;
      return ra - rb;
    });
    for (const cue of byDropPriority) {
      if (existingGraphics.length - dropped.size <= targetCount) break;
      dropped.add(cue.id);
    }
    filteredGraphics = existingGraphics.filter((cue) => !dropped.has(cue.id));
  }

  const reducedMotion = Boolean(options.reducedMotion);
  const muteSfx = Boolean(options.muteDecorativeSfx);

  return {
    ...doc,
    fx: reducedMotion ? doc.fx.filter((item) => item.type !== "punch_zoom" && item.type !== "shake") : doc.fx,
    sfx: muteSfx ? [] : doc.sfx,
    meta: {
      ...(doc.meta || {}),
      style_overrides: {
        ...rawOverrides,
        look,
        density,
        reduced_motion: reducedMotion,
        mute_decorative_sfx: muteSfx,
        graphics: filteredGraphics,
      },
    },
  };
}

export async function auditionEditRun(
  runId: string,
  opts?: { t0?: number; t1?: number; looks?: EditLookName[] },
): Promise<AuditionResponse> {
  const response = await fetch(
    apiPath(`/api/v1/edit/runs/${encodeURIComponent(runId)}/audition`),
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(opts ?? {}),
      signal: AbortSignal.timeout(20_000),
    },
  );
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") throw new Error("Audition returned no data.");
  return body as AuditionResponse;
}

export async function applyRangeEdit(
  runId: string,
  payload: RangeEditPayload,
): Promise<RangeEditResponse> {
  const response = await fetch(
    apiPath(`/api/v1/edit/runs/${encodeURIComponent(runId)}/range-edit`),
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(20_000),
    },
  );
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") throw new Error("Range edit returned no data.");
  return body as RangeEditResponse;
}

export async function undoEditRun(runId: string): Promise<RangeEditResponse> {
  const response = await fetch(
    apiPath(`/api/v1/edit/runs/${encodeURIComponent(runId)}/undo`),
    {
      method: "POST",
      credentials: "include",
      signal: AbortSignal.timeout(15_000),
    },
  );
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") throw new Error("Undo returned no data.");
  return body as RangeEditResponse;
}

export async function fetchEditRunHistory(runId: string): Promise<EditHistoryResponse> {
  const response = await fetch(
    apiPath(`/api/v1/edit/runs/${encodeURIComponent(runId)}/history`),
    {
      credentials: "include",
      cache: "no-store",
      signal: AbortSignal.timeout(12_000),
    },
  );
  if (!response.ok) throw new Error(await errorDetail(response));
  const body = await readJson(response);
  if (!body || typeof body !== "object") throw new Error("History returned no data.");
  return body as EditHistoryResponse;
}
