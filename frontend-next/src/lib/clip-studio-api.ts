import { apiPath } from "@/lib/apiBase";
import type { Clip, StatusResponse } from "@/types";
import type { ClipRemakePayload } from "@/types/editor";
import { deriveRemakePayload, idempotencyKeyFor, type EditFetchResult, type RenderExportResult } from "./edit-api";
import type { EditDocument } from "./edit-document";
import type { FeedbackPayload as BaseFeedbackPayload, FeedbackResponse } from "./feedback";
import { normalizeMediaUrl } from "./media-url";

export type { ClipRemakePayload, EditDocument, EditFetchResult, FeedbackResponse, RenderExportResult };

type ClipData = Pick<Clip, "clip_id" | "caption" | "viral_title" | "hashtags" | "start" | "end" |
  "duration_s" | "thumbnail_url" | "download_url" | "engagement_score" | "hook_score" | "story_score">;

export interface ClipSummary extends ClipData {
  duration: number;
  score: number | null;
  status: string;
}

export interface ClipBatch extends Omit<StatusResponse, "clips"> {
  clips: ClipSummary[];
  queue_position?: number | null;
  created_at?: string | null;
}

export type FeedbackReason = "hook_bad" | "face_track_bad" | "no_context" | "captions_bad" | "length_bad" | "other";
export interface FeedbackPayload extends BaseFeedbackPayload {
  reason_codes?: FeedbackReason[];
}

export interface DownloadTicket {
  url: string;
  expires_in: number;
}

export interface RemakeResult {
  status: string;
  render_id: string;
  download_url: string;
  thumbnail_url: string;
  credits_remaining: number;
  clip: ClipSummary;
}

export class ClipStudioError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
    this.name = "ClipStudioError";
  }
}

async function request<Result>(path: string, body?: unknown, signal?: AbortSignal): Promise<Result> {
  let response: Response;
  try {
    response = await fetch(apiPath(`/api/v1${path}`), {
      credentials: "include",
      cache: "no-store",
      signal,
      ...(body === undefined ? { method: "GET" } : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
    });
  } catch (error) {
    if (signal?.aborted) throw signal.reason;
    throw new ClipStudioError(0, error instanceof Error ? error.message : "Network request failed");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === "string" ? detail : detail?.message;
    throw new ClipStudioError(response.status, message || data?.error || `Request failed (HTTP ${response.status})`);
  }
  if (!data || typeof data !== "object") throw new ClipStudioError(response.status, "Invalid JSON response");
  return data;
}

type RawClip = ClipData & Partial<ClipSummary>;
type RawBatch = Omit<ClipBatch, "clips"> & { clips?: RawClip[] | null };

function summarize(clip: RawClip): ClipSummary {
  return {
    ...clip,
    duration: clip.duration ?? clip.duration_s ?? clip.end - clip.start,
    score: clip.score ?? clip.engagement_score ?? clip.hook_score ?? clip.story_score ?? null,
    status: clip.status ?? "complete",
  };
}

function batch(task: RawBatch): ClipBatch {
  return { ...task, clips: (task.clips ?? []).map(summarize) };
}

export async function fetchActiveBatches(): Promise<ClipBatch[]> {
  const { tasks } = await request<{ tasks: RawBatch[] }>("/process/active");
  return tasks.map(batch);
}

export async function fetchTaskStatus(taskId: string, signal?: AbortSignal): Promise<ClipBatch> {
  return batch(await request<RawBatch>(`/status/${encodeURIComponent(taskId)}`, undefined, signal));
}

export function submitClipFeedback(clipId: string, payload: FeedbackPayload): Promise<FeedbackResponse> {
  return request(`/clips/${encodeURIComponent(clipId)}/feedback`, payload);
}

export async function queueRemake(clipId: string, payload: ClipRemakePayload): Promise<RemakeResult> {
  const result = await request<Omit<RemakeResult, "clip"> & { clip: RawClip }>(
    `/clips/${encodeURIComponent(clipId)}/remake`, payload,
  );
  return { ...result, clip: summarize(result.clip) };
}

export async function requestDownloadTicket(clipId: string): Promise<DownloadTicket> {
  const ticket = await request<DownloadTicket>(`/download-ticket/${encodeURIComponent(clipId)}?download=1`);
  const origin = typeof window === "undefined" ? undefined : window.location.origin;
  return { ...ticket, url: origin ? normalizeMediaUrl(ticket.url, origin) : ticket.url };
}

export async function fetchEditDocument(clipId: string): Promise<EditFetchResult> {
  const id = encodeURIComponent(clipId);
  type DocumentBody = { edit?: unknown; stages?: EditFetchResult["stages"] };
  const data = await request<DocumentBody>(`/edit/${id}`).catch((error) => {
    if (!(error instanceof ClipStudioError) || ![404, 405].includes(error.status)) throw error;
    return request<DocumentBody>(`/clips/${id}/edit`);
  });
  return { ok: true, status: 200, doc: data.edit ?? data, stages: data.stages };
}

export async function exportEditRender(
  clip: Pick<ClipSummary, "clip_id">,
  doc: EditDocument,
  options: { styleId?: string; idempotencyKey?: string } = {},
): Promise<RenderExportResult> {
  try {
    const data = await request<Record<string, string>>(`/edit/${encodeURIComponent(clip.clip_id)}/render`, {
      edit: doc,
      idempotency_key: options.idempotencyKey ?? idempotencyKeyFor(clip.clip_id, doc),
      schema_version: doc.meta?.schema_version ?? "1.0.0",
    });
    const jobId = data.job_id || data.render_id || data.id || data.task_id;
    if (!jobId) throw new ClipStudioError(202, "Render queued but the backend returned no job id.");
    return { jobId, endpoint: "edit/render", fallback: false, downloadUrl: data.download_url };
  } catch (error) {
    if (!(error instanceof ClipStudioError) || ![404, 405, 501].includes(error.status)) throw error;
    const result = await queueRemake(clip.clip_id, deriveRemakePayload(doc, options.styleId));
    return { jobId: result.render_id, endpoint: "clips/remake", fallback: true, downloadUrl: result.download_url };
  }
}

export function pollTaskStatus(
  taskId: string,
  onUpdate: (task: ClipBatch) => void,
  onError: (error: ClipStudioError) => void,
  intervalMs = 3000,
): () => void {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  async function poll() {
    let task: ClipBatch;
    try {
      task = await fetchTaskStatus(taskId, controller.signal);
    } catch (error) {
      if (!controller.signal.aborted) onError(error instanceof ClipStudioError ? error : new ClipStudioError(0, String(error)));
      return;
    }
    if (controller.signal.aborted) return;
    onUpdate(task);
    if (!controller.signal.aborted && task.status !== "complete" && task.status !== "failed") {
      timer = setTimeout(poll, intervalMs);
    }
  }
  void poll();
  return () => {
    controller.abort();
    clearTimeout(timer);
  };
}
