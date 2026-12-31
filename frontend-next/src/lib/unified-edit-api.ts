/**
 * Typed browser client for the authenticated Unified Talking-Head Edit API
 * (`/api/v1/edit/unified/*`).
 *
 * Every request goes through the same-origin Next proxy (`apiPath`) with
 * `credentials: "include"`, preserving Supabase session isolation. Revisions,
 * locks, undo/redo and take restores update only the timeline state for instant
 * browser preview (zero full server render). Final MP4 export runs ONLY via an
 * explicit `exportUnifiedSession` call carrying the exact approved version ID
 * and timeline hash.
 */

import { apiPath } from "./apiBase";

export type UnifiedContentType =
  | "educational"
  | "personal_brand"
  | "product_showcase";

export type UnifiedStyleInfluence = "auto" | "th1" | "th2" | "th3";

export interface UnifiedEditStatus {
  planner_model: string;
  live_planner_configured: boolean;
  silent_fixture_fallback: boolean;
  gateway_base_url: string;
}

export interface UnifiedCaptionWord {
  word: string;
  start: number;
  end: number;
}

export interface UnifiedScene {
  id: string;
  primitive:
    | "speaker_camera"
    | "kinetic_typo"
    | "cutout_hero"
    | "concept_diagram"
    | "split_overlay"
    | "full_bleed_broll"
    | string;
  start: number;
  end: number;
  surface?: string;
  caption_text?: string;
  caption_words?: UnifiedCaptionWord[];
  params: Record<string, unknown>;
}

export interface UnifiedStoryPlan {
  core_message?: string;
  desired_viewer_feeling?: string;
  strongest_moment_sec?: number;
  strongest_moment_quote?: string;
  visual_metaphor?: string | null;
  opening_ending_payoff?: string;
  speaker_presence_target?: number;
  protected_moments?: Array<{
    start?: number;
    end?: number;
    reason?: string;
    source_guard?: string;
  }>;
  attention_shifts?: Array<{
    at?: number;
    kind?: string;
    note?: string;
  }>;
}

export interface UnifiedTimeline {
  version?: string;
  title?: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  surface_default?: string;
  scenes: UnifiedScene[];
  assets?: Array<{
    id: string;
    kind?: string;
    path?: string;
    source_url?: string;
  }>;
  metadata?: {
    story_plan?: UnifiedStoryPlan;
    editorial_principles?: string[];
    [key: string]: unknown;
  };
}

export interface UnifiedQACheck {
  name: string;
  passed: boolean;
  severity: "error" | "warning" | string;
  message: string;
}

export interface UnifiedQAReport {
  passed: boolean;
  error_count: number;
  warning_count: number;
  checks: UnifiedQACheck[];
}

export interface UnifiedCostLedgerSummary {
  job_id?: string;
  actual_spend_usd?: number;
  commercial_cost_usd?: number;
  unknown_items?: string[];
  export_succeeded?: boolean;
  stages?: Array<Record<string, unknown>>;
}

export interface UnifiedHistoryItem {
  version_id: string;
  timeline_hash: string;
  reason: string;
  created_at?: string;
  changed_scene_ids?: string[];
  is_current?: boolean;
}

export interface UnifiedAlternateTake {
  take_id?: string;
  source_id?: string;
  span_id?: string;
  source_start?: number;
  source_end?: number;
  text?: string;
  reason?: string;
}

export interface UnifiedSessionState {
  session_id: string;
  version_id: string;
  timeline_hash: string;
  approved_version_id: string | null;
  model_mode: string;
  model_used: string;
  source_url: string | null;
  locked_scene_ids: string[];
  can_undo: boolean;
  can_redo: boolean;
  rendered_full_mp4: boolean;
  timeline: UnifiedTimeline;
  story_plan: UnifiedStoryPlan | null;
  source_map: Record<string, unknown> | null;
  alternate_takes: UnifiedAlternateTake[];
  history: UnifiedHistoryItem[];
  qa_report: UnifiedQAReport;
  cost_ledger: UnifiedCostLedgerSummary;
  changed_scene_ids?: string[];
  memory_results?: Array<Record<string, unknown>>;
}

export interface UnifiedSessionSummary {
  session_id: string;
  title?: string;
  version_id?: string;
  timeline_hash?: string;
  model_mode?: string;
  model_used?: string;
  updated_at?: string;
}

export interface UnifiedParityCheck {
  approved_version_match: boolean;
  approved_hash_match: boolean;
  scene_count: number;
  expected_duration_sec: number;
  rendered_duration_sec: number;
  duration_match: boolean;
  resolution_match: boolean;
  av_sync_delta_ms: number;
  av_sync_ok: boolean;
  font_manifest_locked: boolean;
  parity_passed: boolean;
}

export interface UnifiedExportResult {
  ok: boolean;
  export_id: string;
  download_url: string;
  exported_version_id: string;
  timeline_hash: string;
  parity_check: UnifiedParityCheck;
  qa_report: UnifiedQAReport;
  cost_ledger: UnifiedCostLedgerSummary;
  font_manifest: Record<string, string>;
}

export interface CreatorMemoryState {
  creator_id?: string;
  creator_defaults: Record<string, unknown>;
  content_type_prefs: Record<string, Record<string, unknown>>;
  consent_private_signals: boolean;
  private_signals?: Array<Record<string, unknown>>;
}

