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
import {
  analyzeReferenceFormat,
  applyCopiedFormatToRun,
  getFormatTaskStatus,
  remakeClip,
} from "./api";
import { captionStyleFor } from "./edit-composition";
import type { EditDocument } from "./edit-document";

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
  stages?: Array<{ name?: string; stage?: string; at?: string | number }>;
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
          const stages = Array.isArray(record.stages)
            ? (record.stages as Array<{ name?: string; stage?: string; at?: string | number }>)
            : undefined;
          return { ok: true, status: response.status, doc, stages };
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

export interface RenderExportResult {
  jobId: string;
  endpoint: string;
  fallback: boolean;
  downloadUrl?: string;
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
  options: { styleId?: string; idempotencyKey: string },
): Promise<RenderExportResult> {
  try {
    const response = await fetch(apiPath(`/api/v1/edit/${encodeURIComponent(clip.clip_id)}/render`), {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        edit: doc,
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
    if (![404, 405, 501].includes(response.status)) {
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
    if (error instanceof Error && !/HTTP 404|HTTP 405|HTTP 501|Failed to fetch|NetworkError/i.test(error.message)) {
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

