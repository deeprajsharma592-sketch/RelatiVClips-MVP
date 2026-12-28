import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Shot } from "./cut";

vi.mock("./cut", () => ({
  paint: vi.fn(),
}));

vi.mock("./stage", () => ({
  physical: [
    "rail",
    "city",
    "waterway",
    "mechanism",
    "network",
    "corridor",
    "assembly",
  ],
  stage: vi.fn(() => true),
}));

import { critique } from "./critic";
import { paint } from "./cut";
import { stage } from "./stage";

const WIDTH = 216;
const SAMPLE_HEIGHT = 260;

function makePattern(low: number, high: number) {
  const data = new Uint8ClampedArray(WIDTH * SAMPLE_HEIGHT * 4);
  for (let i = 0; i < data.length; i += 4) {
    const value = (i / 4) % 2 === 0 ? low : high;
    data[i] = value;
    data[i + 1] = value;
    data[i + 2] = value;
    data[i + 3] = 255;
  }
  return data;
}

function makeShot(overrides: Partial<Shot> = {}): Shot {
  return {
    start: 0,
    end: 2,
    zoom: 1,
    muted: false,
    title: "Clear scene",
    effect: "rail",
    camera: "wide",
    ...overrides,
  };
}

function installCanvasDocument(opts?: { nullContext?: boolean }) {
  const buffers = new WeakMap<object, Uint8ClampedArray>();
  const clearRect = vi.fn();

  const createElement = vi.fn(() => {
    const element = {
      width: 0,
      height: 0,
      getContext: vi.fn(() =>
        opts?.nullContext
          ? null
          : {
              clearRect,
              getImageData: vi.fn(() => ({
                data: buffers.get(element) ?? makePattern(40, 200),
              })),
            },
      ),
    };
    return element;
  });

  vi.stubGlobal("document", { createElement });
  return {
    setBuffer(canvas: unknown, data: Uint8ClampedArray) {
      buffers.set(canvas as object, data);
    },
    clearRect,
  };
}

