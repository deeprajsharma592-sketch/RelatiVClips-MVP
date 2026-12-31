import type { RecipeConfig } from "@/components/dashboard/PreGenConfigModal";
import { clipSourceUrl } from "./youtube";

export function clipLaunchUrl(source: string, config: RecipeConfig) {
  const u = clipSourceUrl(source);
  if (!u) throw new Error("Invalid YouTube link");
  const styleQuery = config.captionStyle
    ? `&captionStyle=${encodeURIComponent(JSON.stringify(config.captionStyle))}`
    : "";
  const finishQuery = `&aspectRatio=${encodeURIComponent(config.aspectRatio)}&tailBuffer=${config.includeNaturalTail ? 5 : 0}&thumbnailOutro=${config.includeThumbnailOutro ? 4 : 0}&clipCount=${config.clipCount}${config.copyrightCheck ? "&copyrightCheck=1" : ""}&enableEditing=${config.enableEditing ? 1 : 0}&niche=${encodeURIComponent(config.template)}&motion=${config.enableMotionGraphics ? 1 : 0}&sfx=${config.enableAutoSfx ? 1 : 0}`;
  const range = config.sourceRange;
  const rangeQuery = range
    ? `&startSec=${range.start}&endSec=${range.end}${range.percent ? "&rangeUnit=percent" : ""}`
    : "";
  const folderQuery = config.folderTaskId
    ? `&folder=${encodeURIComponent(config.folderTaskId)}`
    : "";

  return `/dashboard/workspace?url=${encodeURIComponent(u)}${styleQuery}${finishQuery}${rangeQuery}${folderQuery}&submission=${crypto.randomUUID()}`;
}

export function clipTaskUrl(taskId: string) {
  return `/dashboard/workspace?taskId=${encodeURIComponent(taskId)}`;
}
