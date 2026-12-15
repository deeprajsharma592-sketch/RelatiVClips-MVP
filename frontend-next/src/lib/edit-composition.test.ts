import { describe, expect, it } from "vitest";
import {
  activeSegment,
  buildCompositionScene,
  CAPTION_STYLES,
  captionMotion,
  captionStyleFor,
  gradeFilter,
  gradeFilterForDocument,
  HERO_STYLE_DEFAULTS,
  heroStyleFor,
  interpolateCrop,
  panelCropStyle,
  panelsForSegment,
  PRIMARY_STYLE_IDS,
  PRIMARY_STYLE_META,
  punchZoomScale,
  resolveStyleMeta,
  shakeSteps,
  timelineBands,
} from "./edit-composition";
import { DEMO_BLUR_FIT, DEMO_SINGLE_FACE, DEMO_STACK } from "./demo-edits";
import type { EditDocument } from "./edit-document";

describe("crop keyframes", () => {
  it("interpolates linearly between keyframes", () => {
    const crop = interpolateCrop(
      [
        { t: 0, x: 0.2, y: 0.1, w: 0.4, h: 0.6 },
        { t: 2, x: 0.4, y: 0.3, w: 0.2, h: 0.2 },
      ],
      1,
    );
    expect(crop?.x).toBeCloseTo(0.3);
    expect(crop?.y).toBeCloseTo(0.2);
    expect(crop?.w).toBeCloseTo(0.3);
    expect(crop?.h).toBeCloseTo(0.4);
  });

  it("holds the last keyframe after the end", () => {
    const crop = interpolateCrop([{ t: 2, x: 0.2, y: 0.1, w: 0.4, h: 0.6 }], 9);
    expect(crop).toEqual({ x: 0.2, y: 0.1, w: 0.4, h: 0.6 });
  });

  it("maps a normalised crop onto a 1080x1920 panel exactly", () => {
    const panel = panelsForSegment(DEMO_SINGLE_FACE.layout_segments[0])[0];
    const style = panelCropStyle(panel, { x: 0.3, y: 0.1, w: 0.25, h: 0.5 });
    expect(style.width).toBeCloseTo(1080 / 0.25);
    expect(style.height).toBeCloseTo(1920 / 0.5);
    expect(style.left).toBeCloseTo(-0.3 * (1080 / 0.25));
    expect(style.top).toBeCloseTo(-0.1 * (1920 / 0.5));
    expect(style.objectFit).toBe("cover");
  });

  it("emits two half-height panels for stack_2", () => {
    const panels = panelsForSegment(DEMO_STACK.layout_segments[0]);
    expect(panels).toHaveLength(2);
    expect(panels[0]).toMatchObject({ slot: 0, y: 0, height: 960 });
    expect(panels[1]).toMatchObject({ slot: 1, y: 960, height: 960 });
  });

  it("emits a blurred cover layer plus a contained foreground for blur_fit", () => {
    const panels = panelsForSegment(DEMO_BLUR_FIT.layout_segments[0]);
    expect(panels.map((panel) => panel.mode)).toEqual(["cover-blur", "contain"]);
    const foreground = panelCropStyle(panels[1], { x: 0, y: 0, w: 1, h: 1 });
    expect(foreground.objectFit).toBe("contain");
    expect(foreground.width).toBe(1080);
  });

  it("keeps each host and the entire screen in separate grid slots", () => {
    const panels = panelsForSegment({
      t0: 0, t1: 3, type: "stack_n",
      crops: [1, 2, 3, 4].map(track_id => ({ track_id, keyframes: [] })),
      scene: { panel: "fit", position: "bottom", height_frac: 0.32 },
    });
    expect(panels.map(panel => panel.slot)).toEqual([0, 1, 2, 3, 4]);
    expect(panels[4]).toMatchObject({ y: 1306, height: 614, mode: "contain" });
    expect(panels[3]).toMatchObject({ x: 540, y: 653, height: 653 });
  });

  it("stacks a one-crop facecam with its scene panel", () => {
    const panels = panelsForSegment({
      t0: 0,
      t1: 5,
      type: "facecam_stack",
      scene: { panel: "fit", position: "bottom" },
      crops: [
        {
          track_id: 7,
          keyframes: [{ t: 0, x: 0.6, y: 0.05, w: 0.3, h: 0.3 }],
        },
      ],
    });
    expect(panels).toHaveLength(2);
    expect(panels[0]).toMatchObject({ fullFrame: true, y: 960, height: 960 });
    expect(panels[1]).toMatchObject({ y: 0, height: 960, cropTrack: 0 });
  });
});

