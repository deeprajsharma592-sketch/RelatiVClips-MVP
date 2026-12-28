import { resolvedCues } from "./graphics/cues";
/**
 * Deterministic measurement sidecar emitter (Charter §4.0).
 *
 * Pure TypeScript with zero Node built-ins so the browser preview and the
 * Remotion export CLI produce the exact same SHA-256 document hash and
 * bounding-box evidence directly compatible with `scripts/edit_qc.py --evidence`.
 */

import {
  STAGE_H,
  STAGE_W,
  activeFaceSample,
  captionStyleFor,
  computeCaptionBox,
  effectiveStudioLayers,
  documentGraphics,
  heroFontSizePx,
  matteCoveringRanges,
  platformSafeAreaRect,
  resolveCutaways,
  resolveMatteUrl,
} from "./edit-math";
import { resolveSceneAtFrame, secondsToFrame } from "./fixture-adapter";
import { backdropById } from "./graphics/backdrops";
import { graphicById } from "./graphics/catalog";
import { resolveBackdropGate, resolveOverlayPlacement } from "./graphics/renderers/gate";
import type {
  BackdropMeasurement,
  EditDocumentInput,
  FallbackRecord,
  KeyframeMeasurement,
  MatteBoundaryMeasurement,
  MeasurementSidecar,
  NormalizedRectTuple,
  RelatiVEditProps,
} from "./types";

function canonicalizeValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonicalizeValue);
  if (value === null || value === undefined) return null;
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    for (const key of Object.keys(record).sort()) {
      if (record[key] !== undefined) {
        out[key] = canonicalizeValue(record[key]);
      }
    }
    return out;
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return 0;
    return Object.is(value, -0) ? 0 : value;
  }
  return value;
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(canonicalizeValue(value));
}

function utf8Bytes(str: string): Uint8Array {
  const bytes: number[] = [];
  for (let i = 0; i < str.length; i += 1) {
    let code = str.charCodeAt(i);
    if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
      const next = str.charCodeAt(i + 1);
      if (next >= 0xdc00 && next <= 0xdfff) {
        code = 0x10000 + ((code - 0xd800) << 10) + (next - 0xdc00);
        i += 1;
      }
    }
    if (code < 0x80) {
      bytes.push(code);
    } else if (code < 0x800) {
      bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
    } else if (code < 0x10000) {
      bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
    } else {
      bytes.push(
        0xf0 | (code >> 18),
        0x80 | ((code >> 12) & 0x3f),
        0x80 | ((code >> 6) & 0x3f),
        0x80 | (code & 0x3f),
      );
    }
  }
  return new Uint8Array(bytes);
}

const SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function rotr(value: number, shift: number): number {
  return (value >>> shift) | (value << (32 - shift));
}

/** Pure synchronous SHA-256 (FIPS 180-4) for browser + Node parity. */
export function sha256Hex(input: string): string {
  const bytes = utf8Bytes(input);
  const bitLen = bytes.length * 8;
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const padded = new Uint8Array(paddedLen);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;

  const w = new Uint32Array(64);
  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }

    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    let f = h5;
    let g = h6;
    let h = h7;

    for (let i = 0; i < 64; i += 1) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;

      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }

    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
    h5 = (h5 + f) >>> 0;
    h6 = (h6 + g) >>> 0;
    h7 = (h7 + h) >>> 0;
  }

  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((word) => word.toString(16).padStart(8, "0"))
    .join("");
}

export function hashEditDocument(doc: EditDocumentInput): string {
  return sha256Hex(canonicalJson(doc));
}

/**
 * Recursive-descent JSON canonicalizer that preserves exact source numeric
 * lexemes (e.g. `0.0`, `1.0`, `12.0`) so SHA-256 matches Python's
 * `json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`
 * byte-for-byte.
 */
