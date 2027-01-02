import { describe, expect, it } from "vitest";
import {
  auditCounterAgainstTranscript,
  computeArcFlowState,
  computeComparisonState,
  computeCounterDisplay,
  computeSceneTransitionState,
  computeStepCardsState,
  easeOutCubic,
  extractTranscriptNumbers,
  resolveConceptHeader,
  resolveSurfaceColors,
  kineticHeadline,
  headlineInkOffset,
  speakerShade,
  speakerWindow,
} from "./unified-preview-math";
import type { UnifiedScene } from "./unified-edit-api";

describe("unified-preview-math compositor parity", () => {
  it("matches primitives.py _draw_counter on Paper Boat scene_4 (0->75 mg) during AND after ramp", () => {
    // Paper Boat ue_679fc98c05ec44 scene_4: start=5.82, end=6.67 (dur=0.85), 0->75 mg
    const dur = 6.67 - 5.82;
    const params = {
      diagram_kind: "counter",
      start_value: 0,
      end_value: 75,
      prefix: "",
      suffix: " mg",
    };

    // During ramp at t=6.22s (rel=0.40s): primitives.py renders "72 mg", NOT linear "44 mg"!
    const mid = computeCounterDisplay(6.22 - 5.82, dur, params);
    expect(mid.value).toBe(72);
    expect(mid.text).toBe("72 mg");
    expect(mid.settled).toBe(false);

    // After ramp at t=6.55s (rel=0.73s > 0.85 * 0.72 = 0.612s): settled at "75 mg"
    const end = computeCounterDisplay(6.55 - 5.82, dur, params);
    expect(end.value).toBe(75);
    expect(end.text).toBe("75 mg");
    expect(end.settled).toBe(true);
  });

  it("formats prefixes, thousands separators, and default '%' suffix identically to Python", () => {
    const dollars = computeCounterDisplay(1.2, 1.5, {
      start_value: 0,
      end_value: 12500,
      prefix: "$",
      suffix: "",
    });
    expect(dollars.text).toBe("$12,500");

    const pct = computeCounterDisplay(1.2, 1.5, {
      start_value: 0,
      end_value: 92,
    });
    expect(pct.text).toBe("92%");
    expect(easeOutCubic(0)).toBe(0);
    expect(easeOutCubic(1)).toBe(1);
  });

  it("applies true crossfade opacity WITHOUT a dark wash, and V-curve dip wash for dip_dark/dip_paper", () => {
    const prev: UnifiedScene = {
      id: "scene_1",
      primitive: "speaker_camera",
      start: 0,
      end: 3.0,
      params: {},
    };
    const crossfadeScene: UnifiedScene = {
      id: "scene_2",
      primitive: "concept_diagram",
      start: 3.0,
      end: 5.0,
      params: { transition_in: "crossfade" },
    };

    // Mid-crossfade (dt=0.08s of 0.16s -> alpha=0.5, dipColor=null, dipOpacity=0)
    const cf = computeSceneTransitionState(3.08, crossfadeScene, prev, 0.16);
    expect(cf.kind).toBe("crossfade");
    expect(cf.showOutgoing).toBe(true);
    expect(cf.incomingOpacity).toBeCloseTo(0.5, 5);
    expect(cf.dipColor).toBeNull();
    expect(cf.dipOpacity).toBe(0);

    // After crossfade completes
    const cfDone = computeSceneTransitionState(3.2, crossfadeScene, prev, 0.16);
    expect(cfDone.kind).toBe("none");
    expect(cfDone.incomingOpacity).toBe(1);
    expect(cfDone.showOutgoing).toBe(false);

    // Hard cut has zero transition
    const cutScene: UnifiedScene = {
      ...crossfadeScene,
      params: { transition_in: "cut" },
    };
    expect(computeSceneTransitionState(3.02, cutScene, prev, 0.16).kind).toBe("none");

    // dip_paper: dip_dur = max(0.16, 0.16 * 1.6) = 0.256s
    const dipPaper: UnifiedScene = {
      ...crossfadeScene,
      params: { transition_in: "dip_paper" },
    };
    // First half (phase < 0.45): shows outgoing fading to paper
    const dipFirst = computeSceneTransitionState(3.06, dipPaper, prev, 0.16);
    expect(dipFirst.kind).toBe("dip_paper");
    expect(dipFirst.showOutgoing).toBe(true);
    expect(dipFirst.dipColor).toBe("#F4F1EA");
    expect(dipFirst.dipOpacity).toBeGreaterThan(0.4);

    // Second half (phase >= 0.45): shows incoming fading from paper
    const dipSecond = computeSceneTransitionState(3.18, dipPaper, prev, 0.16);
    expect(dipSecond.kind).toBe("dip_paper");
    expect(dipSecond.showOutgoing).toBe(false);
    expect(dipSecond.incomingOpacity).toBe(1);
    expect(dipSecond.dipColor).toBe("#F4F1EA");
    expect(dipSecond.dipOpacity).toBeGreaterThan(0);
    expect(dipSecond.dipOpacity).toBeLessThan(1);
  });

  it("matches arc_flow, step_cards, comparison, and header_phases timing", () => {
    const arc = computeArcFlowState(1.2, 2.0, {
      nodes: ["Idea", "Build", "Ship", "Grow"],
    });
    expect(arc.nodes).toHaveLength(4);
    expect(arc.nodes[0]).toMatchObject({ x: 140, y: 1027 });
    expect(arc.nodes[3]).toMatchObject({ x: 939, y: 1027 });
    expect(computeArcFlowState(0, 3, { diagram_y_norm: .5 }).cursorY).toBe(960);
    expect(arc.progress).toBeGreaterThan(0.5);
    expect(arc.nodes[0].reached).toBe(true);

    const steps = computeStepCardsState(0.7, 2.4, {
      nodes: ["Hook", "Proof", "Payoff"],
    });
    expect(steps[0].visible).toBe(true);
    expect(steps[1].visible).toBe(true);
    expect(steps[2].visible).toBe(false);
    expect(steps[1].isLatest).toBe(true);

    const [left, right] = computeComparisonState(0.2, 2.0, {
      left: { label: "OLD", title: "Slow" },
      right: { label: "NEW", title: "Instant", highlight: true },
    });
    expect(left.visible).toBe(true);
    expect(right.visible).toBe(false);

    const hdr = resolveConceptHeader(1.5, {
      kicker: "FIRST",
      hero: "Start",
      header_phases: [{ at_rel: 1.0, kicker: "SECOND", hero: "Payoff" }],
    });
    expect(hdr).toEqual({ kicker: "SECOND", hero: "Payoff" });
  });

  it("audits counter target numbers against spoken transcript", () => {
    expect(
      extractTranscriptNumbers(
        "Paper Boat Zero Dark Roast has seventy five mg of caffeine and 0 sugar.",
      ),
    ).toEqual([0, 75]);

    const ok = auditCounterAgainstTranscript(
      { end_value: 75, suffix: " mg" },
      "It has 75 mg of caffeine per bottle.",
    );
    expect(ok.grounded).toBe(true);

    const bad = auditCounterAgainstTranscript(
      { end_value: 150, suffix: " mg" },
      "It has 75 mg of caffeine per bottle.",
    );
    expect(bad.grounded).toBe(false);
  });

  it("matches surfaces.py surface_colors exactly (paper uses primary accent, not yellow)", () => {
    const pal = {
      primary: "#113ABD",
      paper: "#F4EFDF",
      ink: "#161721",
      accent: "#FFDA68",
      dark: "#0C101C",
      light_text: "#F4EFDF",
      muted_text: "#C4CEE8",
    };
    expect(resolveSurfaceColors("paper", pal)).toMatchObject({
      bg: "#F4EFDF",
      text: "#161721",
      accent: "#113ABD",
    });
    expect(resolveSurfaceColors("dark", pal)).toMatchObject({
      bg: "#0C101C",
      text: "#F4EFDF",
      accent: "#FFDA68",
    });
    expect(resolveSurfaceColors("primary", pal)).toMatchObject({
      bg: "#113ABD",
      text: "#F4EFDF",
      accent: "#FFDA68",
    });
  });
});

