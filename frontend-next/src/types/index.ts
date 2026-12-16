export type ProcessState = "idle" | "processing" | "completed" | "error";

export type TaskStatus = "queued" | "processing" | "complete" | "failed" | "cancelled";

export interface Clip {
  copyright_check?: {
    risk: "lower" | "uncertain" | "high";
    reasons: string[];
    hold: boolean;
    shortened: boolean;
    reference_count: number;
    channel_id?: string | null;
    measured_seconds?: number | null;
    reported?: boolean;
  };
  clip_id: string;
  start: number;
  end: number;
  duration_s: number;
  caption: string;
  description?: string;
  viral_title: string;
  hashtags: string;
  file_path: string;
  download_url?: string;
  file_size_mb: number;
  created_at: string;
  thumbnail_url?: string;
  hook_score?: number;
  story_score?: number;
  engagement_score?: number;
  scene_analysis?: string;
  analysis?: string;
  task_id?: string;
  caption_words?: Array<{
    w?: string;
    word?: string;
    start: number;
    end: number;
    emph?: number;
    deleted?: boolean;
  }>;
  caption_style?: Record<string, unknown>;
  caption_layout?: Array<Record<string, unknown>>;
  subject_track?: Array<Record<string, unknown>>;
  enable_editing?: boolean;
  enable_hyperframes?: boolean;
}

export interface ProcessStep {
  label: string;
  status: "pending" | "active" | "done" | "error";
}

export interface ProcessInitResponse {
  taskId: string;
  status: TaskStatus;
  position?: number | null;
  creditsReserved?: number | null;
  creditsRemaining?: number | null;
}

export interface StatusResponse {
  task_id: string;
  source_name?: string | null;
  source_thumbnail_url?: string | null;
  status: TaskStatus;
  current_step?: string | null;
  progress?: number | null;
  step_number?: number | null;
  total_steps?: number | null;
  step_name?: string | null;
  time_elapsed_seconds?: number | null;
  time_estimate_seconds?: number | null;
  time_estimate_total_seconds?: number | null;
  time_estimate_is_upper_bound?: boolean;
  clips?: Clip[] | null;
  /** Progressive delivery: clips finished so far while the batch is running. */
  clips_ready?: number | null;
  clips_total?: number | null;
  clips_selected?: number | null;
  clips_completed?: number | null;
  partial_completion?: boolean;
  honest_message?: string | null;
  error?: string | null;
  // Cost (NEW 2026-06-16)
  llm_cost_usd?: number | null;
  cost_per_clip_usd?: number | null;
  llm_provider?: string | null;
  clips_verified?: number | null;
  clips_unverified?: number | null;
  clips_requested?: number | null;
  // Cache (NEW 2026-06-16)
  cache_hit?: boolean | null;
  cache_age_hours?: number | null;
  cache_savings_usd?: number | null;
  // Per-stage timing (NEW 2026-06-16)
  step_times?: Array<{ step: number; duration_s: number; started_at: string }> | null;
  started_at?: string | null;
}

export interface PipelineStep {
  number: number;
  label: string;
  sub: string;
  icon: string;  // emoji or icon name
  /** Visual "vibe" key — drives the per-stage animation */
  vibe: "fetch" | "audio" | "transcribe" | "llm" | "face" | "render";
}

export type FormatStyleId = "p1" | "p2" | "p3";

export interface FormatGrade {
  brightness?: number;
  contrast?: number;
  saturate?: number;
  sat?: number;
  black?: number;
  white?: number;
  mean_l?: number;
  mean_b?: number;
  look?: string;
  tone?: string;
  css_brightness?: number;
  css_contrast?: number;
  css_saturate?: number;
}

export interface FormatPacing {
  shots_per_min?: number;
  cuts_per_min?: number;
  shot_count?: number;
  avg_shot_s?: number;
  median_shot_s?: number;
  zoom_every_sec?: number[];
  [key: string]: unknown;
}

export interface FormatStyleOverrides {
  style?: FormatStyleId;
  zoom_every_sec?: number[];
  punch_scale?: number;
  caption_anim?: string;
  grade?: FormatGrade;
  zoom?: {
    every_sec?: [number, number] | number[];
    punch_scale?: number;
    dur?: number;
  };
  cadence?: {
    punch_every_sec?: [number, number] | number[];
  };
}

export interface FormatBlueprint {
  duration_s: number;
  pacing: FormatPacing;
  grade: FormatGrade;
  recommended_style: FormatStyleId;
  match_reason: string;
  style_overrides: FormatStyleOverrides;
}

export interface FormatAnalyzeResponse {
  task_id: string;
  status: string;
  blueprint?: FormatBlueprint | null;
}

export interface FormatTaskStatusResponse {
  task_id: string;
  status: string;
  progress?: number | null;
  blueprint?: FormatBlueprint | null;
  error?: string | null;
}

export interface FormatApplyResponse {
  run_id: string;
  style: FormatStyleId;
  style_overrides: FormatStyleOverrides;
  blueprint: FormatBlueprint;
  document: Record<string, unknown>;
}