export function canonicalJsonPreservingTokens(rawJsonText: string): string {
  let pos = 0;
  const len = rawJsonText.length;

  const skipWs = () => {
    while (pos < len) {
      const ch = rawJsonText.charCodeAt(pos);
      if (ch === 32 || ch === 9 || ch === 10 || ch === 13) pos += 1;
      else break;
    }
  };

  const readStringToken = (): { raw: string; decoded: string } => {
    const start = pos;
    if (rawJsonText[pos] !== '"') throw new Error(`Expected '"' at offset ${pos}`);
    pos += 1;
    while (pos < len) {
      const ch = rawJsonText[pos];
      if (ch === "\\") {
        pos += 2;
        continue;
      }
      if (ch === '"') {
        pos += 1;
        const raw = rawJsonText.slice(start, pos);
        const decoded = JSON.parse(raw) as string;
        return { raw: JSON.stringify(decoded), decoded };
      }
      pos += 1;
    }
    throw new Error("Unterminated JSON string");
  };

  const readNumberToken = (): string => {
    const start = pos;
    if (rawJsonText[pos] === "-") pos += 1;
    while (pos < len && rawJsonText[pos] >= "0" && rawJsonText[pos] <= "9") pos += 1;
    if (rawJsonText[pos] === ".") {
      pos += 1;
      while (pos < len && rawJsonText[pos] >= "0" && rawJsonText[pos] <= "9") pos += 1;
    }
    if (rawJsonText[pos] === "e" || rawJsonText[pos] === "E") {
      pos += 1;
      if (rawJsonText[pos] === "+" || rawJsonText[pos] === "-") pos += 1;
      while (pos < len && rawJsonText[pos] >= "0" && rawJsonText[pos] <= "9") pos += 1;
    }
    const token = rawJsonText.slice(start, pos);
    JSON.parse(token);
    return token;
  };

  const parseValue = (): string => {
    skipWs();
    const ch = rawJsonText[pos];
    if (ch === "{") {
      pos += 1;
      skipWs();
      const entries: Array<[string, string]> = [];
      if (rawJsonText[pos] !== "}") {
        while (true) {
          skipWs();
          const keyTok = readStringToken();
          skipWs();
          if (rawJsonText[pos] !== ":") throw new Error(`Expected ':' at offset ${pos}`);
          pos += 1;
          const valStr = parseValue();
          entries.push([keyTok.decoded, `${keyTok.raw}:${valStr}`]);
          skipWs();
          if (rawJsonText[pos] === ",") {
            pos += 1;
            continue;
          }
          if (rawJsonText[pos] === "}") break;
          throw new Error(`Expected ',' or '}' at offset ${pos}`);
        }
      }
      pos += 1;
      entries.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
      return `{${entries.map((e) => e[1]).join(",")}}`;
    }
    if (ch === "[") {
      pos += 1;
      skipWs();
      const items: string[] = [];
      if (rawJsonText[pos] !== "]") {
        while (true) {
          items.push(parseValue());
          skipWs();
          if (rawJsonText[pos] === ",") {
            pos += 1;
            continue;
          }
          if (rawJsonText[pos] === "]") break;
          throw new Error(`Expected ',' or ']' at offset ${pos}`);
        }
      }
      pos += 1;
      return `[${items.join(",")}]`;
    }
    if (ch === '"') return readStringToken().raw;
    if (ch === "t" && rawJsonText.startsWith("true", pos)) {
      pos += 4;
      return "true";
    }
    if (ch === "f" && rawJsonText.startsWith("false", pos)) {
      pos += 5;
      return "false";
    }
    if (ch === "n" && rawJsonText.startsWith("null", pos)) {
      pos += 4;
      return "null";
    }
    return readNumberToken();
  };

  const out = parseValue();
  skipWs();
  if (pos !== len) throw new Error(`Trailing JSON tokens at offset ${pos}`);
  return out;
}

/** Hash raw JSON document text preserving Python float lexemes (`0.0`, `1.0`). */
export function hashRawJsonDocument(rawDocJson: string): string {
  return sha256Hex(canonicalJsonPreservingTokens(rawDocJson));
}

