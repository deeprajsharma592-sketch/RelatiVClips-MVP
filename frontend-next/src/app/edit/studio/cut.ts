import { effects, footage, type Effect } from "./motion";
export type Shot = {
  effect?: Effect;
  start: number;
  end: number;
  zoom: number;
  muted: boolean;
  title: string;
};
export type Change = {
  effect?: Effect;
  trimStart?: number;
  trimEnd?: number;
  zoom?: number;
  muted?: boolean;
  title?: string;
  splitAt?: number;
  remove?: boolean;
};
export const lengthOf = (s: Shot) => s.end - s.start;
export const duration = (shots: Shot[]) =>
  shots.reduce((a, s) => a + lengthOf(s), 0);
export function locate(shots: Shot[], time: number) {
  let offset = 0;
  for (let i = 0; i < shots.length; i++) {
    const s = shots[i];
    if (time < offset + lengthOf(s) || i === shots.length - 1)
      return {
        i,
        source: Math.max(s.start, Math.min(s.end, s.start + time - offset)),
        offset,
      };
    offset += lengthOf(s);
  }
  throw Error("Missing footage");
}
const numberIn = (n: unknown, min: number, max: number) =>
  typeof n === "number" && Number.isFinite(n) && n >= min && n <= max;
export function revise(shots: Shot[], index: number, patch: Change) {
  const old = shots[index];
  if (
    !old ||
    !patch ||
    typeof patch !== "object" ||
    Object.keys(patch).some(
      (k) =>
        ![
          "effect",
          "trimStart",
          "trimEnd",
          "zoom",
          "title",
          "muted",
          "splitAt",
          "remove",
        ].includes(k),
    )
  )
    throw Error("Unsupported edit.");
  const {
    effect = old.effect,
    trimStart = 0,
    trimEnd = 0,
    zoom = old.zoom,
    title = old.title,
    muted = old.muted,
    remove = false,
    splitAt,
  } = patch;
  if (
    (effect !== undefined &&
      (typeof effect !== "string" || !Object.hasOwn(effects, effect))) ||
    !numberIn(zoom, 1, 2) ||
    typeof title !== "string" ||
    title.length > 80 ||
    typeof muted !== "boolean" ||
    typeof remove !== "boolean" ||
    !numberIn(trimStart, 0, lengthOf(old)) ||
    !numberIn(trimEnd, 0, lengthOf(old))
  )
    throw Error("Invalid scene settings.");
  const shot = {
    ...old,
    effect,
    start: old.start + trimStart,
    end: old.end - trimEnd,
    zoom,
    title,
    muted,
  };
  if (remove && (shots.length === 1 || Object.keys(patch).length !== 1))
    throw Error("Keep at least one scene and remove scenes separately.");
  let replacement = remove ? [] : [shot];
  if (splitAt !== undefined) {
    if (!numberIn(splitAt, 0, lengthOf(old)) || shots.length >= 100)
      throw Error("Invalid split point.");
    const point = old.start + splitAt;
    replacement = [
      { ...shot, end: point },
      { ...shot, start: point },
    ];
  }
  if (replacement.some((s) => lengthOf(s) < 0.1))
    throw Error("Leave at least 0.1 seconds in each scene.");
  return [...shots.slice(0, index), ...replacement, ...shots.slice(index + 1)];
}
export function paint(
  canvas: HTMLCanvasElement,
  source: CanvasImageSource,
  shot: Shot,
  time = shot.start,
) {
  const ctx = canvas.getContext("2d")!,
    w = canvas.width,
    h = canvas.height;
  if (footage(ctx, source, shot, time)) return;
  if (!shot.title) return;
  const size = Math.round(Math.min(w, h) * 0.064);
  ctx.font = "700 " + size + "px Arial";
  ctx.textAlign = "center";
  ctx.fillStyle = "white";
  ctx.shadowColor = "black";
  ctx.shadowBlur = size * 0.3;
  const lines: string[] = [];
  for (const word of shot.title.split(/\s+/)) {
    const prev = lines.at(-1);
    if (prev && ctx.measureText(prev + " " + word).width < w * 0.86)
      lines[lines.length - 1] += " " + word;
    else lines.push(word);
  }
  lines.forEach((line, i) =>
    ctx.fillText(
      line,
      w * 0.5,
      h * 0.79 - (lines.length - i - 1) * size * 1.15,
      w * 0.88,
    ),
  );
  ctx.shadowBlur = 0;
}

