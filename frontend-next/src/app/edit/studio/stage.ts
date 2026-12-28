import { customAssets } from "./assets";
import type { Shot } from "./cut";
import type { CameraMove, DirectedBeat, Direction } from "./direction";

let renderer: typeof import("./three-scenes") | undefined;

const BOUNDARY_EPS = 1e-3;
const MIN_SHOT_SECONDS = 0.105;

export async function loadStage() {
  renderer ??= await import("./three-scenes");
}

export function closeStage() {
  renderer?.disposeThree();
}

export const physical = [
  ...Object.keys(customAssets),
  "rail",
  "city",
  "waterway",
  "mechanism",
  "network",
  "corridor",
  "assembly",
];

/** Render a physical 3D scene onto the 2D canvas, defaulting omitted camera moves to `"push"`. */
export function stage(c: CanvasRenderingContext2D, s: Shot, p: number) {
  return !!(
    s.effect &&
    physical.includes(s.effect) &&
    renderer?.drawThree(c, s.effect, p, s.camera ?? "push")
  );
}

type BeatChunk = {
  beat: DirectedBeat;
  beatIndex: number;
  words: string[];
};

function splitBeatChunks(beats: DirectedBeat[]): BeatChunk[] {
  return beats.flatMap((beat, beatIndex) => {
    const tokens = beat.text.trim().split(/\s+/).filter(Boolean);
    const count = Math.ceil(tokens.length / 6);
    const groups = Array.from({ length: count }, (_, j) => ({
      beat,
      beatIndex,
      words: tokens.slice(
        Math.floor((j * tokens.length) / count),
        Math.floor(((j + 1) * tokens.length) / count),
      ),
    }));
    return groups.flatMap(({ words }) => {
      const parts: BeatChunk[] = [];
      for (const word of words) {
        if (word.length > 80)
          throw Error(
            "Shorten individual words to 80 characters for captions.",
          );
        const last = parts.at(-1);
        if (!last || last.words.join(" ").length + 1 + word.length > 80)
          parts.push({ beat, beatIndex, words: [word] });
        else last.words.push(word);
      }
      return parts;
    });
  });
}

function nextCamera(prev: Shot | undefined, beat: DirectedBeat): CameraMove {
  if (prev?.effect === beat.kind && prev.camera === beat.camera) {
    return beat.camera === "macro" ? "wide" : "macro";
  }
  return beat.camera;
}

/** Build contiguous shot intervals covering `[0, duration]` from a storyboard and optional word start times. */
export function editNarration(
  plan: Direction,
  duration: number,
  starts: number[],
): { shots: Shot[]; aligned: boolean } {
  if (
    !Number.isFinite(duration) ||
    duration <= 0 ||
    duration > 300 ||
    duration < plan.beats.length * 0.15
  ) {
    throw Error(
      "Use narration under five minutes with enough time for each shot.",
    );
  }
  const words = plan.script.trim().split(/\s+/).filter(Boolean);
  const chunks = splitBeatChunks(plan.beats);
  if (chunks.length > 100) throw Error("Shorten the script to fit 100 scenes.");
  if (!words.length || !chunks.length) {
    throw Error("Use narration with at least one shot.");
  }

  // Allow 1 ms tolerance on trailing word starts from integer ms rounding and audio decode drift.
  const aligned =
    starts.length === words.length &&
    starts.every(
      (v, i) =>
        Number.isFinite(v) &&
        v >= 0 &&
        v <= duration + BOUNDARY_EPS &&
        (!i || v >= starts[i - 1]),
    );

  const weights = words.map(
    (w) => Math.max(2, Math.min(12, w.length)) + (/[.!?]$/.test(w) ? 3 : 1),
  );
  const total = weights.reduce((a, b) => a + b, 0);

  let word = 0;
  let time = 0;
  let weightSum = 0;
  const shots: Shot[] = [];

  for (const [k, chunk] of chunks.entries()) {
    const isLast = k === chunks.length - 1;
    const prevWord = word;
    word = Math.min(words.length, word + chunk.words.length);
    for (let w = prevWord; w < word; w++) weightSum += weights[w];

    const end =
      isLast || word >= words.length
        ? duration
        : aligned
          ? Math.min(duration, starts[word])
          : Math.min(duration, (duration * weightSum) / total);

    if (end - time < MIN_SHOT_SECONDS) {
      if (aligned) return editNarrationUnaligned(plan, duration);
      throw Error("The narration is too short for these shots.");
    }

    const { beat, beatIndex } = chunk;
    shots.push({
      start: time,
      end,
      zoom: 1,
      muted: false,
      title: chunk.words.join(" "),
      effect: beat.kind,
      camera: nextCamera(shots.at(-1), beat),
      reason: beat.reason,
      beat: beatIndex,
    });
    time = end;
  }

  return { shots, aligned };
}

function editNarrationUnaligned(
  plan: Direction,
  duration: number,
): { shots: Shot[]; aligned: boolean } {
  return editNarration(plan, duration, []);
}
