import type { CaptionStyleValue } from "@/components/dashboard/CaptionStylePicker";
import type { RecipeConfig } from "@/components/dashboard/PreGenConfigModal";
import type { ClipRatio } from "./clipSize";
import type { UpdateActiveTaskOptionsPayload } from "./api";
import type { SourceRange } from "./sourceRange";

export type LiveSettings = {
  task_id: string;
  phase: "queued" | "source" | "selection" | "segments" | "render" | "locked";
  url: string | null;
  folder_task_id: string | null;
  clip_count: number;
  reserved: number | null;
  asset_count: number;
  caption_style: CaptionStyleValue;
  aspect_ratio: ClipRatio | null;
  niche: string | null;
  source_window: [number, number] | null;
  source_percent: [number, number] | null;
  copyright_check: boolean | null;
  tail_buffer_seconds: number;
  thumbnail_outro_seconds: number;
};

export function locksFor(phase?: LiveSettings["phase"]) {
  return {
    range: !!phase && phase !== "queued",
    niche: !!phase && phase !== "queued" && phase !== "source",
    finishing: phase === "segments" || phase === "render" || phase === "locked",
    render: phase === "render" || phase === "locked",
    folder: phase === "locked",
  };
}

export function savedRange(job?: LiveSettings): SourceRange | undefined {
  const pair = job?.source_percent ?? job?.source_window;
  return pair ? { start: pair[0], end: pair[1], percent: !!job?.source_percent } : undefined;
}

export function changedSettings(job: LiveSettings, config: RecipeConfig, rangeEdited: boolean) {
  const patch: UpdateActiveTaskOptionsPayload = {};
  const locks = locksFor(job.phase);
  if (!locks.folder && config.folderTaskId !== (job.folder_task_id ?? undefined))
    patch.folder_task_id = config.folderTaskId ?? null;
  if (!locks.range && rangeEdited) {
    const r = config.sourceRange;
    patch.range = !r ? null : r.percent
      ? { start_percent: r.start, end_percent: r.end }
      : { start_sec: r.start, end_sec: r.end };
  }
  if (!locks.niche && config.template !== (job.niche || "general")) patch.niche = config.template;
  if (!locks.render) {
    const before = job.caption_style.overrides ?? {};
    const after = config.captionStyle.overrides;
    if (job.caption_style.preset !== config.captionStyle.preset ||
        (before.language ?? "en") !== after.language ||
        (before.position_mode ?? "auto") !== after.position_mode ||
        (before.colorway ?? "yellow") !== after.colorway) {
      patch.caption_style = { ...config.captionStyle, overrides: { ...before, ...after } };
    }
    if (config.aspectRatio !== (job.aspect_ratio || "9:16")) patch.aspect_ratio = config.aspectRatio;
  }
  if (!locks.finishing) {
    if (config.includeNaturalTail !== (job.tail_buffer_seconds > 0))
      patch.tail_buffer_seconds = config.includeNaturalTail ? 5 : 0;
    if (config.includeThumbnailOutro !== (job.thumbnail_outro_seconds > 0))
      patch.thumbnail_outro_seconds = config.includeThumbnailOutro ? 4 : 0;
  }
  return patch;
}