// Keep a short handle on each side of a pause. Only remove sustained quiet.
export function tighten(
  base: Shot[],
  index: number,
  pcm: Float32Array,
  rate: number,
) {
  const shot = base[index];
  const keep: Shot[] = [];
  const block = Math.round(rate * 0.02);
  let cursor = shot.start,
    quiet = -1;
  const end = Math.min(pcm.length, Math.floor(shot.end * rate));
  function flush(t: number) {
    if (quiet >= 0 && t - quiet >= 0.7) {
      const out = Math.min(quiet + 0.15, shot.end);
      if (out - cursor >= 0.2) keep.push({ ...shot, start: cursor, end: out });
      cursor = Math.max(cursor, t - 0.15);
    }
    quiet = -1;
  }
  for (let i = Math.round(shot.start * rate); i < end; i += block) {
    let power = 0;
    for (let j = i; j < Math.min(end, i + block); j++) power += pcm[j] ** 2;
    if (power / block < 0.00004) {
      if (quiet < 0) quiet = i / rate;
    } else flush(i / rate);
  }
  flush(end / rate);
  if (shot.end - cursor >= 0.2) keep.push({ ...shot, start: cursor });
  if (
    !keep.length ||
    duration(keep) < 0.4 ||
    duration(keep) >= lengthOf(shot) - 0.01
  )
    return null;
  if (base.length + keep.length > 101)
    throw Error("Split the scene into smaller sections first.");
  return [...base.slice(0, index), ...keep, ...base.slice(index + 1)];
}

// Exact instructions are deterministic and need no model round trip.
export function directCommand(
  request: string,
  position: number,
): Change | null {
  const text = request.trim().replace(/[.!]$/, "");
  if (/^split (here|at (the )?playhead)$/i.test(text))
    return { splitAt: position };
  if (/^(un)?mute( this| the)?( scene| audio)?$/i.test(text))
    return { muted: !/^un/i.test(text) };
  const zoom = text.match(/^zoom(?: in)?(?: to)? (\d+(?:\.\d+)?)(x|×|%)$/i);
  if (zoom) return { zoom: Number(zoom[1]) / (zoom[2] === "%" ? 100 : 1) };
  const trim = text.match(
    /^trim (?:the )?(first|last) (\d+(?:\.\d+)?) ?s(?:econds?)?$/i,
  );
  if (trim)
    return trim[1].toLowerCase() === "first"
      ? { trimStart: Number(trim[2]) }
      : { trimEnd: Number(trim[2]) };
  const title = request.match(/^(?:add |set )?title:\s*(.+)$/i);
  if (title) return { title: title[1] };
  return null;
}

export function storyboard(
  base: Shot[],
  index: number,
  beats: unknown,
): Shot[] {
  if (
    !Array.isArray(beats) ||
    beats.length < 2 ||
    beats.length > 8 ||
    base.length + beats.length > 101
  )
    throw Error("Use 2–8 beats within the scene limit.");
  const original = base[index];
  const replacements = beats.map((beat, i) => {
    if (
      !beat ||
      typeof beat !== "object" ||
      !numberIn(beat.at, 0, lengthOf(original)) ||
      (!i && beat.at !== 0) ||
      typeof beat.effect !== "string" ||
      typeof beat.title !== "string"
    )
      throw Error("Invalid storyboard.");
    const end = i === beats.length - 1 ? lengthOf(original) : beats[i + 1]?.at;
    if (!numberIn(end, beat.at + 0.35, lengthOf(original)))
      throw Error("Scenes must be at least 0.35s long.");
    return revise([original], 0, {
      trimStart: beat.at,
      trimEnd: lengthOf(original) - end,
      effect: beat.effect,
      title: beat.title,
    })[0];
  });
  return [...base.slice(0, index), ...replacements, ...base.slice(index + 1)];
}