describe("critique", () => {
  beforeEach(() => {
    vi.mocked(paint).mockReset();
    vi.mocked(stage).mockReset().mockReturnValue(true);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("handles empty shots cleanly without requiring DOM access", async () => {
    const controller = new AbortController();
    const res = await critique([], controller.signal);
    expect(res).toEqual({
      shots: [],
      summary: "0 shots reviewed · 0 in Three.js · 0 camera changes",
      issues: [],
    });
  });

  it("handles missing document or null 2D context without throwing", async () => {
    const shots = [
      makeShot({ start: 0, end: 1, title: "One two three four five" }),
      makeShot({ start: 1, end: 1.1, title: "" }),
    ];

    const noDoc = await critique(shots, new AbortController().signal);
    expect(noDoc.shots).toEqual(shots);
    expect(noDoc.summary).toBe("2 shots reviewed · 0 in Three.js · 0 camera changes");
    expect(noDoc.issues).toEqual([
      "Canvas unavailable. Skipped frame inspection.",
      "0.0s · Caption may be too fast.",
    ]);

    installCanvasDocument({ nullContext: true });
    const nullCtx = await critique(shots, new AbortController().signal);
    expect(nullCtx.shots).toEqual(shots);
    expect(nullCtx.issues).toEqual([
      "Canvas unavailable. Skipped frame inspection.",
      "0.0s · Caption may be too fast.",
    ]);
  });

  it("handles single-shot input cleanly with no false similarity warning", async () => {
    const env = installCanvasDocument();
    vi.mocked(paint).mockImplementation((canvas) => {
      env.setBuffer(canvas, makePattern(40, 200));
    });

    const shot = makeShot({ start: 0, end: 2, camera: "orbit" });
    const res = await critique([shot], new AbortController().signal);

    expect(res.shots).toEqual([shot]);
    expect(res.summary).toBe("1 shots reviewed · 1 in Three.js · 0 camera changes");
    expect(res.issues).toEqual([]);
  });

  it("picks the candidate camera that maximizes visual difference when consecutive shots look similar", async () => {
    const env = installCanvasDocument();
    const baseA = makePattern(40, 200);
    const baseB = makePattern(44, 204); // diff = 4 (< 10)
    const camOrbit = makePattern(80, 210); // diff vs baseA = 25
    const camMacro = makePattern(180, 30); // diff vs baseA = 155 (best!)
    const camPush = makePattern(55, 205); // diff vs baseA = 10

    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      if (shot.start === 0) {
        env.setBuffer(canvas, baseA);
        return;
      }
      if (shot.camera === "orbit") env.setBuffer(canvas, camOrbit);
      else if (shot.camera === "macro") env.setBuffer(canvas, camMacro);
      else if (shot.camera === "push") env.setBuffer(canvas, camPush);
      else env.setBuffer(canvas, baseB);
    });

    const s1 = makeShot({ start: 0, end: 2, camera: "wide" });
    const s2 = makeShot({ start: 2, end: 4, camera: "wide" });
    const res = await critique([s1, s2], new AbortController().signal);

    expect(res.shots[1].camera).toBe("macro");
    expect(res.summary).toBe("2 shots reviewed · 2 in Three.js · 1 camera changes");
    expect(res.issues).toEqual([]);
    expect(vi.mocked(stage)).toHaveBeenLastCalledWith(
      expect.anything(),
      expect.objectContaining({ start: 2, camera: "macro" }),
      0.5,
    );
  });

  it("avoids previousShot.camera when another candidate sufficiently differentiates the shot", async () => {
    const env = installCanvasDocument();
    const prevFrame = makePattern(40, 200);
    const similarFrame = makePattern(42, 202); // diff = 2 (< 10)
    const orbitFrame = makePattern(90, 220); // diff = 35 (> 2 + 3)
    const macroFrame = makePattern(210, 20); // diff = 175 (larger, but matches s1.camera)
    const pushFrame = makePattern(43, 203); // diff = 1 (not > 2 + 3)

    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      if (shot.start === 0) {
        env.setBuffer(canvas, prevFrame);
        return;
      }
      if (shot.camera === "orbit") env.setBuffer(canvas, orbitFrame);
      else if (shot.camera === "macro") env.setBuffer(canvas, macroFrame);
      else if (shot.camera === "push") env.setBuffer(canvas, pushFrame);
      else env.setBuffer(canvas, similarFrame);
    });

    const s1 = makeShot({ start: 0, end: 2, camera: "macro" });
    const s2 = makeShot({ start: 2, end: 4, camera: "wide" });
    const res = await critique([s1, s2], new AbortController().signal);

    expect(res.shots[1].camera).toBe("orbit");
    expect(res.summary).toBe("2 shots reviewed · 2 in Three.js · 1 camera changes");
  });

  it("falls back to previousShot.camera only when no other candidate improves difference enough", async () => {
    const env = installCanvasDocument();
    const prevFrame = makePattern(40, 200);
    const similarFrame = makePattern(42, 202); // diff = 2
    const macroFrame = makePattern(200, 40); // diff = 160

    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      if (shot.start === 0) {
        env.setBuffer(canvas, prevFrame);
        return;
      }
      if (shot.camera === "macro") env.setBuffer(canvas, macroFrame);
      else env.setBuffer(canvas, similarFrame);
    });

    const s1 = makeShot({ start: 0, end: 2, camera: "macro" });
    const s2 = makeShot({ start: 2, end: 4, camera: "wide" });
    const res = await critique([s1, s2], new AbortController().signal);

    expect(res.shots[1].camera).toBe("macro");
    expect(res.summary).toBe("2 shots reviewed · 2 in Three.js · 1 camera changes");
  });

  it("reports WebGL fallback warning when stage() returns false", async () => {
    const env = installCanvasDocument();
    vi.mocked(stage).mockReturnValue(false);
    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      env.setBuffer(
        canvas,
        shot.start === 0 ? makePattern(40, 200) : makePattern(200, 40),
      );
    });

    const shots = [
      makeShot({ start: 0, end: 2, effect: "rail" }),
      makeShot({ start: 2, end: 4, effect: "city" }),
      makeShot({ start: 4, end: 6, effect: "editorial", camera: undefined }),
    ];
    const res = await critique(shots, new AbortController().signal);

    expect(res.summary).toBe("3 shots reviewed · 0 in Three.js · 0 camera changes");
    expect(res.issues[0]).toBe(
      "WebGL unavailable for 2 shots. Using 2D illustrations.",
    );
  });

  it("detects dark/low-visibility frames, repeated framing, long static holds, and fast captions without flagging empty titles", async () => {
    const env = installCanvasDocument();
    const dark = makePattern(4, 10); // brightness 7 < 16, contrast 3 < 7
    const visibleA = makePattern(40, 200);
    const visibleB = makePattern(200, 40);

    const shots = [
      makeShot({ start: 0, end: 2, effect: "editorial", title: "" }),
      makeShot({
        start: 2,
        end: 7,
        effect: "editorial",
        title: "   ", // whitespace-only should NOT count as 1 word
      }),
      makeShot({
        start: 7,
        end: 7.15,
        effect: "editorial",
        title: "", // empty title on short 0.15s shot must NOT trigger fast caption
      }),
      makeShot({
        start: 8,
        end: 9,
        effect: "editorial",
        title: "  One   two   three  ", // 3 words <= 4.8 despite surrounding/extra spaces
      }),
      makeShot({
        start: 9,
        end: 10,
        effect: "editorial",
        title: "Too many words packed inside one single short second",
      }),
    ];

    const lowContrast = makePattern(120, 124); // brightness 122 >= 16, contrast 2 < 7
    vi.mocked(paint).mockImplementation((canvas, _source, shot, time) => {
      if (shot.start === 0) {
        env.setBuffer(canvas, dark);
      } else if (shot.start === 2) {
        // Long hold (> 4s) with identical frames at 0.12 and 0.65
        expect(time).toBeGreaterThanOrEqual(2);
        env.setBuffer(canvas, visibleA);
      } else if (shot.start === 7) {
        // Non-physical shot similar to previous (diff < 8)
        env.setBuffer(canvas, visibleA);
      } else if (shot.start === 8) {
        env.setBuffer(canvas, lowContrast);
      } else {
        env.setBuffer(canvas, visibleB);
      }
    });

    const res = await critique(shots, new AbortController().signal);

    expect(res.issues).toEqual([
      "0.0s · Check subject visibility.",
      "2.0s · Very little motion during a long hold.",
      "7.0s · Framing resembles the previous shot.",
      "8.0s · Check subject visibility.",
      "9.0s · Caption may be too fast.",
    ]);
  });

  it("does not try alternate cameras when consecutive shots already differ enough", async () => {
    const env = installCanvasDocument();
    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      env.setBuffer(
        canvas,
        shot.start === 0 ? makePattern(40, 200) : makePattern(200, 40),
      );
    });

    const shots = [
      makeShot({ start: 0, end: 2, camera: "wide" }),
      makeShot({ start: 2, end: 4, camera: "wide" }),
    ];
    const res = await critique(shots, new AbortController().signal);

    expect(res.shots[1].camera).toBe("wide");
    expect(res.summary).toBe("2 shots reviewed · 2 in Three.js · 0 camera changes");
    expect(vi.mocked(paint)).toHaveBeenCalledTimes(2);
  });

  it("re-samples opening frame of revised shot for long static hold detection", async () => {
    const env = installCanvasDocument();
    const prevFrame = makePattern(40, 200);
    const flatSimilar = makePattern(42, 202);
    const orbitStart = makePattern(210, 30);
    const orbitEnd = makePattern(212, 32); // diff vs orbitStart = 2 (< 7 static hold!)

    vi.mocked(paint).mockImplementation((canvas, _source, shot, time) => {
      if (shot.start === 0) {
        env.setBuffer(canvas, prevFrame);
        return;
      }
      if (shot.camera === "orbit") {
        const progress =
          ((time ?? shot.start) - shot.start) / (shot.end - shot.start);
        env.setBuffer(canvas, progress < 0.3 ? orbitStart : orbitEnd);
        return;
      }
      env.setBuffer(canvas, flatSimilar);
    });

    const shots = [
      makeShot({ start: 0, end: 2, camera: "wide" }),
      makeShot({ start: 2, end: 7, camera: "wide" }),
    ];
    const res = await critique(shots, new AbortController().signal);

    expect(res.shots[1].camera).toBe("orbit");
    expect(res.issues).toEqual([
      "2.0s · Very little motion during a long hold.",
    ]);
  });

  it("respects AbortSignal before, during, and after yielding", async () => {
    const preAborted = new AbortController();
    preAborted.abort(new Error("cancelled early"));
    await expect(critique([], preAborted.signal)).rejects.toThrow(
      "cancelled early",
    );

    const env = installCanvasDocument();
    vi.mocked(paint).mockImplementation((canvas) => {
      env.setBuffer(canvas, makePattern(40, 200));
    });
    const yieldController = new AbortController();
    const pending = critique([makeShot()], yieldController.signal);
    yieldController.abort(new Error("aborted during yield"));
    await expect(pending).rejects.toThrow("aborted during yield");

    vi.mocked(paint).mockClear();
    const midController = new AbortController();
    vi.mocked(paint).mockImplementation((canvas, _source, shot) => {
      env.setBuffer(canvas, makePattern(40, 200));
      if (shot.start === 2) {
        midController.abort(new Error("aborted mid-run"));
      }
    });

    const shots = [
      makeShot({ start: 0, end: 2 }),
      makeShot({ start: 2, end: 4 }),
      makeShot({ start: 4, end: 6 }),
    ];
    await expect(critique(shots, midController.signal)).rejects.toThrow(
      "aborted mid-run",
    );
    expect(vi.mocked(paint)).toHaveBeenCalledTimes(2);
  });
});
