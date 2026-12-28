import type {
  BrollCutaway,
  EditDocumentInput,
  EditFaceTrackSample,
  EditGraphicAnchor,
  EditGraphicEvent,
  EditLookId,
  EditLookMeta,
  EditMatteRange,
  EditSceneSpec,
  FallbackRecord,
  NormalizedRectTuple,
  RelatiVEditProps,
  StudioLayerVisibility,
} from "./types";

export interface EditFixtureScene {
  id: string;
  frames: [number, number];
  locked: boolean;
  label?: string;
  beat_type?: string | null;
}

export interface EditFixtureAnchor {
  word_id: string;
  text: string;
  source_seconds: number;
  frame: number;
}

export interface EditFixtureGraphic {
  id: string;
  spec_id: string;
  kind: "overlay" | "backdrop";
  scene_id?: string;
  anchors?: EditFixtureAnchor[];
  slots?: Record<string, string>;
  anchor_override?: "top" | "center" | "bottom";
  locked?: boolean;
  enabled?: boolean;
}

export interface EditFixtureAsset {
  id: string;
  owner_id: string;
  version: number;
  missing_fallback: "speaker" | string;
}

export interface EditFixtureTrack {
  id: string;
  track_id?: number;
  frames: [number, number];
  face: NormalizedRectTuple;
  mouth?: NormalizedRectTuple;
}

export interface EditFixtureMatte {
  id?: string;
  t0?: number;
  t1?: number;
  frames?: [number, number];
  enabled: boolean;
  cutout_path?: string;
  proxy_path?: string;
  content_hash?: string;
  qc?: { accepted: boolean; reason?: string };
}

export interface EditFixtureExpected {
  version: number;
  project_id: string;
  revision_id: string;
  owner_id: string;
  look: EditLookMeta;
  frame_count: number;
  scenes: EditFixtureScene[];
  graphic?: EditFixtureGraphic;
  graphics?: EditFixtureGraphic[];
  asset?: EditFixtureAsset;
  assets?: EditFixtureAsset[];
  tracks: EditFixtureTrack[];
  mattes: EditFixtureMatte[];
}

export interface AdaptFixtureOptions {
  doc: EditDocumentInput;
  expected?: EditFixtureExpected | null;
  sourceSrc: string;
  posterSrc?: string;
  brollUrls?: Record<string, string>;
  matteUrls?: Record<string, string>;
  sfxUrls?: Record<string, string>;
  lookOverride?: EditLookId;
  lowMotion?: boolean;
  muted?: boolean;
}

export interface AdaptedProjectMeta {
  projectId: string;
  revisionId: string;
  ownerId: string;
  look: EditLookMeta;
  fps: number;
  frameCount: number;
  scenes: EditSceneSpec[];
  anchorsByGraphicId: Record<string, EditGraphicAnchor[]>;
}

export interface AdaptedFixtureResult {
  props: RelatiVEditProps;
  fallbacks: FallbackRecord[];
  meta: AdaptedProjectMeta;
}

const EPS = 1e-6;

export type FpsInput = number | readonly [number, number];

export interface Rational {
  num: bigint;
  den: bigint;
}

function absBigInt(value: bigint): bigint {
  return value < BigInt(0) ? -value : value;
}

function gcdBigInt(a: bigint, b: bigint): bigint {
  let x = absBigInt(a);
  let y = absBigInt(b);
  while (y !== BigInt(0)) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x || BigInt(1);
}

function makeRational(num: bigint, den: bigint): Rational {
  if (den === BigInt(0)) throw new Error("Rational denominator cannot be zero");
  if (den < BigInt(0)) {
    num = -num;
    den = -den;
  }
  const g = gcdBigInt(num, den);
  return { num: num / g, den: den / g };
}