describe("active segment", () => {
  it("returns the segment covering the frame", () => {
    expect(activeSegment(DEMO_SINGLE_FACE, 0.1)?.t0).toBe(0);
    expect(activeSegment(DEMO_SINGLE_FACE, 2.6)?.t0).toBe(2.6);
    expect(activeSegment(DEMO_SINGLE_FACE, 99)?.t1).toBe(DEMO_SINGLE_FACE.duration);
  });

  it("builds the JSON->DOM scene at a frame", () => {
    const scene = buildCompositionScene(DEMO_SINGLE_FACE, 1.3, { styleId: "hormozi" });
    expect(scene.panels).toHaveLength(1);
    expect(scene.captions).toHaveLength(1);
    expect(scene.captions[0].words.map((word) => word.text)).toEqual(["$10,000", "in", "30 days"]);
    expect(scene.captions[0].words[0].emphasis).toBe(true);
    expect(scene.captions[0].style.id).toBe("hormozi");
    expect(scene.bands.some((band) => band.kind === "sfx")).toBe(true);
  });
});

describe("caption motion presets", () => {
  it("uses the same in/out windows as the Python caption block", () => {
    const motion = captionMotion("pop", 1);
    expect(motion.inDuration).toBeCloseTo(0.32);
    expect(motion.outDuration).toBeCloseTo(0.14);
    expect(motion.from.scale).toBeCloseTo(0.86);
    expect(motion.ease).toBe("back.out(1.7)");
  });

  it("maps all seven animations to a transform/opacity/filter start", () => {
    for (const anim of [
      "swipe_up",
      "swipe_down",
      "swipe_left",
      "swipe_right",
      "bounce_scale",
      "blur_scale",
      "pop",
    ] as const) {
      const motion = captionMotion(anim, 1);
      expect(motion.from.opacity).toBe(0);
      expect(Object.keys(motion.from).some((key) => ["x", "y", "scale", "filter"].includes(key))).toBe(true);
    }
  });
});

describe("seeded camera fx", () => {
  it("is deterministic for the same seed", () => {
    expect(shakeSteps(7, 0.5, 0.65)).toEqual(shakeSteps(7, 0.5, 0.65));
  });

  it("changes with the seed", () => {
    expect(shakeSteps(7, 0.5, 0.65)).not.toEqual(shakeSteps(8, 0.5, 0.65));
  });

  it("stays inside the amplitude envelope and has a positive step duration", () => {
    const steps = shakeSteps(7, 1, 1);
    expect(Math.abs(steps[0].x)).toBeLessThanOrEqual(34);
    expect(steps.every((step) => Math.abs(step.x) <= 34 && Math.abs(step.y) <= 26)).toBe(true);
    expect(steps.every((step) => step.duration > 0)).toBe(true);
  });

  it("maps intensity onto a punch-zoom scale", () => {
    expect(punchZoomScale(0)).toBe(1);
    expect(punchZoomScale(0.5)).toBeCloseTo(1.08);
    expect(punchZoomScale(5)).toBeCloseTo(1.16);
  });
});

describe("timeline bands", () => {
  it("exposes one band per layout segment, caption, fx and cue", () => {
    const bands = timelineBands(DEMO_SINGLE_FACE);
    expect(bands.filter((band) => band.kind === "layout")).toHaveLength(2);
    expect(bands.filter((band) => band.kind === "caption")).toHaveLength(4);
    expect(bands.filter((band) => band.kind === "fx")).toHaveLength(3);
    expect(bands.filter((band) => band.kind === "sfx")).toHaveLength(3);
  });
});