/** Extract the raw JSON slice for a top-level object property (e.g. `"doc"`). */
export function extractRawFieldJson(rawObjectJson: string, fieldName: string): string | null {
  let pos = 0;
  const len = rawObjectJson.length;
  const skipWs = () => {
    while (pos < len) {
      const ch = rawObjectJson.charCodeAt(pos);
      if (ch === 32 || ch === 9 || ch === 10 || ch === 13) pos += 1;
      else break;
    }
  };
  const scanString = (): string => {
    const start = pos;
    pos += 1;
    while (pos < len) {
      const ch = rawObjectJson[pos];
      if (ch === "\\") {
        pos += 2;
        continue;
      }
      if (ch === '"') {
        pos += 1;
        return JSON.parse(rawObjectJson.slice(start, pos)) as string;
      }
      pos += 1;
    }
    throw new Error("Unterminated string");
  };
  const scanBalanced = (): string => {
    skipWs();
    const start = pos;
    const ch = rawObjectJson[pos];
    if (ch === '"') {
      scanString();
      return rawObjectJson.slice(start, pos);
    }
    if (ch === "{" || ch === "[") {
      const stack: string[] = [ch];
      pos += 1;
      while (pos < len && stack.length > 0) {
        const c = rawObjectJson[pos];
        if (c === '"') {
          scanString();
          continue;
        }
        if (c === "{" || c === "[") stack.push(c);
        else if (c === "}" || c === "]") stack.pop();
        pos += 1;
      }
      return rawObjectJson.slice(start, pos);
    }
    while (pos < len && !",}] \t\n\r".includes(rawObjectJson[pos])) pos += 1;
    return rawObjectJson.slice(start, pos);
  };

  skipWs();
  if (rawObjectJson[pos] !== "{") return null;
  pos += 1;
  while (pos < len) {
    skipWs();
    if (rawObjectJson[pos] === "}") return null;
    if (rawObjectJson[pos] !== '"') return null;
    const key = scanString();
    skipWs();
    if (rawObjectJson[pos] !== ":") return null;
    pos += 1;
    const rawVal = scanBalanced();
    if (key === fieldName) return rawVal;
    skipWs();
    if (rawObjectJson[pos] === ",") {
      pos += 1;
      continue;
    }
    return null;
  }
  return null;
}

function round6(val: number): number {
  return Math.round(val * 1_000_000) / 1_000_000;
}

function exactRect(rect: NormalizedRectTuple): NormalizedRectTuple {
  return [rect[0], rect[1], rect[2], rect[3]];
}

function roundRect(rect: NormalizedRectTuple): NormalizedRectTuple {
  return [round6(rect[0]), round6(rect[1]), round6(rect[2]), round6(rect[3])];
}