function numberToRational(value: number): Rational {
  if (!Number.isFinite(value)) throw new Error(`Expected finite number, got ${value}`);
  const str = String(value);
  const match = /^([+-]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(str);
  if (!match) throw new Error(`Unsupported numeric literal: ${str}`);
  const sign = match[1] === "-" ? -BigInt(1) : BigInt(1);
  const intPart = match[2];
  const fracPart = match[3] || "";
  const exp = match[4] ? Number(match[4]) : 0;
  let num = BigInt(intPart + fracPart) * sign;
  const scale = exp - fracPart.length;
  if (scale >= 0) {
    num *= BigInt(10) ** BigInt(scale);
    return { num, den: BigInt(1) };
  }
  return makeRational(num, BigInt(10) ** BigInt(-scale));
}

function addRational(a: Rational, b: Rational): Rational {
  return makeRational(a.num * b.den + b.num * a.den, a.den * b.den);
}

function subRational(a: Rational, b: Rational): Rational {
  return makeRational(a.num * b.den - b.num * a.den, a.den * b.den);
}

function mulRational(a: Rational, b: Rational): Rational {
  return makeRational(a.num * b.num, a.den * b.den);
}

function cmpRational(a: Rational, b: Rational): number {
  const lhs = a.num * b.den;
  const rhs = b.num * a.den;
  return lhs < rhs ? -1 : lhs > rhs ? 1 : 0;
}

/** Exact round-half-to-even matching Python's `round(Fraction)`. */
function roundRationalHalfToEven(r: Rational): number {
  if (r.num < BigInt(0)) return -roundRationalHalfToEven({ num: -r.num, den: r.den });
  const quotient = r.num / r.den;
  const rem = r.num % r.den;
  const twiceRem = rem * BigInt(2);
  if (twiceRem > r.den) return Number(quotient + BigInt(1));
  if (twiceRem < r.den) return Number(quotient);
  return Number(quotient % BigInt(2) === BigInt(0) ? quotient : quotient + BigInt(1));
}

/** Parse integer, float, or `[num, den]` fps (e.g. `[30000, 1001]`) into an exact rational. */
export function parseFpsRational(fps: FpsInput): Rational {
  let rat: Rational;
  if (Array.isArray(fps)) {
    if (fps.length !== 2) throw new Error("fps pair must have length 2");
    const num = Number(fps[0]);
    const den = Number(fps[1]);
    if (!Number.isInteger(num) || !Number.isInteger(den) || num <= 0 || den <= 0) {
      throw new Error("fps numerator and denominator must be positive integers");
    }
    rat = makeRational(BigInt(num), BigInt(den));
  } else if (typeof fps === "number" && Number.isFinite(fps) && fps > 0) {
    rat = numberToRational(fps);
  } else {
    throw new Error(`Unsupported fps value: ${String(fps)}`);
  }
  if (cmpRational(rat, { num: BigInt(120), den: BigInt(1) }) > 0) {
    throw new Error(`fps must be <= 120 (got ${Number(rat.num) / Number(rat.den)})`);
  }
  return rat;
}

function normalizeKeepIntervalsMs(
  keepMs: readonly (readonly [number, number])[],
): Array<[Rational, Rational]> {
  const intervals: Array<[Rational, Rational]> = [];
  let prevEnd: Rational = { num: BigInt(0), den: BigInt(1) };
  for (let idx = 0; idx < keepMs.length; idx += 1) {
    const span = keepMs[idx];
    if (!Array.isArray(span) || span.length !== 2) {
      throw new Error(`keep_ms[${idx}] must be a [start_ms, end_ms] pair`);
    }
    const start = numberToRational(span[0]);
    const end = numberToRational(span[1]);
    if (cmpRational(start, { num: BigInt(0), den: BigInt(1) }) < 0 || cmpRational(end, start) <= 0) {
      throw new Error(`keep_ms[${idx}] must satisfy 0 <= start < end`);
    }
    if (idx > 0 && cmpRational(start, prevEnd) < 0) {
      throw new Error(`keep_ms[${idx}] overlaps or precedes previous interval`);
    }
    intervals.push([start, end]);
    prevEnd = end;
  }
  return intervals;
}

/**
 * Exact rational mirror of `backend/pipeline/cut_mapping.py::map_source_ms_to_frame`.
 * Maps source milliseconds through half-open `[start_ms, end_ms)` retained
 * intervals and rounds once (round-half-to-even) to the output frame index.
 */
export function mapSourceMsToFrame(
  sourceMs: number,
  keepMs: readonly (readonly [number, number])[],
  fps: FpsInput,
): number | null {
  const fpsRat = parseFpsRational(fps);
  const intervals = normalizeKeepIntervalsMs(keepMs);
  const t = numberToRational(sourceMs);
  const thousand = { num: BigInt(1), den: BigInt(1000) };
  let offset: Rational = { num: BigInt(0), den: BigInt(1) };
  for (const [start, end] of intervals) {
    if (cmpRational(t, start) >= 0 && cmpRational(t, end) < 0) {
      const outputMs = addRational(offset, subRational(t, start));
      return roundRationalHalfToEven(mulRational(mulRational(outputMs, fpsRat), thousand));
    }
    offset = addRational(offset, subRational(end, start));
  }
  return null;
}

/**
 * Exact rational mirror of `backend/pipeline/cut_mapping.py::map_source_interval_to_frames`.
 */
export function mapSourceIntervalToFrames(
  startMs: number,
  endMs: number,
  keepMs: readonly (readonly [number, number])[],
  fps: FpsInput,
): [number, number] | null {
  const fpsRat = parseFpsRational(fps);
  const intervals = normalizeKeepIntervalsMs(keepMs);
  const s0 = numberToRational(startMs);
  const s1 = numberToRational(endMs);
  if (cmpRational(s1, s0) <= 0) return null;

  let offset: Rational = { num: BigInt(0), den: BigInt(1) };
  let outStart: Rational | null = null;
  let outEnd: Rational | null = null;
  for (const [k0, k1] of intervals) {
    const ov0 = cmpRational(s0, k0) > 0 ? s0 : k0;
    const ov1 = cmpRational(s1, k1) < 0 ? s1 : k1;
    if (cmpRational(ov0, ov1) < 0) {
      const mapped0 = addRational(offset, subRational(ov0, k0));
      const mapped1 = addRational(offset, subRational(ov1, k0));
      outStart = outStart === null || cmpRational(mapped0, outStart) < 0 ? mapped0 : outStart;
      outEnd = outEnd === null || cmpRational(mapped1, outEnd) > 0 ? mapped1 : outEnd;
    }
    offset = addRational(offset, subRational(k1, k0));
  }
  if (outStart === null || outEnd === null) return null;
  const thousand = { num: BigInt(1), den: BigInt(1000) };
  const f0 = roundRationalHalfToEven(mulRational(mulRational(outStart, fpsRat), thousand));
  const f1 = roundRationalHalfToEven(mulRational(mulRational(outEnd, fpsRat), thousand));
  return f1 > f0 ? [f0, f1] : null;
}

/**
 * Exact rational mirror of `backend/pipeline/cut_mapping.py::map_words_through_cuts`.
 */
export function mapWordsThroughCuts<T extends { id?: string; source_ms?: number }>(
  words: readonly T[],
  keepMs: readonly (readonly [number, number])[],
  fps: FpsInput,
): Array<T & { frame: number | null }> {
  const fpsRat = parseFpsRational(fps);
  const intervals = normalizeKeepIntervalsMs(keepMs);
  const thousand = { num: BigInt(1), den: BigInt(1000) };
  return words.map((word) => {
    if (typeof word.source_ms !== "number" || !Number.isFinite(word.source_ms)) {
      return { ...word, frame: null };
    }
    const t = numberToRational(word.source_ms);
    let offset: Rational = { num: BigInt(0), den: BigInt(1) };
    let frame: number | null = null;
    for (const [start, end] of intervals) {
      if (cmpRational(t, start) >= 0 && cmpRational(t, end) < 0) {
        const outputMs = addRational(offset, subRational(t, start));
        frame = roundRationalHalfToEven(mulRational(mulRational(outputMs, fpsRat), thousand));
        break;
      }
      offset = addRational(offset, subRational(end, start));
    }
    return { ...word, frame };
  });
}

export function frameToSeconds(frame: number, fps: number): number {
  const safeFps = Number.isFinite(fps) && fps > 0 ? fps : 30;
  return frame / safeFps;
}

export function secondsToFrame(sec: number, fps: number): number {
  const safeFps = Number.isFinite(fps) && fps > 0 ? fps : 30;
  if (!Number.isFinite(sec)) return 0;
  return Math.round(sec * safeFps);
}

/** Half-open [f0, f1) lookup so adjacent scenes never double-activate at boundaries. */
export function resolveSceneAtFrame<T extends { frames: [number, number] }>(
  scenes: readonly T[],
  frame: number,
): T | null {
  if (!Array.isArray(scenes) || scenes.length === 0) return null;
  for (const scene of scenes) {
    const [f0, f1] = scene.frames;
    if (frame >= f0 && frame < f1) return scene;
  }
  return null;
}

function defaultTrackId(track: EditFixtureTrack, index: number): number {
  if (typeof track.track_id === "number" && Number.isFinite(track.track_id)) {
    return track.track_id;
  }
  return index;
}

function buildSlotsForGraphic(
  graphic: EditFixtureGraphic,
  anchors: EditGraphicAnchor[],
): Record<string, string> {
  const slots: Record<string, string> = { ...(graphic.slots || {}) };
  if (graphic.spec_id === "gfx_list_reveal") {
    anchors.forEach((anchor, idx) => {
      const key = `item_${idx + 1}`;
      if (!slots[key]) {
        slots[key] = anchor.text;
      }
    });
  }
  return slots;
}

function adaptGraphicEvent(
  graphic: EditFixtureGraphic,
  scenes: readonly EditSceneSpec[],
  fps: number,
  duration: number,
): EditGraphicEvent {
  const anchors: EditGraphicAnchor[] = (graphic.anchors || [])
    .map((anchor) => ({
      word_id: anchor.word_id,
      text: anchor.text,
      source_seconds: anchor.source_seconds,
      frame: anchor.frame,
    }))
    .sort((a, b) => a.frame - b.frame);

  const matchingScene = graphic.scene_id
    ? scenes.find((scene) => scene.id === graphic.scene_id)
    : undefined;

  const fallbackStartFrame = anchors.length > 0 ? anchors[0].frame : 0;
  const startFrame = matchingScene ? matchingScene.frames[0] : fallbackStartFrame;
  const endFrame = matchingScene
    ? matchingScene.frames[1]
    : Math.max(startFrame + 1, secondsToFrame(duration, fps));

  const t0 = frameToSeconds(startFrame, fps);
  const t1 = Math.min(duration, frameToSeconds(endFrame, fps));

  return {
    id: graphic.id,
    spec_id: graphic.spec_id,
    kind: graphic.kind,
    scene_id: graphic.scene_id,
    t0,
    t1: Math.max(t0, t1),
    start_frame: startFrame,
    end_frame: endFrame,
    slots: buildSlotsForGraphic(graphic, anchors),
    anchors,
    anchor_override: graphic.anchor_override,
    locked: graphic.locked ?? matchingScene?.locked ?? false,
    enabled: graphic.enabled ?? true,
  };
}

function adaptMatteRanges(
  mattes: readonly EditFixtureMatte[],
  fps: number,
): EditMatteRange[] {
  return mattes.map((matte) => {
    const t0 =
      typeof matte.t0 === "number"
        ? matte.t0
        : matte.frames
          ? frameToSeconds(matte.frames[0], fps)
          : 0;
    const t1 =
      typeof matte.t1 === "number"
        ? matte.t1
        : matte.frames
          ? frameToSeconds(matte.frames[1], fps)
          : t0;
    return {
      t0,
      t1,
      enabled: Boolean(matte.enabled),
      cutout_path: matte.cutout_path,
      proxy_path: matte.proxy_path,
      content_hash: matte.content_hash,
      qc: matte.qc ? { accepted: Boolean(matte.qc.accepted), reason: matte.qc.reason } : { accepted: false },
    };
  });
}

function studioLayersForLook(look: EditLookId): Partial<StudioLayerVisibility> {
  switch (look) {
    case "original":
      return {
        layout: true,
        captions: false,
        hero: false,
        fx: false,
        sfx: false,
        graphics: false,
        backdrops: false,
        broll: false,
      };
    case "quiet":
      return {
        layout: true,
        captions: true,
        hero: false,
        fx: false,
        sfx: false,
        graphics: false,
        backdrops: false,
        broll: false,
      };
    case "illustrated":
    default:
      return {
        layout: true,
        captions: true,
        hero: true,
        fx: true,
        sfx: true,
        graphics: true,
        backdrops: true,
        broll: true,
      };
  }
}

/**
 * Non-destructive Look switch: keeps source URL, duration, fps, captions, and
 * word timings untouched so Original / Quiet / Illustrated stay frame-locked.
 */
export function applyLookToProps(
  props: RelatiVEditProps,
  look: EditLookId,
): RelatiVEditProps {
  const nextStyle = look === "quiet" ? "p3" : look === "original" ? props.doc.style : props.doc.style || "p1";
  const nextLookMeta: EditLookMeta = {
    id: look,
    version: props.doc.look?.version ?? 1,
    seed: props.seed ?? props.doc.look?.seed ?? 1214,
  };

  return {
    ...props,
    styleId: nextStyle,
    studioLayers: {
      ...props.studioLayers,
      ...studioLayersForLook(look),
    },
    layers: {
      layout: true,
      captions: look !== "original",
      hero: look === "illustrated",
      fx: look === "illustrated",
      sfx: look === "illustrated",
    },
    doc: {
      ...props.doc,
      look: nextLookMeta,
    },
  };
}

function hasResolvedCutaway(
  cutaway: BrollCutaway,
  brollUrls: Record<string, string> | undefined,
): boolean {
  if (!brollUrls) return false;
  const direct = brollUrls[cutaway.src];
  if (typeof direct === "string" && direct.trim().length > 0) return true;
  if (cutaway.id) {
    const byId = brollUrls[cutaway.id];
    if (typeof byId === "string" && byId.trim().length > 0) return true;
  }
  return false;
}

export function adaptFixtureToEditProps(
  options: AdaptFixtureOptions,
): AdaptedFixtureResult {
  const { doc, expected, sourceSrc, posterSrc, brollUrls, matteUrls, sfxUrls, lowMotion, muted } =
    options;

  const fps = Number.isFinite(doc.fps) && (doc.fps ?? 0) > 0 ? (doc.fps as number) : 30;
  const frameCount = expected?.frame_count ?? Math.max(1, secondsToFrame(doc.duration, fps));
  const duration = Number.isFinite(doc.duration) && doc.duration > 0 ? doc.duration : frameToSeconds(frameCount, fps);

  const scenes: EditSceneSpec[] = (expected?.scenes || doc.scenes || []).map((scene) => ({
    id: scene.id,
    frames: [scene.frames[0], scene.frames[1]],
    locked: Boolean(scene.locked),
    label: scene.label,
    beat_type: scene.beat_type ?? null,
  }));

  const rawGraphics: EditFixtureGraphic[] = [];
  if (expected?.graphic) rawGraphics.push(expected.graphic);
  if (Array.isArray(expected?.graphics)) {
    for (const item of expected.graphics) {
      if (!rawGraphics.some((existing) => existing.id === item.id)) {
        rawGraphics.push(item);
      }
    }
  }

  const adaptedGraphics: EditGraphicEvent[] =
    rawGraphics.length > 0
      ? rawGraphics.map((g) => adaptGraphicEvent(g, scenes, fps, duration))
      : [...(doc.graphics || [])];

  const anchorsByGraphicId: Record<string, EditGraphicAnchor[]> = {};
  for (const graphic of adaptedGraphics) {
    anchorsByGraphicId[graphic.id] = graphic.anchors ? [...graphic.anchors] : [];
  }

  const faceTracks: EditFaceTrackSample[] =
    expected?.tracks && expected.tracks.length > 0
      ? expected.tracks.map((track, index) => ({
          track_id: defaultTrackId(track, index),
          t0: Math.max(0, frameToSeconds(track.frames[0], fps)),
          t1: Math.min(duration, frameToSeconds(track.frames[1], fps)),
          face_box: [...track.face] as NormalizedRectTuple,
          mouth_box: track.mouth ? ([...track.mouth] as NormalizedRectTuple) : undefined,
        }))
      : [...(doc.face_tracks || [])];

  const adaptedMattes: EditMatteRange[] =
    expected?.mattes && expected.mattes.length > 0
      ? adaptMatteRanges(expected.mattes, fps)
      : [...(doc.matte_ranges || [])];

  const fallbacks: FallbackRecord[] = [];
  const rawCutaways = doc.meta?.style_overrides?.broll_cutaways || [];
  const resolvedCutaways: BrollCutaway[] = [];
  const fallbackAssetPolicy = new Map<string, string>();
  if (expected?.asset) fallbackAssetPolicy.set(expected.asset.id, expected.asset.missing_fallback);
  for (const asset of expected?.assets || []) {
    fallbackAssetPolicy.set(asset.id, asset.missing_fallback);
  }

  for (const cutaway of rawCutaways) {
    if (!cutaway || !(Number(cutaway.t1) > Number(cutaway.t0) + EPS)) continue;
    if (hasResolvedCutaway(cutaway, brollUrls)) {
      resolvedCutaways.push({ ...cutaway });
    } else {
      const f0 = Math.max(0, secondsToFrame(cutaway.t0, fps));
      const f1 = Math.min(frameCount, secondsToFrame(cutaway.t1, fps));
      const policy = fallbackAssetPolicy.get(cutaway.src) || "speaker";
      fallbacks.push({
        id: cutaway.id || cutaway.src,
        reason: `missing_asset_fallback_${policy}`,
        frames: [f0, f1],
      });
    }
  }

  const lookId: EditLookId = options.lookOverride || expected?.look?.id || doc.look?.id || "illustrated";
  const lookMeta: EditLookMeta = {
    id: lookId,
    version: expected?.look?.version ?? doc.look?.version ?? 1,
    seed: expected?.look?.seed ?? doc.look?.seed ?? 1214,
  };

  const adaptedDoc: EditDocumentInput = {
    ...doc,
    fps,
    duration,
    size: doc.size ? [doc.size[0], doc.size[1]] : [1080, 1920],
    scenes,
    graphics: adaptedGraphics,
    face_tracks: faceTracks,
    matte_ranges: adaptedMattes,
    look: lookMeta,
    meta: {
      ...(doc.meta || {}),
      style_overrides: {
        ...(doc.meta?.style_overrides || {}),
        broll_cutaways: resolvedCutaways,
      },
    },
  };

  const baseProps: RelatiVEditProps = {
    doc: adaptedDoc,
    sourceSrc,
    posterSrc,
    sfxUrls,
    matteUrls,
    brollUrls,
    brollCutaways: resolvedCutaways,
    muted,
    lowMotion: Boolean(lowMotion),
    seed: lookMeta.seed,
  };

  const finalProps = applyLookToProps(baseProps, lookId);

  return {
    props: finalProps,
    fallbacks,
    meta: {
      projectId: expected?.project_id || doc.clip_id,
      revisionId: expected?.revision_id || "revision-1",
      ownerId: expected?.owner_id || "local",
      look: lookMeta,
      fps,
      frameCount,
      scenes,
      anchorsByGraphicId,
    },
  };
}
