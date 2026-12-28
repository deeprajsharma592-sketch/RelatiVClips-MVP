export const shotKinds = [
  "clock",
  "chip",
  "satellite",
  "helix",
  "turbine",
  "rail",
  "city",
  "waterway",
  "mechanism",
  "network",
  "corridor",
  "regional",
  "spotlight",
  "editorial",
  "assembly",
] as const;
export const cameraMoves = ["orbit", "track", "macro", "push", "wide"] as const;
export type ShotKind = (typeof shotKinds)[number];
export type CameraMove = (typeof cameraMoves)[number];
export type DirectedBeat = {
  text: string;
  kind: ShotKind;
  camera: CameraMove;
  reason: string;
};
export type Direction = {
  script: string;
  story: string;
  look: string;
  beats: DirectedBeat[];
  reviewCount: number;
};

const nonPhysicalKinds = new Set<ShotKind>([
  "regional",
  "spotlight",
  "editorial",
]);

type RawBeat = {
  text?: unknown;
  kind?: unknown;
  camera?: unknown;
  reason?: unknown;
};

function clean(value: unknown, max: number): value is string {
  return (
    typeof value === "string" &&
    value.length <= max &&
    !!value.trim() &&
    !value.includes("\0")
  );
}
const normalized = (value: string) => value.trim().replace(/\s+/g, " ");
const comparable = (value: string) =>
  normalized(value)
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201c\u201d]/g, '"')
    .replace(/\u2026/g, "...");

function isShotKind(value: unknown): value is ShotKind {
  return (
    typeof value === "string" &&
    (shotKinds as readonly string[]).includes(value)
  );
}

function parseCamera(kind: ShotKind, value: unknown): CameraMove | null {
  if (
    typeof value === "string" &&
    (cameraMoves as readonly string[]).includes(value)
  ) {
    return value as CameraMove;
  }
  if (
    nonPhysicalKinds.has(kind) &&
    (value === undefined ||
      value === null ||
      (typeof value === "string" &&
        (value.trim() === "" || value.trim().toLowerCase() === "none")))
  ) {
    return "wide";
  }
  return null;
}

export function validScript(value: unknown) {
  if (!clean(value, 3200)) return false;
  const words = normalized(value).split(" ");
  return words.length >= 4 && words.length <= 360;
}

// The authoritative script is never taken from model metadata. Only the
// whitelisted shot vocabulary and contiguous spoken words reach the renderer.
export function parseDirection(
  value: unknown,
  original: string,
  reviewCount: number,
): Direction | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const { story, look, beats } = value as {
    story?: unknown;
    look?: unknown;
    beats?: unknown;
  };
  if (
    !clean(story, 500) ||
    !clean(look, 500) ||
    !Array.isArray(beats) ||
    beats.length < 2 ||
    beats.length > 40
  )
    return null;
  const result: DirectedBeat[] = [];
  for (const item of beats) {
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    const beat = item as RawBeat;
    if (
      !clean(beat.text, 240) ||
      !clean(beat.reason, 240) ||
      !isShotKind(beat.kind)
    )
      return null;
    const camera = parseCamera(beat.kind, beat.camera);
    if (!camera) return null;
    const text = normalized(beat.text);
    const count = text.split(" ").length;
    if (count < 2 || count > 9) return null;
    result.push({
      text,
      kind: beat.kind,
      camera,
      reason: beat.reason.trim(),
    });
  }
  const spoken = result.map((beat) => beat.text).join(" ");
  const script = original.trim() || spoken;
  if (!validScript(script) || comparable(script) !== comparable(spoken))
    return null;
  if (
    result.some((b) => b.kind === "regional") &&
    !/\bsiliguri\b/i.test(script)
  )
    return null;
  return {
    script,
    story: story.trim(),
    look: look.trim(),
    beats: result,
    reviewCount,
  };
}

// A one-word cut error is common with punctuation. Move a boundary by at most
// one word, then subject the entire result to the normal script and shot checks.
export function repairDirection(
  value: unknown,
  original: string,
  reviewCount: number,
): Direction | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const { beats } = value as { beats?: unknown };
  if (!Array.isArray(beats) || beats.length < 2 || beats.length > 40)
    return null;
  const words: string[] = [];
  const cuts: number[] = [];
  const rawBeats: RawBeat[] = [];
  for (const item of beats) {
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    const beat = item as RawBeat;
    if (!clean(beat.text, 240)) return null;
    rawBeats.push(beat);
    words.push(...normalized(beat.text).split(" "));
    cuts.push(words.length);
  }
  if (words.length < 2 * rawBeats.length || words.length > 9 * rawBeats.length)
    return null;
  let start = 0;
  const adjusted: RawBeat[] = [];
  for (const [i, beat] of rawBeats.entries()) {
    const left = rawBeats.length - i - 1;
    const earliest = Math.max(start + 2, words.length - 9 * left);
    const latest = Math.min(start + 9, words.length - 2 * left);
    const end = Math.min(latest, Math.max(earliest, cuts[i]));
    if (Math.abs(end - cuts[i]) > 1) return null;
    adjusted.push({ ...beat, text: words.slice(start, end).join(" ") });
    start = end;
  }
  return parseDirection({ ...value, beats: adjusted }, original, reviewCount);
}
