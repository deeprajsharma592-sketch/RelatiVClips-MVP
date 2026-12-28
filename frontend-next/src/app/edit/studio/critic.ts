import { paint, type Shot } from "./cut";
import type { CameraMove } from "./direction";
import { metrics } from "./inspect";
import { physical, stage } from "./stage";

const FRAME_WIDTH = 216;
const FRAME_HEIGHT = 384;
const SAMPLE_HEIGHT = 260;
const CANDIDATE_CAMERAS: readonly CameraMove[] = [
  "orbit",
  "macro",
  "wide",
  "push",
];

function checkCaptionPace(
  shot: Shot,
  at: string,
  length: number,
  issues: string[],
) {
  const title = (shot.title ?? "").trim();
  if (title && title.split(/\s+/).length > length * 4.8) {
    issues.push(at + " · Caption may be too fast.");
  }
}

function formatSummary(total: number, rendered: number, revised: number) {
  return [
    total + " shots reviewed",
    rendered + " in Three.js",
    revised + " camera changes",
  ].join(" · ");
}

function selectCamera(
  shot: Shot,
  previousShot: Shot | undefined,
  previous: Uint8ClampedArray,
  pixels: Uint8ClampedArray,
  frame: (s: Shot, p: number) => Uint8ClampedArray,
  signal: AbortSignal,
): { shot: Shot; pixels: Uint8ClampedArray; revised: boolean } {
  const baseDiff = metrics(pixels, previous).difference;
  if (baseDiff >= 10) {
    return { shot, pixels, revised: false };
  }

  let bestShot = shot;
  let bestPixels = pixels;
  let bestDiff = baseDiff;

  const tryCandidates = (cams: CameraMove[]) => {
    for (const camera of cams) {
      signal.throwIfAborted();
      const alternate: Shot = { ...shot, camera };
      const test = frame(alternate, 0.65);
      const diff = metrics(test, previous).difference;
      if (diff > baseDiff + 3 && diff > bestDiff) {
        bestShot = alternate;
        bestPixels = test;
        bestDiff = diff;
      }
    }
  };

  const candidates = CANDIDATE_CAMERAS.filter((cam) => cam !== shot.camera);
  // Avoid repeating the previous shot's camera unless no other move differentiates the frame.
  const preferred = candidates.filter((cam) => cam !== previousShot?.camera);
  tryCandidates(preferred);
  if (
    bestShot === shot &&
    previousShot?.camera &&
    candidates.includes(previousShot.camera)
  ) {
    tryCandidates([previousShot.camera]);
  }

  return {
    shot: bestShot,
    pixels: bestPixels,
    revised: bestShot !== shot,
  };
}

/** Review rendered shots for visibility, repetition, motion, camera variety, and caption pace. */
export async function critique(shots: Shot[], signal: AbortSignal) {
  signal.throwIfAborted();
  if (!shots.length) {
    return {
      shots: [] as Shot[],
      summary: formatSummary(0, 0, 0),
      issues: [] as string[],
    };
  }

  const canvas =
    typeof document !== "undefined" ? document.createElement("canvas") : null;
  if (canvas) {
    canvas.width = FRAME_WIDTH;
    canvas.height = FRAME_HEIGHT;
  }
  const c = canvas?.getContext("2d", { willReadFrequently: true }) ?? null;

  if (!canvas || !c) {
    const issues: string[] = [];
    for (const [i, shot] of shots.entries()) {
      signal.throwIfAborted();
      const at = shot.start.toFixed(1) + "s";
      const length = Math.max(0, shot.end - shot.start);
      checkCaptionPace(shot, at, length, issues);
      if (i % 2 === 0) await new Promise((resolve) => setTimeout(resolve, 0));
    }
    signal.throwIfAborted();
    issues.unshift("Canvas unavailable. Skipped frame inspection.");
    return {
      shots: [...shots],
      summary: formatSummary(shots.length, 0, 0),
      issues,
    };
  }

  const source = document.createElement("canvas");
  const issues: string[] = [];
  let previous: Uint8ClampedArray | undefined;
  let previousShot: Shot | undefined;
  let revised = 0;
  let rendered = 0;
  let fallback = 0;
  const result: Shot[] = [];

  for (const [i, shot] of shots.entries()) {
    signal.throwIfAborted();
    const at = shot.start.toFixed(1) + "s";
    const length = Math.max(0, shot.end - shot.start);
    const physicalShot = Boolean(shot.effect && physical.includes(shot.effect));
    const frame = (s: Shot, p: number) => {
      c.clearRect?.(0, 0, canvas.width, canvas.height);
      paint(canvas, source, s, s.start + length * p);
      return c.getImageData(0, 0, FRAME_WIDTH, SAMPLE_HEIGHT).data;
    };

    let current = shot;
    let pixels = frame(current, 0.65);

    if (previous && physicalShot) {
      const next = selectCamera(
        current,
        previousShot,
        previous,
        pixels,
        frame,
        signal,
      );
      current = next.shot;
      pixels = next.pixels;
      if (next.revised) revised++;
    }

    if (physicalShot) {
      // Check Three.js availability on the finalized shot so rendered/fallback counts stay exact.
      if (stage(c, current, 0.5)) rendered++;
      else fallback++;
    }

    const m = metrics(pixels, previous);
    if (m.contrast < 7 || m.brightness < 16) {
      issues.push(at + " · Check subject visibility.");
    }
    if (previous && m.difference < 8) {
      issues.push(at + " · Framing resembles the previous shot.");
    }
    if (length > 4) {
      const opening = frame(current, 0.12);
      if (metrics(pixels, opening).difference < 7) {
        issues.push(at + " · Very little motion during a long hold.");
      }
    }
    checkCaptionPace(shot, at, length, issues);

    previous = pixels;
    previousShot = current;
    result.push(current);
    if (i % 2 === 0) await new Promise((resolve) => setTimeout(resolve, 0));
  }

  signal.throwIfAborted();
  const summary = formatSummary(shots.length, rendered, revised);
  if (fallback) {
    issues.unshift(
      "WebGL unavailable for " + fallback + " shots. Using 2D illustrations.",
    );
  }
  return { shots: result, summary, issues };
}
