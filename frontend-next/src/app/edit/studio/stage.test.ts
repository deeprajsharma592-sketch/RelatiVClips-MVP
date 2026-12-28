import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Shot } from "./cut";
import type { DirectedBeat, Direction } from "./direction";
import type { Effect } from "./motion";

const { drawThree, disposeThree } = vi.hoisted(() => ({
  drawThree: vi.fn(() => true),
  disposeThree: vi.fn(),
}));

vi.mock("./three-scenes", () => ({
  drawThree,
  disposeThree,
}));

const ctx = {
  canvas: { width: 1080, height: 1920 },
} as unknown as CanvasRenderingContext2D;

function shot(overrides: Partial<Shot> = {}): Shot {
  return {
    start: 0,
    end: 2,
    zoom: 1,
    muted: false,
    title: "Shot title",
    effect: "rail",
    ...overrides,
  };
}

function makePlan(beats: DirectedBeat[]): Direction {
  return {
    script: beats.map((b) => b.text.trim()).join(" "),
    story: "A short explainer.",
    look: "Warm steel and sky.",
    beats,
    reviewCount: 0,
  };
}

function assertContiguous(shots: Shot[], duration: number) {
  expect(shots.length).toBeGreaterThan(0);
  expect(shots[0]?.start).toBe(0);
  for (let i = 0; i < shots.length; i++) {
    const current = shots[i];
    expect(current.end - current.start).toBeGreaterThanOrEqual(0.105);
    expect(current.start).toBeGreaterThanOrEqual(0);
    expect(current.end).toBeLessThanOrEqual(duration);
    if (i > 0) {
      expect(current.start).toBe(shots[i - 1].end);
    }
  }
  expect(shots.at(-1)?.end).toBe(duration);
}