describe("flagship p1/p2/p3 styles and legacy aliases", () => {
  it("exports PRIMARY_STYLE_IDS and human labels for p1, p2, p3", () => {
    expect(PRIMARY_STYLE_IDS).toEqual(["p1", "p2", "p3"]);
    expect(PRIMARY_STYLE_META.p1.label).toBe("Punchy Kinetic");
    expect(PRIMARY_STYLE_META.p2.label).toBe("Hero Depth");
    expect(PRIMARY_STYLE_META.p3.label).toBe("Editorial Callout");
  });

  it("resolves p1/p2/p3 and keeps legacy caption/hero aliases intact", () => {
    for (const id of ["p1", "p2", "p3", "hormozi", "clean", "karaoke"]) {
      expect(CAPTION_STYLES[id]?.id).toBe(id);
      expect(captionStyleFor(null, id).id).toBe(id);
    }
    for (const id of ["p1", "p2", "p3", "text-behind", "hormozi"]) {
      expect(HERO_STYLE_DEFAULTS[id]).toBeTruthy();
      expect(heroStyleFor(id)).toEqual(HERO_STYLE_DEFAULTS[id]);
    }
    expect(resolveStyleMeta("hormozi").id).toBe("p1");
    expect(resolveStyleMeta("text-behind").id).toBe("p2");
    expect(resolveStyleMeta("clean").id).toBe("p3");
  });

  it("uses doc.style and meta.style_overrides.style in buildCompositionScene", () => {
    const base: EditDocument = {
      ...DEMO_SINGLE_FACE,
      style: "p3",
      captions: DEMO_SINGLE_FACE.captions.map(caption => ({ ...caption, style: undefined })),
    };
    const aiScene = buildCompositionScene(base, 1.3);
    expect(aiScene.captions[0].style.id).toBe("p3");

    const overridden: EditDocument = {
      ...base,
      meta: {
        ...base.meta,
        style_overrides: { style: "p2" },
      },
    };
    const overrideScene = buildCompositionScene(overridden, 1.3);
    expect(overrideScene.captions[0].style.id).toBe("p2");
  });
});

describe("gradeFilter extraction", () => {
  it("returns undefined when no numeric grade overrides exist", () => {
    expect(gradeFilter(undefined)).toBeUndefined();
    expect(gradeFilter({})).toBeUndefined();
    expect(gradeFilter({ look: "neutral", tone: "balanced" })).toBeUndefined();
    expect(gradeFilterForDocument(DEMO_SINGLE_FACE)).toBeUndefined();
  });

  it("computes CSS brightness/contrast/saturate from css_* or T1 flat keys", () => {
    expect(
      gradeFilter({
        css_brightness: 1.06,
        css_contrast: 1.14,
        css_saturate: 1.2,
      }),
    ).toBe("brightness(1.06) contrast(1.14) saturate(1.2)");

    expect(
      gradeFilter({
        brightness: 0.94,
        contrast: 1.1,
        css_brightness: 1.5,
      }),
    ).toBe("brightness(0.94) contrast(1.1) saturate(1)");
  });

  it("clamps extreme values and applies gradeFilter onto composition panels", () => {
    expect(gradeFilter({ brightness: 9, saturate: -1 })).toBe("brightness(2.5) contrast(1) saturate(0)");

    const gradedDoc: EditDocument = {
      ...DEMO_BLUR_FIT,
      meta: {
        style_overrides: {
          style: "p1",
          grade: { css_brightness: 1.04, css_contrast: 1.08, css_saturate: 1.12 },
        },
      },
    };
    const scene = buildCompositionScene(gradedDoc, 0.5);
    expect(scene.panels[0].style.filter).toContain("blur(32px)");
    expect(scene.panels[0].style.filter).toContain("brightness(1.04) contrast(1.08) saturate(1.12)");
    expect(scene.panels[1].style.filter).toBe("brightness(1.04) contrast(1.08) saturate(1.12)");
  });
});
