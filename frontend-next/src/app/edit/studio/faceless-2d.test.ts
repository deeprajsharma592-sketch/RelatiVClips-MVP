import { describe, expect, it, vi } from "vitest";
import {
  drawPure2DFallbackArt,
  findTimingAtTime,
  loadStoryboardImages,
  paintFaceless2D,
} from "./faceless-2d";
import {
  buildFallbackStoryPlan,
  compileStoryboardTimings,
  type FacelessShotTiming,
  type FacelessStyle,
} from "./faceless-story";

function createSpyContext() {
  const calls: Array<{ name: string; args: unknown[] }> = [];
  const textCalls: Array<{
    text: string;
    x: number;
    y: number;
    maxWidth?: number;
    fillStyle: string;
  }> = [];
  const pathOps: Array<{ op: "moveTo" | "lineTo"; x: number; y: number }> = [];
  const drawImageCalls: Array<{ dx: number; dy: number; dw: number; dh: number }> = [];
  const gradient = { addColorStop: vi.fn() };
  let fillStyle: unknown = "#000000";
  let strokeStyle: unknown = "#000000";

  const ctx = {
    get fillStyle() {
      return fillStyle;
    },
    set fillStyle(val: unknown) {
      fillStyle = val;
    },
    get strokeStyle() {
      return strokeStyle;
    },
    set strokeStyle(val: unknown) {
      strokeStyle = val;
    },
    lineWidth: 1,
    lineJoin: "miter",
    font: "12px sans-serif",
    textAlign: "left",
    textBaseline: "alphabetic",
    globalAlpha: 1,
    save: vi.fn(() => calls.push({ name: "save", args: [] })),
    restore: vi.fn(() => calls.push({ name: "restore", args: [] })),
    translate: vi.fn(),
    rotate: vi.fn(),
    beginPath: vi.fn(),
    closePath: vi.fn(),
    moveTo: vi.fn((x: number, y: number) => pathOps.push({ op: "moveTo", x, y })),
    lineTo: vi.fn((x: number, y: number) => pathOps.push({ op: "lineTo", x, y })),
    quadraticCurveTo: vi.fn(),
    arc: vi.fn(),
    clip: vi.fn(),
    fill: vi.fn(),
    stroke: vi.fn(),
    fillRect: vi.fn((...args: unknown[]) => calls.push({ name: "fillRect", args })),
    strokeRect: vi.fn(),
    createLinearGradient: vi.fn(() => gradient),
    createRadialGradient: vi.fn(() => gradient),
    measureText: vi.fn((s: string) => ({ width: Math.max(8, s.length * 14) })),
    fillText: vi.fn((text: string, x: number, y: number, maxWidth?: number) => {
      textCalls.push({ text, x, y, maxWidth, fillStyle: String(fillStyle) });
    }),
    strokeText: vi.fn(),
    drawImage: vi.fn((_img: unknown, dx: number, dy: number, dw: number, dh: number) => {
      drawImageCalls.push({ dx, dy, dw, dh });
    }),
  };

  return {
    ctx: ctx as unknown as CanvasRenderingContext2D,
    calls,
    textCalls,
    pathOps,
    drawImageCalls,
  };
}

