import { locate, paint, duration, type Shot } from "./cut";
import { reviewAudio } from "./audio-review";
export type Sample = {
  time: number;
  image: string;
  brightness: number;
  difference: number;
  contrast: number;
};
export function metrics(pixels: Uint8ClampedArray, prev?: Uint8ClampedArray) {
  let sum = 0,
    sq = 0,
    diff = 0;
  const count = pixels.length / 4;
  for (let i = 0; i < pixels.length; i += 4) {
    const l = 0.21 * pixels[i] + 0.72 * pixels[i + 1] + 0.07 * pixels[i + 2];
    sum += l;
    sq += l * l;
    if (prev)
      diff +=
        (Math.abs(pixels[i] - prev[i]) +
          Math.abs(pixels[i + 1] - prev[i + 1]) +
          Math.abs(pixels[i + 2] - prev[i + 2])) /
        3;
  }
  return {
    brightness: Math.round(sum / count),
    contrast: Math.round(
      Math.sqrt(Math.max(0, sq / count - (sum / count) ** 2)),
    ),
    difference: Math.round((diff / count) * 10) / 10,
  };
}
export function review(samples: Sample[]) {
  const issues: string[] = [];
  const blank = samples.filter((s) => s.contrast < 6);
  if (blank.length)
    issues.push(
      "Nearly flat frame at " +
        blank[0].time.toFixed(1) +
        "s. Check for a fade or trim the blank section.",
    );
  const dark = samples.find((s) => s.brightness < 20);
  if (dark)
    issues.push(
      "Very dark frame at " +
        dark.time.toFixed(1) +
        "s. Check subject visibility before keeping this frame.",
    );
  if (samples.length > 2 && samples.slice(1).every((s) => s.difference < 7))
    issues.push(
      "Little visual change from " +
        samples[0].time.toFixed(1) +
        "–" +
        samples.at(-1)!.time.toFixed(1) +
        "s. Consider a gentle push if the scene needs movement.",
    );
  const bright = samples.find((s) => s.brightness > 235);
  if (bright)
    issues.push(
      "Very bright frame at " +
        bright.time.toFixed(1) +
        "s. Check highlight detail and title contrast.",
    );
  const jump = samples.slice(1).find((s) => s.difference > 85);
  if (jump)
    issues.push(
      "Large visual change by " +
        jump.time.toFixed(1) +
        "s. Check transition continuity between samples.",
    );
  return issues;
}
export async function inspect(
  file: Blob,
  shots: Shot[],
  signal: AbortSignal,
  encoded = false,
) {
  const v = document.createElement("video"),
    url = URL.createObjectURL(file);
  v.muted = true;
  v.preload = "auto";
  const canvas = document.createElement("canvas");
  function event(name: string, start: () => void) {
    return new Promise<void>((resolve, reject) => {
      const finish = (err?: Error) => {
        clearTimeout(timer);
        v.removeEventListener(name, ready);
        v.removeEventListener("error", failed);
        signal.removeEventListener("abort", failed);
        if (err) reject(err);
        else resolve();
      };
      const ready = () => finish(),
        failed = () =>
          finish(Error("Cannot inspect this recording. Try H.264 MP4."));
      const timer = setTimeout(failed, 10000);
      v.addEventListener(name, ready);
      v.addEventListener("error", failed);
      signal.addEventListener("abort", failed);
      start();
    });
  }
  try {
    signal.throwIfAborted();
    await event("loadeddata", () => {
      v.src = url;
    });
    const hasVideo = v.videoWidth > 0 && v.videoHeight > 0;
    const ratio = hasVideo
      ? Math.min(1, 480 / Math.max(v.videoWidth, v.videoHeight))
      : 1;
    canvas.width = hasVideo ? Math.round(v.videoWidth * ratio) : 270;
    canvas.height = hasVideo ? Math.round(v.videoHeight * ratio) : 480;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    const total = duration(shots),
      samples: Sample[] = [];
    let prev: Uint8ClampedArray | undefined;
    for (const p of [0.012, 0.16, 0.35, 0.55, 0.76, 0.965]) {
      signal.throwIfAborted();
      const time = p * total,
        { source, i } = locate(shots, time);
      const t = encoded ? time : source;
      const maxTime = Number.isFinite(v.duration)
        ? Math.max(0, v.duration - 0.001)
        : t;
      const target = Math.max(0, Math.min(t, maxTime));
      if (Math.abs(v.currentTime - target) > 0.0005) {
        await event("seeked", () => {
          v.currentTime = target;
        });
      }
      if (encoded) ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
      else paint(canvas, v, shots[i], source);
      const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      samples.push({
        time,
        image: canvas.toDataURL("image/jpeg", 0.69),
        ...metrics(pixels, prev),
      });
      prev = pixels;
    }
    return samples;
  } finally {
    v.removeAttribute("src");
    v.load();
    URL.revokeObjectURL(url);
  }
}

export async function inspectQuality(
  file: Blob,
  shots: Shot[],
  signal: AbortSignal,
  encoded = false,
) {
  const frames = await inspect(file, shots, signal, encoded);
  const quality = review(frames);
  if (!quality.length)
    quality.push(
      "No obvious visual issues in six sampled frames. Check framing and title readability between samples.",
    );
  quality.push(...(await reviewAudio(file, shots, signal, encoded)));
  signal.throwIfAborted();
  return { frames, quality };
}

// Coarse source cut detection. Histogram distance ignores simple camera pans.
export function histogram(pixels: Uint8ClampedArray) {
  const bins = new Float32Array(64);
  for (let i = 0; i < pixels.length; i += 4)
    bins[
      (pixels[i] >> 6) * 16 + (pixels[i + 1] >> 6) * 4 + (pixels[i + 2] >> 6)
    ]++;
  return bins.map((n) => (n * 4) / pixels.length);
}
export function distance(a: Float32Array, b: Float32Array) {
  return a.reduce((sum, x, i) => sum + Math.abs(x - b[i]), 0) / 2;
}
export async function detect(file: File, shot: Shot, signal: AbortSignal) {
  const { Input, BlobSource, CanvasSink, ALL_FORMATS } =
    await import("mediabunny");
  const input = new Input({
    formats: ALL_FORMATS,
    source: new BlobSource(file),
  });
  try {
    const track = await input.getPrimaryVideoTrack();
    if (!track || !(await track.canDecode()))
      throw Error("Scene detection requires a supported video codec.");
    const sink = new CanvasSink(track, { width: 80, poolSize: 2 });
    const times = Array.from(
      { length: Math.ceil((shot.end - shot.start) * 4) },
      (_, j) => shot.start + j * 0.25,
    );
    const starts = [shot.start];
    let prev: Float32Array | undefined;
    let n = 0;
    for await (const sample of sink.canvasesAtTimestamps(times)) {
      signal.throwIfAborted();
      const t = times[n++];
      if (!sample) continue;
      const canvas = sample.canvas;
      const data = canvas
        .getContext("2d")!
        .getImageData(0, 0, canvas.width, canvas.height).data;
      const next = histogram(data);
      if (
        prev &&
        distance(prev, next) > 0.48 &&
        t - starts.at(-1)! >= 0.75 &&
        shot.end - t >= 0.5
      )
        starts.push(t);
      prev = next;
    }
    return starts.map((start, i) => ({
      ...shot,
      start,
      end: starts[i + 1] ?? shot.end,
    }));
  } finally {
    input.dispose();
  }
}