beforeEach(() => {
  vi.clearAllMocks();
  drawThree.mockReturnValue(true);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("stage / loadStage / closeStage", () => {
  it("returns false and avoids renderer calls before loadStage(), then renders and disposes after loadStage()", async () => {
    vi.resetModules();
    const fresh = await import("./stage");

    expect(
      fresh.stage(ctx, shot({ effect: "rail", camera: "orbit" }), 0.5),
    ).toBe(false);
    expect(drawThree).not.toHaveBeenCalled();

    fresh.closeStage();
    expect(disposeThree).not.toHaveBeenCalled();

    await fresh.loadStage();
    await fresh.loadStage();

    expect(
      fresh.stage(ctx, shot({ effect: "rail", camera: "orbit" }), 0.4),
    ).toBe(true);
    expect(drawThree).toHaveBeenCalledWith(ctx, "rail", 0.4, "orbit");

    fresh.closeStage();
    expect(disposeThree).toHaveBeenCalledTimes(1);
  });

  it("renders all physical scenes with explicit cameras and defaults omitted camera to 'push'", async () => {
    const { loadStage, physical, stage } = await import("./stage");
    await loadStage();

    expect(stage(ctx, shot({ effect: "city", camera: "wide" }), 0.25)).toBe(
      true,
    );
    expect(drawThree).toHaveBeenLastCalledWith(ctx, "city", 0.25, "wide");

    for (const effect of physical) {
      drawThree.mockClear();
      expect(
        stage(ctx, shot({ effect: effect as Effect, camera: undefined }), 0.7),
      ).toBe(true);
      expect(drawThree).toHaveBeenCalledTimes(1);
      expect(drawThree).toHaveBeenCalledWith(ctx, effect, 0.7, "push");
    }
  });

  it("returns false when drawThree fails or when effect is non-physical or omitted", async () => {
    const { loadStage, stage } = await import("./stage");
    await loadStage();

    const nonPhysical: Array<Effect | undefined> = [
      undefined,
      "none",
      "push",
      "kinetic",
      "focus",
      "cinematic",
      "editorial",
      "atlas",
      "lens",
      "regional",
      "spotlight",
    ];
    for (const effect of nonPhysical) {
      expect(stage(ctx, shot({ effect, camera: "orbit" }), 0.5)).toBe(false);
    }
    expect(drawThree).not.toHaveBeenCalled();

    drawThree.mockReturnValue(false);
    expect(stage(ctx, shot({ effect: "rail", camera: "push" }), 0.5)).toBe(
      false,
    );
    expect(drawThree).toHaveBeenCalledTimes(1);
  });
});

describe("editNarration", () => {
  it("aligns beats exactly when valid word start times are provided", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "Before dawn breaks,",
        kind: "city",
        camera: "wide",
        reason: "Establish the skyline.",
      },
      {
        text: "trains cross the steel bridge.",
        kind: "rail",
        camera: "track",
        reason: "Follow the locomotive.",
      },
    ]);

    const result = editNarration(
      plan,
      5.2,
      [0, 0.4, 0.9, 1.8, 2.3, 2.9, 3.4, 4.1],
    );
    expect(result.aligned).toBe(true);
    expect(result.shots).toEqual([
      {
        start: 0,
        end: 1.8,
        zoom: 1,
        muted: false,
        title: "Before dawn breaks,",
        effect: "city",
        camera: "wide",
        reason: "Establish the skyline.",
        beat: 0,
      },
      {
        start: 1.8,
        end: 5.2,
        zoom: 1,
        muted: false,
        title: "trains cross the steel bridge.",
        effect: "rail",
        camera: "track",
        reason: "Follow the locomotive.",
        beat: 1,
      },
    ]);
    assertContiguous(result.shots, 5.2);
  });

  it("uses weighted fallback with aligned: false for empty or mismatched starts", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "Cargo moves.",
        kind: "waterway",
        camera: "wide",
        reason: "Show the port.",
      },
      {
        text: "Freighters keep global trade flowing steadily.",
        kind: "corridor",
        camera: "orbit",
        reason: "Show density.",
      },
    ]);

    for (const badStarts of [
      [],
      [0, 1],
      [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
      [0, 1.5, 1.2, 2.0, 2.5, 3.0, 3.5, 4.0],
      [0, 0.5, NaN, 1.5, 2.0, 2.5, 3.0, 3.5],
      [-0.1, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
      [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 6.2],
    ]) {
      const result = editNarration(plan, 6, badStarts);
      expect(result.aligned).toBe(false);
      expect(result.shots).toHaveLength(2);
      assertContiguous(result.shots, 6);
    }
  });

  it("splits beats longer than 6 words into balanced chunks of at most 6 words", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "One two three four five six seven eight nine",
        kind: "network",
        camera: "push",
        reason: "Branching routes.",
      },
      {
        text: "Ten eleven.",
        kind: "city",
        camera: "wide",
        reason: "Return wide.",
      },
    ]);

    const starts = [0, 0.4, 0.8, 1.2, 1.6, 2.0, 2.4, 2.8, 3.2, 3.8, 4.3];
    const result = editNarration(plan, 5.0, starts);

    expect(result.aligned).toBe(true);
    expect(result.shots.map((s) => s.title)).toEqual([
      "One two three four",
      "five six seven eight nine",
      "Ten eleven.",
    ]);
    expect(result.shots.map((s) => s.beat)).toEqual([0, 0, 1]);
    expect(result.shots[0].end).toBe(1.6);
    expect(result.shots[1].end).toBe(3.8);
    expect(result.shots[2].end).toBe(5.0);
    assertContiguous(result.shots, 5.0);
  });

  it("alternates camera moves on consecutive identical beat kind and camera", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "First beat.",
        kind: "mechanism",
        camera: "push",
        reason: "Step 1",
      },
      {
        text: "Second beat.",
        kind: "mechanism",
        camera: "push",
        reason: "Step 2",
      },
      {
        text: "Third beat.",
        kind: "mechanism",
        camera: "push",
        reason: "Step 3",
      },
      {
        text: "Fourth beat.",
        kind: "mechanism",
        camera: "macro",
        reason: "Step 4",
      },
      {
        text: "Fifth beat.",
        kind: "mechanism",
        camera: "macro",
        reason: "Step 5",
      },
    ]);

    const result = editNarration(plan, 10, []);
    expect(result.shots.map((s) => s.camera)).toEqual([
      "push",
      "macro",
      "push",
      "macro",
      "wide",
    ]);
    assertContiguous(result.shots, 10);
  });

  it("falls back to unaligned when an aligned interval is shorter than 0.105s, including tight penultimate boundaries", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "One two three",
        kind: "rail",
        camera: "wide",
        reason: "Opening.",
      },
      {
        text: "four five.",
        kind: "city",
        camera: "orbit",
        reason: "Closing.",
      },
    ]);

    // Penultimate chunk leaves duration - starts[3] = 0.05 < 0.105 for the final shot.
    const tightEnd = editNarration(plan, 4.0, [0, 1.0, 2.0, 3.95, 3.98]);
    expect(tightEnd.aligned).toBe(false);
    expect(tightEnd.shots).toHaveLength(2);
    assertContiguous(tightEnd.shots, 4.0);

    // Floating-point boundary: 1.0 - 0.895 === 0.10499999999999998 < 0.105 triggers fallback.
    const fpTightEnd = editNarration(plan, 1.0, [0, 0.25, 0.5, 0.895, 0.95]);
    expect(fpTightEnd.aligned).toBe(false);
    assertContiguous(fpTightEnd.shots, 1.0);

    // Tight opening beat (< 0.105s) also falls back cleanly.
    const tightStart = editNarration(plan, 4.0, [0, 0.04, 0.07, 0.09, 2.0]);
    expect(tightStart.aligned).toBe(false);
    assertContiguous(tightStart.shots, 4.0);
  });

  it("handles trailing word starts slightly >= duration by 1e-4 cleanly", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "One two",
        kind: "rail",
        camera: "push",
        reason: "Beat 1",
      },
      {
        text: "three four.",
        kind: "city",
        camera: "wide",
        reason: "Beat 2",
      },
    ]);

    // Trailing non-boundary word rounded 1e-4 past duration preserves alignment and stays within [0, duration].
    const trailingJitter = editNarration(plan, 4.0, [0, 0.8, 2.0, 4.0001]);
    expect(trailingJitter.aligned).toBe(true);
    expect(trailingJitter.shots[0]).toMatchObject({ start: 0, end: 2.0 });
    expect(trailingJitter.shots[1]).toMatchObject({ start: 2.0, end: 4.0 });
    assertContiguous(trailingJitter.shots, 4.0);

    // Exact equality on trailing word also stays aligned.
    const exactEnd = editNarration(plan, 4.0, [0, 0.8, 2.0, 4.0]);
    expect(exactEnd.aligned).toBe(true);
    assertContiguous(exactEnd.shots, 4.0);

    // Cut-boundary word 1e-4 past duration clamps to duration, making final shot < 0.105 and falling back.
    const boundaryJitter = editNarration(plan, 4.0, [0, 0.8, 4.0001, 4.0001]);
    expect(boundaryJitter.aligned).toBe(false);
    assertContiguous(boundaryJitter.shots, 4.0);
  });

  it("throws helpful errors on invalid durations or unachievably short multi-chunk narrations", async () => {
    const { editNarration } = await import("./stage");
    const plan = makePlan([
      {
        text: "First beat.",
        kind: "rail",
        camera: "push",
        reason: "A",
      },
      {
        text: "Second beat.",
        kind: "city",
        camera: "wide",
        reason: "B",
      },
    ]);

    for (const invalid of [0, -2, NaN, Infinity, -Infinity, 300.01, 0.29]) {
      expect(() => editNarration(plan, invalid, [])).toThrow(
        /under five minutes|enough time/i,
      );
    }

    // Empty beats with <= 0 duration still hits duration bound error.
    expect(() => editNarration(makePlan([]), 0, [])).toThrow(
      /under five minutes/i,
    );

    // Valid upper boundary (300s) and lower boundary (0.30s for 2 beats) succeed.
    expect(editNarration(plan, 300, []).shots.at(-1)?.end).toBe(300);
    expect(editNarration(plan, 0.3, []).shots.at(-1)?.end).toBe(0.3);

    // Single beat split into 3 chunks (14 words) at 0.2s passes duration >= 0.15 but cannot fit >= 0.105s chunks.
    const densePlan = makePlan([
      {
        text: "one two three four five six seven eight nine ten eleven twelve thirteen fourteen",
        kind: "network",
        camera: "push",
        reason: "Dense",
      },
    ]);
    expect(() => editNarration(densePlan, 0.2, [])).toThrow(/too short/i);
  });
});

it("keeps long generated captions editable without losing words", async () => {
  const { editNarration } = await import("./stage");
  const text = Array(6).fill("internationalization").join(" ");
  const plan = makePlan([
    { text, kind: "rail", camera: "track", reason: "Movement" },
  ]);
  const { shots } = editNarration(plan, 6, [0, 1, 2, 3, 4, 5]);
  expect(shots.every((s) => s.title.length <= 80)).toBe(true);
  expect(shots.map((s) => s.title).join(" ")).toBe(text);
  assertContiguous(shots, 6);
});
