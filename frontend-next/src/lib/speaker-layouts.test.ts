import { expect, it } from "vitest";
import { resolveSpeakerLayoutState } from "./speaker-layouts";
import type { UnifiedScene, UnifiedTimeline } from "./unified-edit-api";

function resolve(params: Record<string, unknown>, t = .25) {
  const scene: UnifiedScene = { id: "s", primitive: "speaker_camera", start: 0, end: 6, params };
  const timeline: UnifiedTimeline = { width: 540, height: 960, fps: 30, duration: 6,
    scenes: [scene], assets: { before: {}, after: {} } };
  return resolveSpeakerLayoutState(timeline, scene, t);
}

it("changes approved screenshots on cue and skips missing assets", () => {
  const params = { speaker_layout: "anchored_screen_steps", screen_steps: [
    { asset_id: "before", at_rel: 0 }, { asset_id: "missing", at_rel: 1 },
    { asset_id: "after", at_rel: 3 }] };
  expect(resolve(params).step_state?.active_step.asset_id).toBe("before");
  expect(resolve(params, 3.1).step_state?.active_step.asset_id).toBe("after");
  expect(resolve({ ...params, screen_steps: [] }).render_mode).toBe("speaker_camera");
});

it.each(["pip", "divider", "presenter_inset"])("keeps %s inside the frame", (speaker_layout) => {
  const state = resolve({ speaker_layout, asset_id: "before", chapter_tabs: ["Plan", "Result"] });
  expect(state.chapter_bar?.tabs.length).toBe(2);
  for (const rect of [state.speaker_rect!, state.visual_rect!]) {
    expect(rect.x + rect.w).toBeLessThanOrEqual(540);
    expect(rect.y + rect.h).toBeLessThanOrEqual(960);
  }
});

it("does not infer a mask and warns on an unreadable recap", () => {
  expect(resolve({ speaker_layout: "masked_keyword", keyword: "Build" }).mask_applied).toBe(false);
  expect(resolve({ speaker_layout: "recap", bullets: ["word ".repeat(40)] }).recap_state?.sufficient_reading_time).toBe(false);
});
