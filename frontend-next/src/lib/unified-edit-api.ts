/**
 * Typed browser client for the authenticated Unified Talking-Head Edit API
 * (`/api/v1/edit/unified/*`).
 *
 * Security & Media Ownership:
 *   - Uploads raw video files via `POST /api/v1/edit/unified/media` and receives
 *     opaque server-validated `media_id`s (clients never send raw server paths).
 *   - Streams per-take video & visual assets strictly from owner-isolated session URLs.
 *   - Revisions, locks, undo/redo, and alternate-take restores update versioned
 *     timeline + source_map state immediately in browser preview (zero full render).
 *   - Final export runs ONLY via explicit `exportUnifiedSession` bound to exact
 *     `approved_version_id` and `approved_timeline_hash` (hashing BOTH timeline & source_map).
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
  transcription?: {
    available: boolean;
    faster_whisper: boolean;
    whisper_cpp: boolean;
    whisper_cpp_model?: string | null;
  };
  semantic_vlm_model?: string;
  semantic_vlm_host?: string;
}

export interface UploadedMediaItem {
  media_id: string;
  filename: string;
  ext: string;
  sha256: string;
  size_bytes: number;
  duration: number;
  width: number;
  height: number;
  fps?: number;
}

export interface UnifiedCaptionBeat {
  start: number;
  end: number;
  lead: string;
  hero: string;
  hero_size?: number | null;
  underline_start?: number | null;
  underline_end?: number | null;
  underline_color?: string;
}

export interface UnifiedCameraSegment {
  start: number;
  end: number;
  crop_x: number;
  crop_y: number;
  flip_x: boolean;
  motion: string;
  zoom_amount: number;
  fit_mode: "cover" | "fit_width" | string;
  fit_y_norm?: number;
  caption_y: number;
}

export interface UnifiedArtDirection {
  texture?: { shade_strength?: number };
  typography?: { caption_scale?: number; hero_scale?: number; display_font?: string };
  preset: string;
  palette: {
    primary: string;
    paper: string;
    ink: string;
    accent: string;
    dark: string;
    light_text: string;
    muted_text: string;
  };
  pacing?: {
    transition_sec?: number;
  };
}

export interface UnifiedScene {
  id: string;
  primitive:
    | "speaker_camera"
    | "kinetic_typo"
    | "editorial_cutout"
    | "cutout_hero"
    | "concept_diagram"
    | "split_overlay"
    | "full_bleed_broll"
    | string;
  start: number;
  end: number;
  surface?: string;
  caption_text?: string;
  params: Record<string, unknown>;
}

export interface UnifiedSourceSpan {
  span_id: string;
  source_id: string;
  source_start: number;
  source_end: number;
  cut_start: number;
  cut_end: number;
  media_url?: string;
  reason?: string;
}

export interface UnifiedSourceMap {
  version?: string;
  total_raw_duration?: number;
  cut_duration?: number;
  spans: UnifiedSourceSpan[];
  words?: Array<{
    word: string;
    start: number;
    end: number;
    source_id?: string;
    source_start?: number;
    source_end?: number;
    span_id?: string;
  }>;
  rejected_takes?: Array<Record<string, unknown>>;
}

export interface UnifiedStoryPlan {
  core_message?: string;
  desired_viewer_feeling?: string;
  strongest_moment?: {
    start?: number;
    end?: number;
    quote?: string;
    why?: string;
  };
  visual_metaphor?: unknown;
  protected_moments?: Array<{
    start?: number;
    end?: number;
    kind?: string;
    reason?: string;
    source_id?: string;
  }>;
}

export interface UnifiedSemanticVision {
  available: boolean;
  status: string;
  model?: string;
  unavailable_reason?: string;
  cache_hit?: boolean;
  partial?: boolean;
  observations?: Array<Record<string, unknown>>;
}

export interface UnifiedTimeline {
  version?: string;
  title?: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  surface_default?: string;
  art_direction?: UnifiedArtDirection;
  camera_tracks?: UnifiedCameraSegment[];
  captions?: UnifiedCaptionBeat[];
  scenes: UnifiedScene[];
  assets?: Record<
    string,
    {
      asset_id?: string;
      kind?: string;
      asset_url?: string;
      aspect?: number;
      matte?: import("./speaker-layouts").MaskDescriptor;
      provider?: string;
      license?: string;
    }
  >;
  metadata?: {
    story_plan?: UnifiedStoryPlan;
    semantic_vision_status?: string;
    [key: string]: unknown;
  };
}

export interface UnifiedQACheck {
  code?: string;
  name?: string;
  passed?: boolean;
  severity: "error" | "warning" | string;
  message: string;
}

export interface UnifiedQAReport {
  passed: boolean;
  error_count?: number;
  warning_count?: number;
  errors?: UnifiedQACheck[];
  warnings?: UnifiedQACheck[];
  checks?: UnifiedQACheck[];
}

export interface UnifiedCostLedgerSummary {
  job_id?: string;
  actual_spend_usd?: number;
  commercial_cost_usd?: number;
  unknown_items?: string[];
  successful_exports?: number;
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
  source_id: string;
  span_id: string;
  source_start?: number;
  source_end?: number;
  duration?: number;
  text?: string;
  reason?: string;
  word_count?: number;
  media_url?: string;
}

export interface UnifiedSessionState {
  session_id: string;
  version_id: string;
  timeline_hash: string;
  source_map_hash?: string;
  approved_version_id: string | null;
  model_mode: string;
  model_used: string;
  source_url: string | null;
  media_urls?: Record<string, string>;
  locked_scene_ids: string[];
  can_undo: boolean;
  can_redo: boolean;
  rendered_full_mp4: boolean;
  timeline: UnifiedTimeline;
  story_plan: UnifiedStoryPlan | null;
  semantic_vision?: UnifiedSemanticVision | null;
  reference_id?: string | null;
  reference_analysis_status?: string;
  transcription_meta?: Array<{
    source_id: string;
    provider: string;
    model: string;
    cache_hit: boolean;
    word_count: number;
  }>;
  source_map: UnifiedSourceMap | null;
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
  source_map_hash?: string;
  selected_span_sources?: string[];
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
  contact_sheet_url?: string;
  exported_version_id: string;
  timeline_hash: string;
  source_map_hash?: string;
  cut_assembly?: Record<string, unknown>;
  parity_check: UnifiedParityCheck;
  metadata_parity?: Omit<UnifiedParityCheck, "parity_passed">;
  visual_evidence?: {
    contact_sheet_generated: boolean;
    browser_vs_export_frame_check: string;
  };
  qa_report: UnifiedQAReport;
  cost_ledger: UnifiedCostLedgerSummary;
  font_manifest: Record<string, unknown>;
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
  media_ids?: string[];
  prompt?: string;
  content_type?: UnifiedContentType;
  style_influence?: UnifiedStyleInfluence;
  reference_url?: string;
  reference_notes?: string;
  reference_id?: string | null;
  project_only_prefs?: Record<string, unknown>;
  transcript?: Record<string, unknown> | null;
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

async function parseError(response: Response): Promise<UnifiedEditApiError> {
  const raw = await response.text().catch(() => "");
  let parsed: unknown = null;
  if (raw) {
    try {
      parsed = JSON.parse(raw);
    } catch {
      parsed = null;
    }
  }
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
  return new UnifiedEditApiError(message, response.status, code, detail);
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiPath(path), {
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export function getUnifiedEditStatus(): Promise<UnifiedEditStatus> {
  return requestJson<UnifiedEditStatus>("/api/v1/edit/unified/status");
}

export async function uploadUnifiedMedia(
  files: File[],
): Promise<UploadedMediaItem[]> {
  const body = new FormData();
  for (const f of files) {
    body.append("files", f, f.name);
  }
  const data = await requestJson<{ media?: UploadedMediaItem[] }>(
    "/api/v1/edit/unified/media",
    { method: "POST", body },
  );
  return Array.isArray(data?.media) ? data.media : [];
}

export async function listUnifiedMedia(): Promise<UploadedMediaItem[]> {
  const data = await requestJson<{ media?: UploadedMediaItem[] }>(
    "/api/v1/edit/unified/media",
  );
  return Array.isArray(data?.media) ? data.media : [];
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

export interface UnifiedJobStage {
  key: string;
  label: string;
  status: "done" | "active" | "pending" | "failed";
}

export interface UnifiedEditJob<TResult = UnifiedSessionState | UnifiedExportResult> {
  job_id: string;
  kind: "create_session" | "export_session";
  status: "queued" | "running" | "completed" | "failed";
  stage: string;
  progress_pct: number;
  stages: UnifiedJobStage[];
  last_completed_stage?: string | null;
  session_id?: string | null;
  result?: TResult | null;
  error?: { status_code?: number; retryable?: boolean; code?: string; message?: string } | null;
  reused_existing_job?: boolean;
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

export function startUnifiedSessionJob(
  payload: CreateUnifiedSessionPayload & { idempotency_key?: string },
): Promise<UnifiedEditJob<UnifiedSessionState>> {
  return requestJson<UnifiedEditJob<UnifiedSessionState>>(
    "/api/v1/edit/unified/jobs",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function startUnifiedExportJob(
  sessionId: string,
  approvedVersionId: string,
  approvedTimelineHash: string,
  polishAudio = true,
): Promise<UnifiedEditJob<UnifiedExportResult>> {
  return requestJson<UnifiedEditJob<UnifiedExportResult>>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/export-jobs`,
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

export function getUnifiedJob<TResult = UnifiedSessionState | UnifiedExportResult>(
  jobId: string,
): Promise<UnifiedEditJob<TResult>> {
  return requestJson<UnifiedEditJob<TResult>>(
    `/api/v1/edit/unified/jobs/${encodeURIComponent(jobId)}`,
  );
}

export async function pollUnifiedJob<TResult>(
  jobId: string,
  options?: {
    onProgress?: (job: UnifiedEditJob<TResult>) => void;
    intervalMs?: number;
    maxWaitMs?: number;
    signal?: AbortSignal;
  },
): Promise<UnifiedEditJob<TResult>> {
  const intervalMs = options?.intervalMs ?? 900;
  const maxWaitMs = options?.maxWaitMs ?? 300_000;
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline) {
    if (options?.signal?.aborted) {
      throw new Error("Job polling cancelled.");
    }
    const job = await getUnifiedJob<TResult>(jobId);
    options?.onProgress?.(job);
    if (job.status === "completed") return job;
    if (job.status === "failed") {
      throw new UnifiedEditApiError(
        job.error?.message || "Editing job failed.",
        job.error?.status_code ?? 500,
        job.error?.code,
      );
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new UnifiedEditApiError("Editing job timed out while waiting for completion.", 504, "job_timeout");
}

export function unifiedMediaUrl(path: string | null | undefined): string | null {
  if (!path || !path.trim()) return null;
  if (/^(blob:|data:|https?:\/\/)/i.test(path)) return path;
  return apiPath(path);
}

export function getCreatorMemory(): Promise<CreatorMemoryState> {
  return requestJson<CreatorMemoryState>("/api/v1/edit/unified/memory");
}

/** Keep typed preferences typed when entered through the text form. */
export function parsePreferenceValue(key: string, raw: string): string | number | boolean {
  const value = raw.trim();
  if (["default_flip_x", "sfx_enabled", "audio_polish", "music_bed"].includes(key)) {
    if (!/^(true|false)$/i.test(value)) throw new Error("Enter true or false.");
    return value.toLowerCase() === "true";
  }
  if (key === "caption_y" || key === "caption_scale") {
    const n = Number(value);
    const [min, max] = key === "caption_y" ? [0.6, 0.8] : [0.85, 1.2];
    if (!Number.isFinite(n) || n < min || n > max) {
      throw new Error(`Enter a number from ${min} to ${max}.`);
    }
    return n;
  }
  return value;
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

export type ReferenceTechnique =
  | "speaker"
  | "caption"
  | "diagram"
  | "comparison"
  | "title"
  | "cutaway"
  | "counter"
  | "steps"
  | "other";

export type ReferenceIssue =
  | "clear"
  | "face_obscured"
  | "text_clipped"
  | "poor_contrast"
  | "crowded"
  | "uncertain";

export type ReferenceLook = "original" | "quiet" | "illustrated";

export interface UnifiedReferenceObservation {
  index: number;
  at: number;
  source_at: number;
  technique: ReferenceTechnique;
  look: ReferenceLook | null;
  issue: ReferenceIssue;
  evidence: string;
  evidence_scope: "human_review_only" | string;
  eligible_for_guidance: boolean;
  fixed_guidance_preview: string | null;
  approved: boolean;
  raw_frame_url: string;
  edited_frame_url: string;
}

export interface UnifiedReferenceTimingSummary {
  raw_duration_sec: number;
  edited_duration_sec: number;
  duration_ratio: number;
  cut_delta_sec: number;
  pacing_profile: "tight_recut" | "moderate_recut" | "matched_length" | "expanded" | string;
  alignment_mode: "aligned_midpoints" | "explicit_pairs" | string;
  pair_count: number;
  avg_sample_gap_sec: number;
  time_offset_deltas_sec?: number[];
}

export interface UnifiedReferenceGuidancePacket {
  schema: "paired-reference-guidance/1";
  reference_id?: string;
  human_confirmed: boolean;
  rights_confirmed: boolean;
  source_video_count: number;
  raw_sha256: string;
  edited_sha256: string;
  approved_sample_count: number;
  recommended_look: ReferenceLook;
  look_counts: Partial<Record<ReferenceLook, number>>;
  technique_counts: Partial<Record<ReferenceTechnique, number>>;
  timing_summary: UnifiedReferenceTimingSummary;
  fixed_guidance: string[];
}

export interface UnifiedReferenceRecord {
  schema: "paired-reference-analysis/1";
  reference_id: string;
  status: "pending_review" | "approved" | string;
  human_confirmed: boolean;
  rights_confirmed: boolean;
  raw_media_id: string;
  edited_media_id: string;
  raw_filename: string;
  edited_filename: string;
  raw_sha256: string;
  edited_sha256: string;
  model: string;
  timing_summary: UnifiedReferenceTimingSummary;
  observations: UnifiedReferenceObservation[];
  approved_times: number[];
  excluded_non_clear_times: number[];
  excluded_issue_counts: Record<string, number>;
  guidance_packet: UnifiedReferenceGuidancePacket | null;
  derived_preferences_preview: Record<string, string>;
  saved_preferences: Record<string, string>;
  saved_memory_scope: "creator_defaults" | "content_type_prefs" | null;
  created_at: string;
  confirmed_at: string | null;
}

export interface AnalyzeUnifiedReferencePayload {
  raw_media_id: string;
  edited_media_id: string;
  rights_confirmed: boolean;
  timing_pairs?: Array<[number, number]>;
  max_samples?: number;
}

export interface ConfirmUnifiedReferencePayload {
  confirmed: boolean;
  rights_confirmed: boolean;
  approved_times: number[];
  save_preference?: boolean;
  memory_scope?: "creator_defaults" | "content_type_prefs";
  content_type?: UnifiedContentType;
}

export async function listUnifiedReferences(): Promise<UnifiedReferenceRecord[]> {
  const data = await requestJson<{ references?: UnifiedReferenceRecord[] }>(
    "/api/v1/edit/unified/references",
  );
  return Array.isArray(data?.references) ? data.references : [];
}

export function analyzeUnifiedReference(
  payload: AnalyzeUnifiedReferencePayload,
): Promise<UnifiedReferenceRecord> {
  return requestJson<UnifiedReferenceRecord>(
    "/api/v1/edit/unified/references/analyze",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function getUnifiedReference(
  referenceId: string,
): Promise<UnifiedReferenceRecord> {
  return requestJson<UnifiedReferenceRecord>(
    `/api/v1/edit/unified/references/${encodeURIComponent(referenceId)}`,
  );
}

export function confirmUnifiedReference(
  referenceId: string,
  payload: ConfirmUnifiedReferencePayload,
): Promise<UnifiedReferenceRecord> {
  return requestJson<UnifiedReferenceRecord>(
    `/api/v1/edit/unified/references/${encodeURIComponent(referenceId)}/confirm`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteUnifiedReference(
  referenceId: string,
): Promise<{ deleted: boolean; reference_id: string }> {
  return requestJson<{ deleted: boolean; reference_id: string }>(
    `/api/v1/edit/unified/references/${encodeURIComponent(referenceId)}`,
    { method: "DELETE" },
  );
}


export interface UnifiedDraftResult {
  ok: boolean;
  draft_id: string;
  download_url: string;
  meta_url: string;
  version_id: string;
  timeline_hash: string;
  source_map_hash: string;
  strategy: string;
  fallback_reason: string | null;
  width: number;
  height: number;
  fps: number;
  frames_written: number;
  frames_rendered: number;
  frames_reused: number;
  dirty_scene_id: string | null;
  dirty_frame_range: [number, number] | null;
  splice_frame_range: [number, number] | null;
  av_sync_delta_ms: number;
  elapsed_sec: number;
  rendered_full_mp4: boolean;
  locked_version: boolean;
  cost_ledger: UnifiedSessionState["cost_ledger"];
  issues: string[];
}

export function renderUnifiedDraft(
  sessionId: string,
  payload: {
    version_id: string;
    timeline_hash: string;
    short_side?: number;
    polish_audio?: boolean;
    enable_bed?: boolean;
  },
): Promise<UnifiedDraftResult> {
  return requestJson<UnifiedDraftResult>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/draft`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}


export interface UnifiedPickupResult {
  ok: boolean;
  mode: "draft" | "export";
  artifact_id: string;
  download_url: string;
  version_id: string;
  timeline_hash: string;
  source_map_hash: string;
  strategy: string;
  fallback_reason: string | null;
  dirty_scene_id: string | null;
  dirty_frame_range: [number, number] | null;
  splice_frame_range: [number, number] | null;
  frames_written: number;
  frames_rendered: number;
  frames_reused: number;
  width: number;
  height: number;
  av_sync_delta_ms: number;
  elapsed_sec: number;
  locked_version: boolean;
  qa_report: UnifiedSessionState["qa_report"] | null;
  cost_ledger: UnifiedSessionState["cost_ledger"];
  issues: string[];
}

export function renderUnifiedPickup(
  sessionId: string,
  payload: {
    mode: "draft" | "export";
    version_id: string;
    timeline_hash: string;
    base_artifact_id: string;
    base_version_id?: string;
    base_timeline_hash?: string;
    short_side?: number;
    polish_audio?: boolean;
    enable_bed?: boolean;
    explicit_export?: boolean;
  },
): Promise<UnifiedPickupResult> {
  return requestJson<UnifiedPickupResult>(
    `/api/v1/edit/unified/sessions/${encodeURIComponent(sessionId)}/pickup`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}
