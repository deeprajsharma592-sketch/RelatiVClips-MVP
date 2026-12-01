import { describe, expect, it } from "vitest";
import {
  applyEditPatch,
  buildDraftEditDocument,
  readEditDocument,
  validateEditDocument,
  type EditDocument,
} from "./edit-document";
import {
  heroFontSizePx,
  heroMotion,
  heroParallaxScale,
  heroStyleFor,
  matchingMatteForHero,
} from "./edit-composition";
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

  it("applies matte and hero data as one live preview layer", () => {
    const patched = applyEditPatch(
      DEMO_SINGLE_FACE,
      {
        hero_text: [{ t0: 0.5, t1: 1.4, word: "BUILD", anim: "slam_scale", color_idx: 0 }],
        matte_ranges: [{
          t0: 0.5,
          t1: 1.4,
          enabled: true,
          proxy_path: "/api/v1/edit/matte/hash/cutout_0_proxy.webm",
          cutout_path: "/tmp/cutout.webm",
          qc: {
            accepted: true,
            reason: "ok",
            model: "modnet-onnx",
            sampled_frames: 27,
            processing_seconds: 0.4,
            side_top_edge_ratio: 0.05,
            face_coverage: 0.92,
            mask_to_face_ratio: 3.8,
          },
        }],
      },
      "matte_ready",
    );
    expect(patched.hero_text[0]).toMatchObject({ word: "BUILD", anim: "slam_scale", enabled: true });
    expect(patched.matte_ranges[0].qc.accepted).toBe(true);
    expect(patched.matte_ranges[0].qc.model).toBe("modnet-onnx");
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

describe("hero text-behind composition helpers", () => {
  it("fails closed when matching matte is unaccepted or lacks proxy_path", () => {
    const hero = {
      t0: 0.5,
      t1: 1.5,
      word: "BUILD",
      anim: "slam_scale" as const,
      color_idx: 0,
      enabled: true,
      x_pct: 50,
      y_pct: 28,
      width_pct: 90,
    };
    const accepted = {
      t0: 0.5,
      t1: 1.5,
      enabled: true,
      proxy_path: "/api/v1/edit/matte/hash/cutout_0_proxy.webm",
      qc: { accepted: true, reason: "ok", sampled_frames: 30, processing_seconds: 0.5 },
    };
    const withAccepted: EditDocument = { ...DEMO_SINGLE_FACE, hero_text: [hero], matte_ranges: [accepted] };
    expect(matchingMatteForHero(withAccepted, hero)).toEqual(accepted);

    const noProxy: EditDocument = {
      ...DEMO_SINGLE_FACE,
      hero_text: [hero],
      matte_ranges: [{ ...accepted, proxy_path: "" }],
    };
    expect(matchingMatteForHero(noProxy, hero)).toBeNull();

    const rejected: EditDocument = {
      ...DEMO_SINGLE_FACE,
      hero_text: [hero],
      matte_ranges: [
        { ...accepted, qc: { accepted: false, reason: "temporal_flicker", sampled_frames: 30, processing_seconds: 0.5 } },
      ],
    };
    expect(matchingMatteForHero(rejected, hero)).toBeNull();
  });

  it("resolves text-behind style tokens, motion presets, and locked parallax", () => {
    const style = heroStyleFor("text-behind");
    expect(style.maxFontSize).toBe(380);
    expect(style.outlineWidth).toBe(2);
    expect(style.uppercase).toBe(true);
    expect(style.parallaxPx).toBeGreaterThan(0);

    const slam = heroMotion("slam_scale", 1.0, style);
    expect(slam.from.scale).toBeCloseTo(1.4);
    expect(slam.from.filter).toBe("blur(14px)");
    expect(slam.ease).toBe("expo.out");
    expect(heroFontSizePx("BUILD", 90, style.maxFontSize)).toBeGreaterThan(120);

    const hero = {
      t0: 0.5,
      t1: 1.5,
      word: "BUILD",
      anim: "slam_scale" as const,
      color_idx: 0,
      enabled: true,
      x_pct: 50,
      y_pct: 28,
      width_pct: 90,
    };
    const doc: EditDocument = {
      ...DEMO_SINGLE_FACE,
      fx: [],
      hero_text: [hero],
      matte_ranges: [
        {
          t0: 0.5,
          t1: 1.5,
          enabled: true,
          proxy_path: "/api/v1/edit/matte/hash/cutout_0_proxy.webm",
          qc: { accepted: true, reason: "ok", sampled_frames: 30, processing_seconds: 0.5 },
        },
      ],
    };
    expect(heroParallaxScale(doc, 1.0, style)).toBeGreaterThan(1);
    const withFxClash: EditDocument = {
      ...doc,
      fx: [{ t: 0.4, type: "punch_zoom", intensity: 0.5, dur: 0.8, seed: 1 }],
    };
    expect(heroParallaxScale(withFxClash, 1.0, style)).toBe(1);
  });
});