export interface CreateUnifiedSessionPayload {
  title?: string;
  source_path?: string | null;
  prompt?: string;
  content_type?: UnifiedContentType;
  style_influence?: UnifiedStyleInfluence;
  reference_url?: string;
  reference_notes?: string;
  project_only_prefs?: Record<string, unknown>;
  transcript?: Record<string, unknown> | null;
  transcript_text?: string | null;
  duration_sec?: number | null;
  source_map?: Record<string, unknown> | null;
}

export interface ReviseUnifiedSessionPayload {
  instruction?: string;
  target_scene_ids?: string[];
  scene_id?: string;
  primitive?: string;
  params_patch?: Record<string, unknown>;
  remember?: boolean;
  memory_scope?: "creator_defaults" | "content_type_prefs";
  preference_key?: string;
  preference_value?: unknown;
  content_type?: UnifiedContentType;
}

export class UnifiedEditApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;

  constructor(
    message: string,
    status: number,
    code?: string,
    detail?: unknown,
  ) {
    super(message);
    this.name = "UnifiedEditApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(apiPath(path), {
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });

  const raw = await response.text().catch(() => "");
  let parsed: unknown = null;
  if (raw) {
    try {
      parsed = JSON.parse(raw);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const record =
      parsed && typeof parsed === "object"
        ? (parsed as Record<string, unknown>)
        : null;
    const detail = record?.detail;
    let message = `Request failed (HTTP ${response.status})`;
    let code: string | undefined;
    if (typeof detail === "string" && detail.trim()) {
      message = detail;
    } else if (detail && typeof detail === "object") {
      const detailRec = detail as Record<string, unknown>;
      if (typeof detailRec.message === "string" && detailRec.message.trim()) {
        message = detailRec.message;
      }
      if (typeof detailRec.code === "string") {
        code = detailRec.code;
      }
    } else if (typeof record?.error === "string") {
      message = record.error;
    }
    throw new UnifiedEditApiError(message, response.status, code, detail);
  }

  return parsed as T;
}

export function getUnifiedEditStatus(): Promise<UnifiedEditStatus> {
  return requestJson<UnifiedEditStatus>("/api/v1/edit/unified/status");
}

export async function listUnifiedSessions(): Promise<UnifiedSessionSummary[]> {
  const data = await requestJson<{ sessions?: UnifiedSessionSummary[] }>(
    "/api/v1/edit/unified/sessions",
  );
  return Array.isArray(data?.sessions) ? data.sessions : [];
}

export function createUnifiedSession(
  payload: CreateUnifiedSessionPayload,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>("/api/v1/edit/unified/sessions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getUnifiedSession(
  sessionId: string,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}`,
  );
}

export function toggleUnifiedSceneLock(
  sessionId: string,
  sceneId: string,
  locked: boolean,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/lock`,
    {
      method: "POST",
      body: JSON.stringify({ scene_id: sceneId, locked }),
    },
  );
}

export function reviseUnifiedSession(
  sessionId: string,
  payload: ReviseUnifiedSessionPayload,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/revise`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function undoUnifiedSession(
  sessionId: string,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/undo`,
    { method: "POST" },
  );
}

export function redoUnifiedSession(
  sessionId: string,
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/redo`,
    { method: "POST" },
  );
}

export function restoreUnifiedAlternateTake(
  sessionId: string,
  payload: {
    span_id: string;
    alternate_source_id: string;
    source_start?: number;
    source_end?: number;
  },
): Promise<UnifiedSessionState> {
  return requestJson<UnifiedSessionState>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/restore-take`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function exportUnifiedSession(
  sessionId: string,
  approvedVersionId: string,
  approvedTimelineHash: string,
  polishAudio = true,
): Promise<UnifiedExportResult> {
  return requestJson<UnifiedExportResult>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/export`,
    {
      method: "POST",
      body: JSON.stringify({
        explicit_export: true,
        approved_version_id: approvedVersionId,
        approved_timeline_hash: approvedTimelineHash,
        polish_audio: polishAudio,
      }),
    },
  );
}

export function unifiedMediaUrl(path: string | null | undefined): string | null {
  if (!path || !path.trim()) return null;
  if (/^(blob:|data:|https?:\/\/)/i.test(path)) return path;
  return apiPath(path);
}

export function getCreatorMemory(): Promise<CreatorMemoryState> {
  return requestJson<CreatorMemoryState>("/api/v1/edit/unified/memory");
}

export function updateCreatorMemory(payload: {
  scope?: "creator_defaults" | "content_type_prefs";
  content_type?: UnifiedContentType;
  key?: string;
  value?: unknown;
  consent_private_signals?: boolean;
  purge_on_revoke?: boolean;
}): Promise<CreatorMemoryState> {
  return requestJson<CreatorMemoryState>("/api/v1/edit/unified/memory", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function resetCreatorMemory(payload: {
  scope: "all" | "creator_defaults" | "content_type_prefs";
  content_type?: UnifiedContentType;
  clear_signals?: boolean;
}): Promise<CreatorMemoryState> {
  return requestJson<CreatorMemoryState>("/api/v1/edit/unified/memory/reset", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
