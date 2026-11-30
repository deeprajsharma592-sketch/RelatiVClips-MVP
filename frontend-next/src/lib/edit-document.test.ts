import { describe, expect, it } from "vitest";
import {
  applyEditPatch,
  buildDraftEditDocument,
  readEditDocument,
  validateEditDocument,
  type EditDocument,
} from "./edit-document";
import type { Clip } from "@/types";
import { DEMO_SINGLE_FACE, DEMO_STACK } from "./demo-edits";

const clip: Clip = {
  clip_id: "clip_1",
  start: 10,
  end: 20,
  duration_s: 10,
  caption: "this is a test",
  viral_title: "Test clip",
  hashtags: "",
  file_path: "/tmp/source.mp4",
  file_size_mb: 1,
  created_at: "2026-12-01T00:00:00Z",
  caption_words: [
    { w: "this", start: 10.2, end: 10.6, emph: 0 },
    { w: "is", start: 10.6, end: 10.8, emph: 0 },
    { w: "a", start: 10.8, end: 10.9, emph: 0 },
    { w: "$10,000", start: 11.2, end: 12.0, emph: 1 },
  ],
};

describe("edit.json reading", () => {
  it("builds a safe draft from clip metadata without inventing fx or sfx", () => {
    const draft = buildDraftEditDocument(clip, { sourceUrl: "/download/clip_1" });
    expect(draft.layout_segments).toHaveLength(1);
    expect(draft.layout_segments[0].type).toBe("blur_fit");
    expect(draft.fx).toEqual([]);
    expect(draft.sfx).toEqual([]);
    expect(draft.captions.length).toBeGreaterThan(0);
    expect(draft.captions[0].words[0].w).toBe("this");
    expect(draft.captions[0].words[0].t0).toBeCloseTo(0.2);
    expect(draft.captions.at(-1)?.t1).toBeLessThanOrEqual(draft.duration);
  });

  it("marks the money word as emphasis in the draft", () => {
    const draft = buildDraftEditDocument(clip);
    const moneyGroup = draft.captions.find((caption) =>
      caption.words.some((word) => word.w === "$10,000"),
    );
    expect(moneyGroup).toBeTruthy();
    if (moneyGroup) {
      const index = moneyGroup.words.findIndex((word) => word.w === "$10,000");
      expect(moneyGroup.emphasis).toContain(index);
    }
  });

  it("normalises and clamps a malformed server document", () => {
    const read = readEditDocument({
      clip_id: "x",
      duration: 3,
      layout_segments: [
        { t0: 0, t1: 3, type: "single_face", crops: [{ track_id: 1, keyframes: [{ t: 0, x: -0.2, y: 0, w: 1.4, h: 0.9 }] }] },
      ],
      captions: [],
      fx: [{ t: 0.1, type: "shake", intensity: 2, dur: 0.01, seed: 0 }],
    });
    const keyframe = read.doc.layout_segments[0].crops[0].keyframes[0];
    expect(keyframe.x).toBeGreaterThanOrEqual(0);
    expect(keyframe.x + keyframe.w).toBeLessThanOrEqual(1.0001);
    expect(read.doc.fx[0].intensity).toBe(1);
    expect(read.doc.fx[0].dur).toBeGreaterThanOrEqual(0.08);
    expect(read.doc.fx[0].seed).toBe(1);
  });

  it("keeps the layout engine's additive scene and diagnostics", () => {
    const read = readEditDocument({
      clip_id: "x",
      duration: 4,
      layout_segments: [
        {
          t0: 0,
          t1: 4,
          type: "facecam_stack",
          scene: { panel: "fit", position: "bottom" },
          crops: [{ track_id: 3, keyframes: [{ t: 0, x: 0.6, y: 0.05, w: 0.3, h: 0.3 }] }],
        },
      ],
      captions: [],
      fx: [],
      layout_diagnostics: { min_dwell_s: 1.5, reasons: ["corner_facecam"] },
    });
    expect(read.doc.layout_segments[0].scene?.position).toBe("bottom");
    expect(read.doc.layout_diagnostics).toMatchObject({ min_dwell_s: 1.5 });
  });

  it("applies only the layer unlocked by a stage", () => {
    const base = DEMO_SINGLE_FACE;
    const patched = applyEditPatch(
      base,
      {
        layout_segments: DEMO_STACK.layout_segments,
        captions: [],
        fx: [],
      },
      "layout_ready",
    );
    expect(patched.layout_segments[0].type).toBe("stack_2");
    expect(patched.captions).toEqual(base.captions);
    expect(patched.fx).toEqual(base.fx);
  });

  it("keeps structural fields such as duration when a stage patch omits them", () => {
    const patched = applyEditPatch(DEMO_SINGLE_FACE, { captions: [] }, "captions_ready");
    expect(patched.duration).toBe(DEMO_SINGLE_FACE.duration);
    expect(patched.captions).toEqual([]);
  });

  it("reports the frozen contract violations with JSON paths", () => {
    const bad: EditDocument = {
      ...DEMO_SINGLE_FACE,
      layout_segments: [
        {
          t0: 0,
          t1: 5.04,
          type: "single_face",
          crops: [{ track_id: 1, keyframes: [{ t: 0, x: 0.2, y: 0.2, w: 0, h: 0.5 }] }],
        },
      ],
    };
    const errors = validateEditDocument(bad);
    expect(errors.some((error) => error.includes("w/h must be > 0"))).toBe(true);
  });
});
