import { afterEach, expect, it, vi } from "vitest";
import {
  directCommand,
  duration,
  locate,
  paint,
  revise,
  storyboard,
  tighten,
  type Shot,
} from "./cut";
import { footage } from "./motion";
import { encode } from "./encode";
import { inspect } from "./inspect";

const mediaState = vi.hoisted(() => ({
  videoTrack: null as unknown,
  audioTrack: null as unknown,
  canEncode: true,
  outputState: "pending" as "pending" | "started" | "canceled" | "finalized",
  videoAdd: vi.fn<() => Promise<void>>(async () => {}),
  audioAdd: vi.fn<() => Promise<void>>(async () => {}),
  cancel: vi.fn<() => Promise<void>>(),
  finalize: vi.fn<() => Promise<void>>(),
  dispose: vi.fn(),
}));

vi.mock("mediabunny", () => ({
  ALL_FORMATS: [],
  BlobSource: class {},
  BufferTarget: class {
    buffer = new ArrayBuffer(8);
  },
  Mp4OutputFormat: class {},
  Input: class {
    getPrimaryVideoTrack = async () => mediaState.videoTrack;
    getPrimaryAudioTrack = async () => mediaState.audioTrack;
    dispose = mediaState.dispose;
  },
  CanvasSink: class {
    async *canvasesAtTimestamps() {}
    getCanvas = async () => null;
  },
  CanvasSource: class {
    add = mediaState.videoAdd;
  },
  AudioBufferSource: class {
    add = mediaState.audioAdd;
  },
  canEncodeAudio: async () => mediaState.canEncode,
  Output: class {
    get state() {
      return mediaState.outputState;
    }
    addVideoTrack() {}
    addAudioTrack() {}
    async start() {
      mediaState.outputState = "started";
    }
    async finalize() {
      await mediaState.finalize();
      mediaState.outputState = "finalized";
    }
    async cancel() {
      mediaState.outputState = "canceled";
      await mediaState.cancel();
    }
  },
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function mockCanvasContext(width = 1080, height = 1920) {
  const gradients: { stops: [number, string][] }[] = [];
  const calls: unknown[][] = [];
  const drawImageCalls: unknown[][] = [];
  const textCalls: { text: string; x: number; y: number; font: string }[] = [];
  const state = {
    canvas: { width, height },
    font: "",
    textAlign: "start",
    textBaseline: "alphabetic",
    fillStyle: "" as unknown,
    shadowColor: "",
    shadowBlur: 0,
    globalAlpha: 1,
    filter: "none",
  };
  const stack: Array<Record<string, unknown>> = [];
  const makeGradient = () => {
    const stops: [number, string][] = [];
    gradients.push({ stops });
    return {
      addColorStop(offset: number, color: string) {
        stops.push([offset, color]);
      },
    };
  };
  const ctx = new Proxy(state, {
    get(target, prop) {
      if (prop === "save")
        return () => {
          stack.push({ ...target });
          calls.push(["save"]);
        };
      if (prop === "restore")
        return () => {
          Object.assign(target, stack.pop());
          calls.push(["restore"]);
        };
      if (prop === "createLinearGradient" || prop === "createRadialGradient")
        return () => makeGradient();
      if (prop === "measureText")
        return (s: string) => ({ width: s.length * 42 });
      if (prop === "drawImage")
        return (...args: unknown[]) => {
          drawImageCalls.push(args);
          calls.push(["drawImage", ...args]);
        };
      if (prop === "fillText")
        return (text: string, x: number, y: number, ...rest: unknown[]) => {
          textCalls.push({ text, x, y, font: target.font });
          calls.push(["fillText", text, x, y, ...rest]);
        };
      if (prop === "fillRect")
        return (...args: unknown[]) => {
          calls.push(["fillRect", ...args, target.shadowBlur]);
        };
      if (prop === "getImageData")
        return (_x: number, _y: number, w: number, h: number) => ({
          data: new Uint8ClampedArray(w * h * 4),
        });
      if (prop in target) return Reflect.get(target, prop);
      return (...args: unknown[]) => {
        calls.push([prop, ...args]);
      };
    },
  }) as unknown as CanvasRenderingContext2D;
  const canvas = {
    width,
    height,
    getContext: () => ctx,
    toDataURL: () => "data:image/jpeg;base64,AA==",
  } as unknown as HTMLCanvasElement;
  Object.assign(state, { canvas });
  return { ctx, canvas, gradients, calls, drawImageCalls, textCalls };
}

const original = [{ start: 2, end: 8, title: "", muted: false, zoom: 1 }];
it("uses source coordinates for split, trim, jump and playback", () => {
  const split = revise(original, 0, { splitAt: 3 });
  const cut = revise(split, 1, { trimStart: 1, title: "B", muted: true });
  expect(duration(cut)).toBe(5);
  expect(locate(cut, 3)).toEqual({ i: 1, source: 6, offset: 3 });
  expect(cut[0]).toBe(split[0]);
  expect(original[0].end).toBe(8);
  expect(revise(cut, 0, { remove: true })).toEqual([cut[1]]);
});
it("prevents invalid edits and deletion of the only scene", () => {
  for (const change of [
    { trimEnd: 6 },
    { splitAt: 0.01 },
    { zoom: Infinity },
    { remove: true },
    { title: "x".repeat(81) },
    { trimStart: -1 },
    { camera: "fly" as never },
  ])
    expect(() => revise(original, 0, change)).toThrow();
});
it("detects sustained silence with handles and preserves other shots", () => {
  const base = revise(original, 0, { splitAt: 3 });
  const data = new Float32Array(8000).fill(0.2);
  data.fill(0, 3000, 4000);
  const next = tighten(base, 0, data, 1000)!;
  expect(next[0].end).toBeCloseTo(3.15);
  expect(next[1].start).toBeCloseTo(3.85);
  expect(next[2]).toBe(base[1]);
  expect(tighten(base, 1, data, 1000)).toBeNull();
  expect(tighten(base, 0, data.fill(0), 1000)).toBeNull();
});
it("uses deterministic local changes only for exact instructions", () => {
  expect(directCommand("Split here", 1.25)).toEqual({ splitAt: 1.25 });
  expect(directCommand("Trim last 1.2 seconds", 0)).toEqual({ trimEnd: 1.2 });
  expect(directCommand("Zoom to 125%", 0)).toEqual({ zoom: 1.25 });
  expect(directCommand("Don't mute this", 0)).toBeNull();
});

it("passes optional camera through revise and storyboard while keeping backwards compatibility", () => {
  const withCamera = revise(original, 0, { camera: "orbit" });
  expect(withCamera[0].camera).toBe("orbit");
  expect(revise(withCamera, 0, { title: "Still orbit" })[0].camera).toBe(
    "orbit",
  );

  const directed = storyboard(original, 0, [
    { at: 0, effect: "rail", camera: "track", title: "Train enters" },
    { at: 3, effect: "city", title: "Skyline" },
  ]);
  expect(directed.map((s) => [s.effect, s.camera, s.title])).toEqual([
    ["rail", "track", "Train enters"],
    ["city", undefined, "Skyline"],
  ]);

  const preserved = storyboard(withCamera, 0, [
    { at: 0, effect: "rail", title: "Keep orbit" },
    { at: 3, effect: "city", camera: "macro", title: "Switch to macro" },
  ]);
  expect(preserved.map((s) => s.camera)).toEqual(["orbit", "macro"]);

  expect(() =>
    storyboard(original, 0, [
      { at: 0, effect: "rail", camera: "drone", title: "Bad" },
      { at: 3, effect: "city", title: "Ok" },
    ]),
  ).toThrow();
});

it("handles spotlight single-word vs multi-word captions and scrim cleanly", () => {
  const single = mockCanvasContext(1080, 1920);
  paint(single.canvas, single.canvas, {
    start: 0,
    end: 3,
    zoom: 1,
    muted: false,
    effect: "spotlight",
    camera: "wide",
    title: "Corridor",
  });
  expect(single.textCalls.map((c) => c.text)).toEqual(["Corridor"]);
  expect(
    single.gradients.some((g) =>
      g.stops.some(([, color]) => color === "#040b12db"),
    ),
  ).toBe(false);

  const multi = mockCanvasContext(1920, 1080);
  paint(multi.canvas, multi.canvas, {
    start: 0,
    end: 3,
    zoom: 1,
    muted: false,
    effect: "spotlight",
    title: "Only one narrow corridor connects all regions across the border",
  });
  expect(multi.textCalls[0].text).toBe("corridor");
  expect(multi.textCalls.length).toBeGreaterThan(2);
  const scrimCall = multi.calls.find(
    ([name, x, y, w, h]) =>
      name === "fillRect" &&
      x === 0 &&
      y === 1080 * 0.54 &&
      w === 1920 &&
      h === 1080 * 0.46,
  );
  expect(scrimCall).toBeDefined();
  expect(scrimCall![5]).toBe(0);
  const captionYs = multi.textCalls.slice(1).map((c) => c.y);
  expect(Math.min(...captionYs)).toBeGreaterThan(1080 * 0.58);
  expect(multi.ctx.shadowBlur).toBe(0);
});

it("paints dark slate backdrop without drawImage(self) for audio-only sources", () => {
  class FakeVideo {
    videoWidth = 0;
    videoHeight = 0;
  }
  vi.stubGlobal("HTMLVideoElement", FakeVideo);
  const zeroVideo = new FakeVideo() as unknown as HTMLVideoElement;

  for (const effect of ["none", "push", "focus", "kinetic"] as const) {
    for (const getSrc of [
      (canvas: HTMLCanvasElement) => canvas,
      () => zeroVideo,
    ]) {
      const { ctx, canvas, gradients, drawImageCalls, textCalls } =
        mockCanvasContext(1080, 1920);
      const shot: Shot = {
        start: 0,
        end: 4,
        zoom: 1,
        muted: false,
        effect,
        title: effect === "kinetic" ? "Opening beat" : "",
      };
      const handled = footage(ctx, getSrc(canvas), shot, 1);
      expect(handled).toBe(effect === "kinetic");
      expect(drawImageCalls).toHaveLength(0);
      expect(
        gradients.some(
          (g) => g.stops[0]?.[1] === "#0b141c" && g.stops[1]?.[1] === "#05080d",
        ),
      ).toBe(true);
      if (effect === "kinetic")
        expect(textCalls.map((c) => c.text).join(" ")).toBe("Opening beat");
    }
  }

  for (const getSrc of [
    (canvas: HTMLCanvasElement) => canvas,
    () => zeroVideo,
  ]) {
    const { ctx, canvas, gradients, drawImageCalls } = mockCanvasContext(
      1080,
      1920,
    );
    const shot: Shot = {
      start: 0,
      end: 4,
      zoom: 1.1,
      muted: false,
      effect: "cinematic",
      title: "Late light",
    };
    const src = getSrc(canvas);
    expect(footage(ctx, src, shot, 1)).toBe(true);
    expect(
      gradients.some(
        (g) => g.stops[0]?.[1] === "#0b141c" && g.stops[1]?.[1] === "#05080d",
      ),
    ).toBe(true);
    expect(drawImageCalls).toHaveLength(1);
    expect(drawImageCalls[0][0]).not.toBe(canvas);
    expect(drawImageCalls[0][0]).not.toBe(zeroVideo);
  }

  const realVideo = Object.assign(new FakeVideo(), {
    videoWidth: 1080,
    videoHeight: 1920,
  }) as unknown as HTMLVideoElement;
  const real = mockCanvasContext(1080, 1920);
  expect(
    footage(
      real.ctx,
      realVideo,
      { start: 0, end: 4, zoom: 1, muted: false, effect: "push", title: "" },
      1,
    ),
  ).toBe(false);
  expect(real.drawImageCalls).toHaveLength(1);
  expect(real.drawImageCalls[0][0]).toBe(realVideo);
});

it("avoids seeked timeouts when already at target and uses 270x480 fallback for audio-only inspect", async () => {
  const { canvas } = mockCanvasContext(270, 480);
  const videoListeners = new Map<string, Set<() => void>>();
  let currentTime = 0;
  let seekSets = 0;
  const fakeVideo = {
    muted: false,
    preload: "",
    duration: 0.0008,
    videoWidth: 0,
    videoHeight: 0,
    get currentTime() {
      return currentTime;
    },
    set currentTime(value: number) {
      seekSets++;
      currentTime = value;
    },
    addEventListener(name: string, fn: () => void) {
      const set = videoListeners.get(name) ?? new Set();
      set.add(fn);
      videoListeners.set(name, set);
    },
    removeEventListener(name: string, fn: () => void) {
      videoListeners.get(name)?.delete(fn);
    },
    set src(_url: string) {
      queueMicrotask(() => {
        for (const fn of videoListeners.get("loadeddata") ?? []) fn();
      });
    },
    removeAttribute() {},
    load() {},
  };
  const fakeCanvas = canvas;
  vi.stubGlobal("document", {
    createElement: (tag: string) => (tag === "video" ? fakeVideo : fakeCanvas),
  });
  vi.stubGlobal("URL", {
    createObjectURL: () => "blob:mock",
    revokeObjectURL: () => {},
  });

  const samples = await inspect(
    new Blob([], { type: "audio/wav" }),
    [{ start: 0, end: 1, zoom: 1, muted: false, title: "", effect: "rail" }],
    new AbortController().signal,
    false,
  );
  expect(samples).toHaveLength(6);
  expect(seekSets).toBe(0);
  expect(fakeCanvas.width).toBe(270);
  expect(fakeCanvas.height).toBe(480);
});

it("exports audio/wav cleanly, clamps audio buffers, hits 99% progress, and cancels on abort", async () => {
  const { canvas } = mockCanvasContext(1080, 1920);
  let created = 0;
  const channel = new Float32Array(24000).fill(0.25);
  class FakeAudioBuffer {
    length: number;
    numberOfChannels: number;
    sampleRate: number;
    private channels: Float32Array[];
    constructor(opts: {
      length: number;
      numberOfChannels: number;
      sampleRate: number;
    }) {
      this.length = opts.length;
      this.numberOfChannels = opts.numberOfChannels;
      this.sampleRate = opts.sampleRate;
      this.channels = Array.from(
        { length: opts.numberOfChannels },
        () => new Float32Array(opts.length),
      );
    }
    getChannelData(c: number) {
      return this.channels[c];
    }
  }
  vi.stubGlobal("AudioBuffer", FakeAudioBuffer);
  vi.stubGlobal(
    "OfflineAudioContext",
    class {
      async decodeAudioData() {
        return {
          duration: 0.5,
          length: channel.length,
          sampleRate: 48000,
          numberOfChannels: 1,
          getChannelData: () => channel,
        };
      }
    },
  );
  vi.stubGlobal("document", {
    createElement: () =>
      created++ === 0 ? canvas : mockCanvasContext(16, 16).canvas,
  });

  mediaState.videoTrack = null;
  mediaState.audioTrack = {};
  mediaState.canEncode = true;
  mediaState.outputState = "pending";
  mediaState.videoAdd.mockImplementation(async () => {});
  mediaState.audioAdd.mockImplementation(async () => {});
  mediaState.finalize.mockImplementation(async () => {});
  mediaState.cancel.mockImplementation(async () => {});

  const file = new File([new Uint8Array(16)], "voice.wav", {
    type: "audio/wav",
  });
  Object.defineProperty(file, "arrayBuffer", {
    value: async () => new ArrayBuffer(16),
  });

  const updates: number[] = [];
  const shots: Shot[] = [
    { start: 0, end: 0.02, zoom: 1, muted: false, effect: "none", title: "" },
    {
      start: 0.02,
      end: 0.03,
      zoom: 1,
      muted: false,
      effect: "push",
      title: "",
    },
    {
      start: 0.03,
      end: 0.6,
      zoom: 1,
      muted: false,
      effect: "cinematic",
      title: "Clamped end",
    },
  ];
  const blob = await encode(
    file,
    shots,
    (p) => updates.push(p),
    new AbortController().signal,
  );
  expect(blob.type).toBe("video/mp4");
  expect(updates.at(-1)).toBe(99);
  expect(mediaState.cancel).not.toHaveBeenCalled();

  const ctrl = new AbortController();
  mediaState.outputState = "pending";
  mediaState.videoAdd.mockImplementationOnce(async () => {
    ctrl.abort();
  });
  await expect(
    encode(file, shots, () => {}, ctrl.signal),
  ).rejects.toMatchObject({
    name: "AbortError",
  });
  expect(mediaState.cancel).toHaveBeenCalledOnce();
});
