import { describe, expect, it } from "vitest";
import catalog from "./edit-graphics/catalog.json";
import {
  graphicCompareState,
  graphicMagnifierLayout,
  graphicMagnifierState,
  graphicPanelState,
  graphicPathSteps,
  graphicStepState,
  graphicTreatment,
} from "./edit-composition";
import type { EditGraphicCue } from "./edit-document";

function cue(overrides: Partial<EditGraphicCue> = {}): EditGraphicCue {
  return {
    id: "gfx_0",
    spec_id: "gfx_two_state_compare",
    kind: "overlay",
    intent: "callout",
    t0: 1,
    t1: 5,
    box: { x: 0.06, y: 0.2, w: 0.88, h: 0.32 },
    slots: {
      title: "Before vs after",
      left_label: "Before",
      left_value: "guessing at clips",
      right_label: "After",
      right_value: "one clear hook",
    },
    reveals: [{ slot: "right_label", word_id: "w4", t: 2.5 }],
    motion: { in_ms: 200, out_ms: 180, settle_s: 1.2 },
    ...overrides,
  };
}

describe("slice 3 explanation primitives catalog", () => {
  const snapshot = catalog as unknown as {
    ids: string[];
    classes: {
      overlay: {
        count: number;
        ids: string[];
        specs: Record<
          string,
          {
            id: string;
            kind: string;
            durationSec: { minSec: number; maxSec: number };
            slots: Array<{ id: string }>;
            treatments?: Record<
              string,
              { emphasis: number; motion: { in: { durationMs: number } } }
            >;
          }
        >;
      };
      backdrop: { count: number };
    };
  };

  it("adds the three primitives with quiet and expressive treatments", () => {
    expect(snapshot.classes.overlay.count).toBe(15);
    expect(snapshot.classes.backdrop.count).toBe(6);
    for (const id of [
      "gfx_two_state_compare",
      "gfx_path_steps",
      "gfx_screen_magnifier",
    ]) {
      expect(snapshot.ids).toContain(id);
      const spec = snapshot.classes.overlay.specs[id];
      expect(spec.id).toBe(id);
      expect(spec.kind).toBe("overlay");
      expect(spec.durationSec.maxSec).toBeGreaterThan(spec.durationSec.minSec);
      expect(spec.slots.length).toBeGreaterThan(0);
      expect(spec.treatments?.quiet.motion.in.durationMs).toBeGreaterThan(0);
      expect(spec.treatments?.expressive.motion.in.durationMs).toBeGreaterThan(0);
      expect(spec.treatments!.quiet.emphasis).toBeLessThan(
        spec.treatments!.expressive.emphasis,
      );
    }
  });
});

describe("graphicTreatment", () => {
  it("reads cue, motion and variant treatment hints", () => {
    expect(graphicTreatment(cue())).toBe("expressive");
    expect(graphicTreatment(cue({ treatment: "quiet" }))).toBe("quiet");
    expect(
      graphicTreatment(cue({ motion: { in_ms: 200, treatment: "quiet" } })),
    ).toBe("quiet");
    expect(graphicTreatment(cue({ variant: "quiet" }))).toBe("quiet");
  });
});

describe("graphicCompareState", () => {
  it("reveals the right state at its word anchor and keeps the left readable", () => {
    const c = cue();
    const start = graphicCompareState(c, 1);
    expect(start.leftOpacity).toBe(0);
    expect(start.rightOpacity).toBe(0);

    const settledLeft = graphicCompareState(c, 1.4);
    expect(settledLeft.leftOpacity).toBeCloseTo(1, 3);
    expect(settledLeft.rightOpacity).toBe(0);

    const beforeAnchor = graphicCompareState(c, 2.4);
    expect(beforeAnchor.rightOpacity).toBe(0);

    const rightSettled = graphicCompareState(c, 2.9);
    expect(rightSettled.leftOpacity).toBeCloseTo(1, 3);
    expect(rightSettled.rightOpacity).toBeCloseTo(1, 3);
    expect(rightSettled.rightX).toBeCloseTo(0, 3);
    expect(rightSettled.dividerOpacity).toBeCloseTo(1, 3);
    expect(rightSettled.highlight).toBeGreaterThan(0.5);
  });

  it("uses smaller offsets and highlight in the quiet treatment", () => {
    const expressive = graphicCompareState(cue(), 1);
    const quiet = graphicCompareState(cue({ treatment: "quiet" }), 1);
    expect(Math.abs(quiet.leftX)).toBeLessThan(Math.abs(expressive.leftX));
    expect(Math.abs(quiet.rightX)).toBeLessThan(Math.abs(expressive.rightX));
    const expressiveSettled = graphicCompareState(cue(), 3);
    const quietSettled = graphicCompareState(cue({ treatment: "quiet" }), 3);
    expect(quietSettled.highlight).toBeLessThan(expressiveSettled.highlight);
  });
});