describe("faceless-2d pure canvas renderer", () => {
  it.each<FacelessStyle>([
    "noir_thriller",
    "cutaway_explainer",
    "editorial_collage",
  ])("renders fallback pure-2D art for %s without images or WebGL", (style) => {
    const plan = buildFallbackStoryPlan({
      topic: "locked locker at midnight",
      style,
      endingType: style === "noir_thriller" ? "cliffhanger_ab" : "standalone_twist",
    });
    const timings = compileStoryboardTimings(plan, 24);
    const spy = createSpyContext();

    expect(() =>
      drawPure2DFallbackArt(spy.ctx, 1080, 1920, plan, timings[0], 0.35),
    ).not.toThrow();

    expect(() =>
      paintFaceless2D(spy.ctx, {
        width: 1080,
        height: 1920,
        plan,
        timing: timings[0],
        time: 0.4,
        image: null,
      }),
    ).not.toThrow();

    expect(spy.calls.some((c) => c.name === "fillRect")).toBe(true);
    expect(spy.drawImageCalls).toHaveLength(0);
    expect(spy.textCalls.length).toBeGreaterThan(0);
  });

  it("applies distinct crop/scale for wide vs punch_in beats sharing the same keyframe", () => {
    const plan = buildFallbackStoryPlan({
      topic: "subterranean vault door",
      style: "noir_thriller",
    });
    const timings = compileStoryboardTimings(plan, 24);
    const wide = timings[0];
    const punch = timings[1];
    expect(wide.frameId).toBe(punch.frameId);

    const mockImage = {
      complete: true,
      naturalWidth: 1080,
      naturalHeight: 1920,
      width: 1080,
      height: 1920,
    } as unknown as HTMLImageElement;

    const wideSpy = createSpyContext();
    paintFaceless2D(wideSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: wide,
      time: wide.start + 0.1,
      image: mockImage,
    });

    const punchSpy = createSpyContext();
    paintFaceless2D(punchSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: punch,
      time: punch.start + 0.1,
      image: mockImage,
    });

    expect(wideSpy.drawImageCalls).toHaveLength(1);
    expect(punchSpy.drawImageCalls).toHaveLength(1);
    expect(punchSpy.drawImageCalls[0].dw).toBeGreaterThan(wideSpy.drawImageCalls[0].dw);
  });

  it("renders stamp, stat, pointer, and quote overlays cleanly", () => {
    const plan = buildFallbackStoryPlan({
      topic: "how battery vents fail",
      style: "cutaway_explainer",
    });
    const baseTiming: FacelessShotTiming = {
      beatId: "b1",
      frameId: "k1",
      start: 0,
      end: 4,
      text: "Pressure climbs behind seal",
      camera: "push_in",
      isPunchIn: false,
      focus: "center",
      crop: { x: 0.5, y: 0.46, scale: 1.04 },
      words: [
        { text: "Pressure", start: 0, end: 1 },
        { text: "climbs", start: 1, end: 2 },
        { text: "behind", start: 2, end: 3 },
        { text: "seal", start: 3, end: 4 },
      ],
    };

    const stampSpy = createSpyContext();
    paintFaceless2D(stampSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: {
        ...baseTiming,
        overlay: { kind: "stamp", label: "02:14 AM · FILE 01" },
      },
      time: 1.2,
    });
    expect(stampSpy.textCalls.some((t) => t.text.includes("02:14 AM"))).toBe(true);

    const statSpy = createSpyContext();
    paintFaceless2D(statSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: {
        ...baseTiming,
        overlay: { kind: "stat", label: "90%", detail: "pressure drop" },
      },
      time: 1.2,
    });
    expect(statSpy.textCalls.some((t) => t.text === "90%")).toBe(true);
    expect(statSpy.textCalls.some((t) => t.text === "PRESSURE DROP")).toBe(true);

    const pointerSpy = createSpyContext();
    paintFaceless2D(pointerSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: {
        ...baseTiming,
        overlay: {
          kind: "pointer",
          label: "WEAK SEAM",
          detail: "Splits at 180 psi",
          targetX: 0.42,
          targetY: 0.45,
        },
      },
      time: 1.2,
    });
    expect(pointerSpy.textCalls.some((t) => t.text === "WEAK SEAM")).toBe(true);
    expect(pointerSpy.textCalls.some((t) => t.text === "Splits at 180 psi")).toBe(true);

    const quoteSpy = createSpyContext();
    paintFaceless2D(quoteSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: {
        ...baseTiming,
        overlay: { kind: "quote", label: "Margin keeps the doors open." },
      },
      time: 1.2,
    });
    expect(quoteSpy.textCalls.some((t) => t.text.includes("Margin"))).toBe(true);
  });

  it("reveals the A vs B cliffhanger choiceCard only during the final ~45% of the final beat", () => {
    const plan = buildFallbackStoryPlan({
      topic: "wrong suitcase at Belt 4",
      style: "noir_thriller",
      endingType: "cliffhanger_ab",
    });
    const timings = compileStoryboardTimings(plan, 20);
    const finalBeat = timings[timings.length - 1];
    expect(finalBeat.choiceCard).toBeDefined();

    const earlySpy = createSpyContext();
    paintFaceless2D(earlySpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: finalBeat,
      time: finalBeat.start + (finalBeat.end - finalBeat.start) * 0.25,
    });
    expect(earlySpy.textCalls.some((t) => t.text === "A")).toBe(false);
    expect(earlySpy.textCalls.some((t) => t.text === "B")).toBe(false);

    const lateSpy = createSpyContext();
    paintFaceless2D(lateSpy.ctx, {
      width: 1080,
      height: 1920,
      plan,
      timing: finalBeat,
      time: finalBeat.start + (finalBeat.end - finalBeat.start) * 0.82,
    });
    expect(lateSpy.textCalls.some((t) => t.text === "A")).toBe(true);
    expect(lateSpy.textCalls.some((t) => t.text === "B")).toBe(true);
    expect(
      lateSpy.textCalls.some((t) => t.text.includes("COMMENT A OR B")),
    ).toBe(true);
  });

  it("highlights the currently spoken word based on caption timing", () => {
    const plan = buildFallbackStoryPlan({
      topic: "hidden subway switch",
      style: "noir_thriller",
    });
    const timing: FacelessShotTiming = {
      beatId: "b1",
      frameId: "k1",
      start: 0,
      end: 4,
      text: "Check the red latch",
      camera: "push_in",
      isPunchIn: false,
      focus: "center",
      crop: { x: 0.5, y: 0.46, scale: 1.04 },
      words: [
        { text: "Check", start: 0, end: 1 },
        { text: "the", start: 1, end: 2 },
        { text: "red", start: 2, end: 3 },
        { text: "latch", start: 3, end: 4 },
      ],
    };

    const t0Spy = createSpyContext();
    paintFaceless2D(t0Spy.ctx, { width: 1080, height: 1920, plan, timing, time: 0.25 });
    const t2Spy = createSpyContext();
    paintFaceless2D(t2Spy.ctx, { width: 1080, height: 1920, plan, timing, time: 2.25 });

    // Active word is rendered in dark ink (#141519) on the highlight pill; inactive words are #FFFFFF
    expect(t0Spy.textCalls.find((t) => t.text === "CHECK")?.fillStyle).toBe("#141519");
    expect(t0Spy.textCalls.find((t) => t.text === "RED")?.fillStyle).toBe("#FFFFFF");

    expect(t2Spy.textCalls.find((t) => t.text === "CHECK")?.fillStyle).toBe("#FFFFFF");
    expect(t2Spy.textCalls.find((t) => t.text === "RED")?.fillStyle).toBe("#141519");
  });

  it("safely rejects non-data or SVG URLs in loadStoryboardImages and finds active timing", async () => {
    const map = await loadStoryboardImages({
      bad1: "javascript:alert(1)",
      bad2: "https://example.com/image.png",
      bad3: "data:image/svg+xml;base64,PHN2Zz4=",
    });
    expect(map.size).toBe(0);

    const plan = buildFallbackStoryPlan({ topic: "test timing" });
    const timings = compileStoryboardTimings(plan, 12);
    expect(findTimingAtTime(timings, 0)?.beatId).toBe(timings[0].beatId);
    expect(findTimingAtTime(timings, 99, timings[2].beatId)?.beatId).toBe(
      timings[2].beatId,
    );
  });

  it("evicts oldest cached images (FIFO at 48), bounds long caption words, pads stamp maxWidth, and flips top pointers downward", async () => {
    const constructed: string[] = [];
    class FakeImage {
      decoding = "";
      naturalWidth = 100;
      naturalHeight = 100;
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      private _src = "";
      set src(val: string) {
        this._src = val;
        constructed.push(val);
        queueMicrotask(() => this.onload?.());
      }
      get src() {
        return this._src;
      }
    }
    vi.stubGlobal("Image", FakeImage);
    try {
      const urls = Array.from(
        { length: 49 },
        (_, i) => `data:image/png;base64,evict${String(i).padStart(4, "0")}`,
      );
      for (let i = 0; i < urls.length; i++) {
        await loadStoryboardImages({ [`f${i}`]: urls[i] });
      }
      expect(constructed).toHaveLength(49);

      // Entry 48 and entry 1 are still cached; entry 0 was evicted FIFO
      await loadStoryboardImages({ f48: urls[48], f1: urls[1] });
      expect(constructed).toHaveLength(49);

      await loadStoryboardImages({ f0: urls[0] });
      expect(constructed).toHaveLength(50);
      expect(constructed[49]).toBe(urls[0]);
    } finally {
      vi.unstubAllGlobals();
    }

    const plan = buildFallbackStoryPlan({
      topic: "long word and top pointer",
      style: "cutaway_explainer",
    });
    const longWord = "ABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZ";
    const width = 1080;
    const height = 1920;
    const spy = createSpyContext();
    paintFaceless2D(spy.ctx, {
      width,
      height,
      plan,
      timing: {
        beatId: "b1",
        frameId: "k1",
        start: 0,
        end: 4,
        text: longWord,
        camera: "push_in",
        isPunchIn: false,
        focus: "center",
        crop: { x: 0.5, y: 0.46, scale: 1.04 },
        overlay: {
          kind: "pointer",
          label: "TOP TARGET",
          detail: "Above margin check",
          targetX: 0.3,
          targetY: 0.02,
        },
        words: [{ text: longWord, start: 0, end: 4 }],
      },
      time: 1,
    });

    const captionCall = spy.textCalls.find((t) => t.text === longWord);
    expect(captionCall?.maxWidth).toBeDefined();
    expect(captionCall!.maxWidth!).toBeLessThanOrEqual(width * 0.86);
    expect(captionCall!.x).toBeGreaterThanOrEqual(0);

    // Top pointer target (clamped to 0.18 * height) places pill below target without inverting leader line
    const ty = 0.18 * height;
    const pointerCall = spy.textCalls.find((t) => t.text === "TOP TARGET");
    expect(pointerCall).toBeDefined();
    expect(pointerCall!.y).toBeGreaterThan(ty);
    const moveIdx = spy.pathOps.findIndex(
      (p) => p.op === "moveTo" && Math.abs(p.y - ty) < 1,
    );
    expect(moveIdx).toBeGreaterThanOrEqual(0);
    const elbow = spy.pathOps[moveIdx + 1];
    const anchor = spy.pathOps[moveIdx + 2];
    expect(elbow.op).toBe("lineTo");
    expect(anchor.op).toBe("lineTo");
    expect(elbow.y).toBeGreaterThan(ty);
    expect(anchor.y).toBeGreaterThanOrEqual(elbow.y);

    // Stamp maxWidth leaves room for both outer paddings and the indicator dot offset
    const stampSpy = createSpyContext();
    paintFaceless2D(stampSpy.ctx, {
      width,
      height,
      plan,
      timing: {
        beatId: "b2",
        frameId: "k1",
        start: 0,
        end: 4,
        text: "Ok",
        camera: "push_in",
        isPunchIn: false,
        focus: "center",
        crop: { x: 0.5, y: 0.46, scale: 1.04 },
        overlay: {
          kind: "stamp",
          label: "A".repeat(80),
        },
        words: [{ text: "Ok", start: 0, end: 4 }],
      },
      time: 1,
    });
    const stampCall = stampSpy.textCalls.find((t) => t.text.startsWith("AAAA"));
    expect(stampCall?.maxWidth).toBeDefined();
    const boxW = width * 0.84;
    const padX = width * 0.028;
    const dotOffset = width * 0.028;
    expect(stampCall!.maxWidth!).toBeCloseTo(boxW - padX * 2 - dotOffset, 4);
  });
});
