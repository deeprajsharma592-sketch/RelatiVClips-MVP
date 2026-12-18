import { expect, it } from "vitest";
import type { RecipeConfig } from "@/components/dashboard/PreGenConfigModal";
import { changedSettings, locksFor, savedRange, type LiveSettings } from "./liveClipSettings";

const job: LiveSettings = {
  phase: "queued", task_id: "job", url: null, folder_task_id: "folder", clip_count: 3,
  asset_count: 1, reserved: 600, caption_style: { preset: "impact", overrides: {} },
  aspect_ratio: "9:16", niche: "gaming", source_window: [60, 120], source_percent: null,
  copyright_check: true, tail_buffer_seconds: 5, thumbnail_outro_seconds: 4,
};
const draft = {
  template: "podcast", clipCount: 1, folderTaskId: undefined, aspectRatio: "1:1",
  captionStyle: { preset: "impact", overrides: { colorway: "yellow", language: "hi", position_mode: "auto" } },
  sourceRange: { start: 10, end: 40, percent: true },
  includeNaturalTail: false, includeThumbnailOutro: false,
} as RecipeConfig;

it.each([
  ["queued", ["range", "niche", "caption_style", "aspect_ratio", "tail_buffer_seconds", "thumbnail_outro_seconds", "folder_task_id"]],
  ["source", ["niche", "caption_style", "aspect_ratio", "tail_buffer_seconds", "thumbnail_outro_seconds", "folder_task_id"]],
  ["selection", ["caption_style", "aspect_ratio", "tail_buffer_seconds", "thumbnail_outro_seconds", "folder_task_id"]],
  ["segments", ["caption_style", "aspect_ratio", "folder_task_id"]],
  ["render", ["folder_task_id"]],
  ["locked", []],
] as const)("only sends fields still available in %s", (phase, fields) => {
  const patch = changedSettings({ ...job, phase }, draft, true);
  expect(Object.keys(patch).sort()).toEqual([...fields].sort());
});

it("keeps the original range units when the preview resolves and only the folder changes", () => {
  const percentJob: LiveSettings = { ...job, source_window: null, source_percent: [10, 40] };
  expect(savedRange(percentJob)).toEqual(draft.sourceRange);
  expect(savedRange(job)).toEqual({ start: 60, end: 120, percent: false });
  expect(changedSettings(percentJob, {
    ...draft, template: "gaming", includeNaturalTail: true, includeThumbnailOutro: true,
    aspectRatio: "9:16", captionStyle: { preset: "impact", overrides: { colorway: "yellow", language: "en", position_mode: "auto" } },
  }, false)).toEqual({ folder_task_id: null });
});

it("keeps the new-job form fully editable and supports resetting a trim", () => {
  expect(Object.values(locksFor()).some(Boolean)).toBe(false);
  expect(changedSettings(job, draft, true).range).toEqual({ start_percent: 10, end_percent: 40 });
  expect(changedSettings(job, { ...draft, sourceRange: undefined }, true).range).toBeNull();
});