describe("graphicPathSteps", () => {
  const pathCue = cue({
    spec_id: "gfx_path_steps",
    slots: {
      title: "The path",
      item_1: "pick the moment",
      item_2: "cut the filler",
      item_3: "publish the clip",
    },
    reveals: [
      { slot: "item_1", word_id: "w1", t: 1.0 },
      { slot: "item_2", word_id: "w3", t: 2.0 },
      { slot: "item_3", word_id: "w5", t: 3.0 },
    ],
  });

  it("lists visible path steps in order", () => {
    const { title, steps } = graphicPathSteps(pathCue);
    expect(title).toBe("The path");
    expect(steps.map((step) => step.slot)).toEqual(["item_1", "item_2", "item_3"]);
    expect(steps[1].label).toBe("cut the filler");
  });

  it("reveals each step at its word anchor and keeps earlier steps visible", () => {
    expect(graphicStepState(pathCue, "item_1", 0.9).visible).toBe(false);
    expect(graphicStepState(pathCue, "item_1", 1.4).opacity).toBeCloseTo(1, 3);
    expect(graphicStepState(pathCue, "item_2", 1.9).visible).toBe(false);
    const settled = graphicStepState(pathCue, "item_2", 2.4);
    expect(settled.visible).toBe(true);
    expect(settled.opacity).toBeCloseTo(1, 3);
    expect(settled.x).toBeCloseTo(0, 3);
    expect(settled.y).toBeCloseTo(0, 3);
    expect(settled.complete).toBe(true);
    expect(graphicStepState(pathCue, "item_1", 2.4).opacity).toBeCloseTo(1, 3);
  });

  it("stays in place in the quiet treatment", () => {
    const ignored = graphicStepState({ ...pathCue, treatment: "quiet" }, "item_2", 1.95);
    expect(ignored.x).toBe(0);
    expect(ignored.y).toBeLessThanOrEqual(6);
    expect(ignored.scale).toBe(1);
  });
});

describe("graphicMagnifierLayout", () => {
  const magnifier = cue({
    spec_id: "gfx_screen_magnifier",
    slots: { label: "the publish button", detail: "stays visible in the corner" },
    box: { x: 0.3, y: 0.3, w: 0.56, h: 0.24 },
    control: { x: 0.36, y: 0.36, w: 0.3, h: 0.12 },
    region: { x: 0.3, y: 0.3, w: 0.4, h: 0.3 },
    asset: "/api/v1/edit/broll/ast_shot",
  });

  it("nudges the callout away from the demonstrated control", () => {
    const layout = graphicMagnifierLayout(magnifier);
    expect(layout.shifted).toBe(true);
    expect(layout.avoidsControl).toBe(true);
    expect(layout.asset).toBe("/api/v1/edit/broll/ast_shot");
    expect(layout.region).toEqual({ x: 0.3, y: 0.3, w: 0.4, h: 0.3 });
    const control = layout.control!;
    const overlapX = Math.max(
      0,
      Math.min(layout.box.x + layout.box.w, control.x + control.w) -
        Math.max(layout.box.x, control.x),
    );
    const overlapY = Math.max(
      0,
      Math.min(layout.box.y + layout.box.h, control.y + control.h) -
        Math.max(layout.box.y, control.y),
    );
    expect(overlapX * overlapY).toBe(0);
  });

  it("leaves a clear box untouched and reads nested magnifier fields", () => {
    const clear = graphicMagnifierLayout(
      cue({
        spec_id: "gfx_screen_magnifier",
        box: { x: 0.06, y: 0.1, w: 0.5, h: 0.24 },
        control: { x: 0.5, y: 0.6, w: 0.3, h: 0.15 },
        magnifier: {
          src: "/shot.png",
          region: { x: 0.2, y: 0.2, w: 0.5, h: 0.5 },
        },
      }),
    );
    expect(clear.shifted).toBe(false);
    expect(clear.avoidsControl).toBe(true);
    expect(clear.asset).toBe("/shot.png");
    expect(clear.region.w).toBe(0.5);
  });

  it("evaluates a quieter lens entrance for the quiet treatment", () => {
    const exp = graphicMagnifierState(magnifier, 1);
    const quiet = graphicMagnifierState({ ...magnifier, treatment: "quiet" }, 1);
    expect(exp.lensOpacity).toBe(0);
    expect(exp.lensScale).toBeCloseTo(1.12, 3);
    expect(quiet.lensScale).toBeCloseTo(1.02, 3);
    expect(graphicMagnifierState(magnifier, 1.4).lensScale).toBeCloseTo(1, 3);
  });
});

describe("treatment-aware panel state", () => {
  it("uses a smaller settle offset for quiet cues", () => {
    expect(graphicPanelState(cue({ treatment: "quiet" }), 1).y).toBeLessThan(
      graphicPanelState(cue(), 1).y,
    );
  });
});