describe("speaker framing", () => {
  it("anchors a 3:4 demo to the exported inset and preserves its entire width", () => {
    const fit = { fit_mode: "fit_width", fit_y_norm: 0.05, crop_x: 0.348 };
    expect(speakerWindow(3/4, 9/16, fit, 0)).toMatchObject({
      top: 0.05, height: 0.75, x: 0, w: 1, h: 1,
    });
    expect(speakerWindow(3/4, 9/16, { ...fit, fit_y_norm: 0.8 }, 0).top).toBe(0.25);
  });

  it("centers cover crops on the subject and clamps motion at the edge", () => {
    const params = { crop_x: 0.4, motion: "push_in", zoom_amount: 0.25, flip_x: true };
    const start = speakerWindow(1.5, 9/16, params, 0);
    expect(start.x + start.w / 2).toBeCloseTo(0.4);
    expect(start.flip).toBe(true);
    const end = speakerWindow(1.5, 9/16, { ...params, crop_x: 1 }, 1);
    expect(end.x + end.w).toBeCloseTo(1);
    expect(end.w).toBeCloseTo(start.w / 1.25);
    expect(end.h).toBeCloseTo(0.8);
  });
});

it("delays the default kinetic underline until the headline settles", () => {
  expect(kineticHeadline(0)).toEqual({ offset: 26, stroke: 0 });
  expect(kineticHeadline(0.13).stroke).toBe(0);
  expect(kineticHeadline(0.31).stroke).toBeCloseTo(0.5);
  expect(kineticHeadline(0.5)).toEqual({ offset: 0, stroke: 1 });
});

it("matches the speaker shade mask and honors disabled shading", () => {
  expect(speakerShade("none")).toBe("none");
  expect(speakerShade("bottom", 0)).toBe("none");
  expect(speakerShade("bottom")).toContain(`${163 / 255}) 76%`);
  expect(speakerShade("both")).toContain("55%");
});

it("centers the visible headline when italic letters overhang the advance", () => {
  const metrics = { width: 100, actualBoundingBoxLeft: 8, actualBoundingBoxRight: 102,
    actualBoundingBoxAscent: 22, actualBoundingBoxDescent: 8,
    fontBoundingBoxAscent: 30, fontBoundingBoxDescent: 10 } as TextMetrics;
  expect(headlineInkOffset(metrics)).toEqual({ x: 3, y: -3 });
});

it("reveals card labels at their spoken word boundaries", () => {
  const params = { nodes: ["Record", "Publish"], reveal_sec: [.25, 1.5] };
  for (const t of [0, .25, 1.49, 1.5, 2.99]) {
    const expected = [t >= .25, t >= 1.5];
    const steps = computeStepCardsState(t, 3, params);
    expect(steps.map(c => c.visible)).toEqual(expected);
    expect(steps[0].isLatest).toBe(t < 1.5);
    expect(computeComparisonState(t, 3, params).map(c => c.visible)).toEqual(expected);
  }
});