export function buildMeasurementSidecar(
  props: RelatiVEditProps,
  options?: { documentHash?: string },
): MeasurementSidecar {
  const { doc, styleId, layers, studioLayers, brollUrls, brollCutaways, matteUrls } = props;
  const width = Math.max(2, Math.round(doc.size?.[0] || STAGE_W));
  const height = Math.max(2, Math.round(doc.size?.[1] || STAGE_H));
  const fps = Math.max(1, Math.min(120, Number(doc.fps || 30)));
  const frameCount = Math.max(1, secondsToFrame(doc.duration || 0, fps));
  const safeArea = platformSafeAreaRect(width, height);
  const graphics = documentGraphics(doc);
  const eff = effectiveStudioLayers(doc, layers, studioLayers);
  const effectiveStyleId =
    styleId || (doc.meta?.style_overrides?.style as string | undefined) || doc.style || "hormozi";

  const overlayBoxes: Record<string, NormalizedRectTuple> = {};
  const backdropBoxes: Record<string, BackdropMeasurement> = {};
  const fallbackReasons: FallbackRecord[] = [];

  const cues = eff.graphics ? resolvedCues(doc, (cue, reason) => {
    fallbackReasons.push({id: cue.id, reason, frames: [
      Number.isFinite(cue.t0) ? secondsToFrame(cue.t0, fps) : 0,
      Number.isFinite(cue.t1) ? secondsToFrame(cue.t1, fps) : frameCount,
    ]});
  }) : [];
  for (const {id, box} of cues) overlayBoxes[id] = [box.x, box.y, box.w, box.h];

  // Captions
  if (eff.captions) {
    (doc.captions || []).forEach((caption, index) => {
      const midT = (caption.t0 + caption.t1) / 2;
      const sample = activeFaceSample(doc, midT);
      const style = captionStyleFor(caption, effectiveStyleId);
      const box = computeCaptionBox(caption, style, width, height, {
        mouthBox: sample?.mouth_box ?? null,
      });
      overlayBoxes[`captions[${index}]`] = exactRect(box.normalized);
    });
  }

  // Legacy hero text items
  if (eff.hero) {
    (doc.hero_text || []).forEach((hero, index) => {
      if (hero.enabled === false) return;
      const fontSize = heroFontSizePx(hero.word, hero.width_pct ?? 90, 360, width);
      const estW = Math.min(0.92, (Array.from(hero.word).length * fontSize * 0.62) / width);
      const estH = Math.min(0.4, (fontSize * 0.95) / height);
      const cx = (hero.x_pct ?? 50) / 100;
      const cy = (hero.y_pct ?? 35) / 100;
      const x = Math.max(0, Math.min(1 - estW, cx - estW / 2));
      const y = Math.max(0, Math.min(1 - estH, cy - estH / 2));
      overlayBoxes[`hero_text[${index}]`] = roundRect([x, y, estW, estH]);
    });
  }

  // Overlay & backdrop graphics
  const matteCoverageByIndex = (doc.matte_ranges || []).map(() => new Set<string>());
  for (const graphic of graphics) {
    if (graphic.enabled === false) continue;
    const f0 =
      typeof graphic.start_frame === "number"
        ? graphic.start_frame
        : Math.max(0, secondsToFrame(graphic.t0, fps));
    const f1 =
      typeof graphic.end_frame === "number"
        ? graphic.end_frame
        : Math.min(frameCount, secondsToFrame(graphic.t1, fps));

    if (graphic.kind === "overlay") {
      if (!eff.graphics) continue;
      const spec = graphicById(graphic.spec_id);
      if (!spec) {
        fallbackReasons.push({
          id: graphic.id,
          reason: "unknown_graphic_spec",
          frames: [f0, f1],
        });
        continue;
      }
      const midT = (graphic.t0 + graphic.t1) / 2;
      const sample = activeFaceSample(doc, midT);
      const placed = resolveOverlayPlacement(
        graphic,
        width,
        height,
        sample?.face_box ?? null,
        sample?.mouth_box ?? null,
      );
      if (!placed) {
        fallbackReasons.push({
          id: graphic.id,
          reason: "overlay_placement_rejected",
          frames: [f0, f1],
        });
        continue;
      }
      overlayBoxes[graphic.id] = exactRect([
        placed.box.x,
        placed.box.y,
        placed.box.w,
        placed.box.h,
      ]);
    } else if (graphic.kind === "backdrop") {
      if (!eff.backdrops) continue;
      const spec = backdropById(graphic.spec_id);
      if (!spec) {
        fallbackReasons.push({
          id: graphic.id,
          reason: "unknown_backdrop_spec",
          frames: [f0, f1],
        });
        continue;
      }
      const covering = matteCoveringRanges(doc, graphic.t0, graphic.t1);
      const urlsOk = covering.every((m) => Boolean(resolveMatteUrl(m, matteUrls)));
      const covered = Boolean(resolveBackdropGate(graphic, doc, matteUrls));
      if (!covered) {
        fallbackReasons.push({
          id: graphic.id,
          reason: !covering.length ? "backdrop_missing_whole_span_matte"
            : !urlsOk ? "matte_url_missing" : "backdrop_safety_gate",
          frames: [f0, f1],
        });
      } else {
        for (const matte of covering) {
          const idx = (doc.matte_ranges || []).indexOf(matte);
          if (idx >= 0) matteCoverageByIndex[idx].add(graphic.id);
        }
      }
      const copyZones: Record<string, NormalizedRectTuple> = {};
      for (const zone of spec.copyZones) {
        copyZones[zone.id] = roundRect([zone.rect.x, zone.rect.y, zone.rect.w, zone.rect.h]);
      }
      backdropBoxes[graphic.id] = {
        box: [0, 0, 1, 1],
        copy_zones: copyZones,
        matte_covered: covered,
        edge_contrast_min: spec.edgeContrastMin,
      };
    }
  }

  // B-roll missing-asset fallback checks
  const cutaways = eff.layout && eff.broll ? resolveCutaways(doc, brollCutaways) : [];
  for (const cutaway of cutaways) {
    const hasUrl = Boolean(brollUrls?.[cutaway.src] || brollUrls?.[cutaway.id || ""]);
    if (!hasUrl) {
      fallbackReasons.push({
        id: cutaway.id || cutaway.src,
        reason: "missing_asset_fallback_speaker",
        frames: [secondsToFrame(cutaway.t0, fps), secondsToFrame(cutaway.t1, fps)],
      });
    }
  }

  const faceBoxes = (doc.face_tracks || []).map((sample) => ({
    track_id: sample.track_id,
    t0: round6(sample.t0),
    t1: round6(sample.t1),
    face_box: roundRect(sample.face_box),
    ...(sample.mouth_box ? { mouth_box: roundRect(sample.mouth_box) } : {}),
  }));

  const matteBoundaries: MatteBoundaryMeasurement[] = (doc.matte_ranges || []).map((matte, idx) => ({
    t0: round6(matte.t0),
    t1: round6(matte.t1),
    enabled: Boolean(matte.enabled),
    accepted: matte.qc?.accepted === true,
    covered_backdrop_ids: Array.from(matteCoverageByIndex[idx]).sort(),
  }));

  // Sample keyframe snapshots at scene boundaries, anchor reveals, and midpoint.
  const keyFrames = new Set<number>([0, Math.max(0, frameCount - 1)]);
  for (const scene of doc.scenes || []) {
    keyFrames.add(Math.max(0, Math.min(frameCount - 1, scene.frames[0])));
    keyFrames.add(Math.max(0, Math.min(frameCount - 1, Math.max(scene.frames[0], scene.frames[1] - 1))));
  }
  for (const graphic of graphics) {
    for (const anchor of graphic.anchors || []) {
      keyFrames.add(Math.max(0, Math.min(frameCount - 1, anchor.frame)));
    }
  }
  for (const cue of cues) {
    for (const t of [cue.t0, (cue.t0 + cue.t1) / 2, cue.t1 - 1 / fps, ...(cue.reveals || []).map(r => r.t)]) {
      if (Number.isFinite(t)) keyFrames.add(Math.max(0, Math.min(frameCount - 1, Math.ceil(t * fps))));
    }
  }
  const sortedFrames = Array.from(keyFrames).sort((a, b) => a - b);

  const keyframeMeasurements: KeyframeMeasurement[] = sortedFrames.map((f) => {
    const t = f / fps;
    const scene = resolveSceneAtFrame(doc.scenes || [], f);
    const activeOverlays: Record<string, NormalizedRectTuple> = {};
    const activeBackdrops: string[] = [];
    for (const cue of cues) {
      if (cue.t0 <= t && t < cue.t1) activeOverlays[cue.id] = overlayBoxes[cue.id];
    }

    for (const graphic of graphics) {
      if (graphic.enabled === false) continue;
      if (t < graphic.t0 - 1e-4 || t >= graphic.t1 - 1e-4) continue;
      if (graphic.kind === "overlay" && overlayBoxes[graphic.id]) {
        activeOverlays[graphic.id] = overlayBoxes[graphic.id];
      } else if (graphic.kind === "backdrop" && backdropBoxes[graphic.id]?.matte_covered) {
        activeBackdrops.push(graphic.id);
      }
    }

    const activeCutaway = cutaways.find(
      (c) => t >= c.t0 - 1e-4 && t < c.t1 - 1e-4 && Boolean(brollUrls?.[c.src] || brollUrls?.[c.id || ""]),
    );

    const captionCount = eff.captions
      ? (doc.captions || []).filter((c) => t >= c.t0 - 0.001 && t < c.t1).length
      : 0;

    return {
      frame: f,
      t: round6(t),
      scene_id: scene?.id ?? null,
      active_overlays: activeOverlays,
      active_backdrops: activeBackdrops.sort(),
      active_cutaway_id: activeCutaway ? activeCutaway.id || activeCutaway.src : null,
      caption_count: captionCount,
    };
  });

  return {
    schema_version: 1,
    document_hash: options?.documentHash || hashEditDocument(doc),
    canvas: [width, height],
    fps,
    frame_count: frameCount,
    safe_area: {
      x: round6(safeArea.x),
      y: round6(safeArea.y),
      w: round6(safeArea.w),
      h: round6(safeArea.h),
    },
    overlay_boxes: overlayBoxes,
    backdrop_boxes: backdropBoxes,
    face_boxes: faceBoxes,
    matte_boundaries: matteBoundaries,
    fallback_reasons: fallbackReasons,
    keyframe_measurements: keyframeMeasurements,
  };
}
