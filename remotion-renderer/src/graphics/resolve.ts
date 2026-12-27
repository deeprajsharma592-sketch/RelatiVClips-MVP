/**
 * Motion system — deterministic placement and picking.
 *
 * Two jobs, both pure:
 *
 * 1. `validatePlacement` decides whether a catalog spec may sit where it wants
 *    to sit, in the shot we actually have. The charter's hard QC gate ("no
 *    caption or graphic overlapping the mouth box") lives here, so a caller
 *    cannot render first and discover the overlap later.
 * 2. `pickGraphic` chooses one spec from the closed catalog for an intent. It
 *    is seeded, so the same document hash always yields the same graphic, and
 *    it returns `null` rather than improvising when nothing fits.
 *
 * Nothing here reads the clock, uses `Math.random`, or touches the network.
 */

import { graphicsForIntent } from "./catalog";
import type {
  Anchor,
  CanvasRect,
  GraphicContext,
  GraphicIntent,
  GraphicPick,
  GraphicSpec,
  PlacementAttempt,
  PlacementReason,
  PlacementVerdict,
} from "./types";

const EPS = 1e-6;

/**
 * Where the mouth sits inside a tracked face box, as fractions of the face.
 * Conservative on purpose: jaw clearance matters more than a few extra pixels
 * of usable space. Callers with landmark data can pass an explicit `mouthBox`.
 */
export const MOUTH_BOX_RATIO = {
  x0: 0.27,
  y0: 0.6,
  x1: 0.73,
  y1: 0.84,
} as const;

/** Derive the mouth box from a face box. */
export function mouthBoxForFace(faceBox: CanvasRect): CanvasRect {
  return {
    x: faceBox.x + faceBox.w * MOUTH_BOX_RATIO.x0,
    y: faceBox.y + faceBox.h * MOUTH_BOX_RATIO.y0,
    w: faceBox.w * (MOUTH_BOX_RATIO.x1 - MOUTH_BOX_RATIO.x0),
    h: faceBox.h * (MOUTH_BOX_RATIO.y1 - MOUTH_BOX_RATIO.y0),
  };
}

/** Grow a box by an absolute amount in canvas units on every side. */
export function inflateRect(rect: CanvasRect, by: number): CanvasRect {
  return {
    x: rect.x - by,
    y: rect.y - by,
    w: rect.w + by * 2,
    h: rect.h + by * 2,
  };
}

/** True when two boxes share any interior area (touching edges do not count). */
export function rectsOverlap(a: CanvasRect, b: CanvasRect): boolean {
  return (
    a.x < b.x + b.w - EPS &&
    b.x < a.x + a.w - EPS &&
    a.y < b.y + b.h - EPS &&
    b.y < a.y + a.h - EPS
  );
}

/** True when `inner` sits inside `outer` (shared edges allowed). */
export function rectContains(outer: CanvasRect, inner: CanvasRect): boolean {
  return (
    inner.x >= outer.x - EPS &&
    inner.y >= outer.y - EPS &&
    inner.x + inner.w <= outer.x + outer.w + EPS &&
    inner.y + inner.h <= outer.y + outer.h + EPS
  );
}

/**
 * The box a spec would draw at `anchor`. This is the single geometry formula
 * the renderer and the gate share — no second implementation to drift.
 */
export function placementBox(
  spec: GraphicSpec,
  anchor: Anchor,
  safeArea: CanvasRect,
): CanvasRect {
  const { align, heightPct, maxWidthPct, edgeInsetPct } = spec.placement;
  const inset = (edgeInsetPct / 100) * safeArea.h;
  const h = (heightPct / 100) * safeArea.h;
  const w = Math.min((maxWidthPct / 100) * safeArea.w, safeArea.w);

  let x: number;
  if (align === "left") x = safeArea.x;
  else if (align === "right") x = safeArea.x + safeArea.w - w;
  else x = safeArea.x + (safeArea.w - w) / 2;

  let y: number;
  if (anchor === "top") y = safeArea.y + inset;
  else if (anchor === "bottom") y = safeArea.y + safeArea.h - inset - h;
  else y = safeArea.y + (safeArea.h - h) / 2;

  return { x, y, w, h };
}

export interface PlacementOptions {
  /**
   * Explicit mouth box. Omitted derives it from `faceBox`; `null` states that
   * no mouth is in frame (the gate is then vacuous, the safe area is not).
   */
  mouthBox?: CanvasRect | null;
}

function resolveMouthBox(
  faceBox: CanvasRect | null,
  options: PlacementOptions | undefined,
): CanvasRect | null {
  if (options && options.mouthBox !== undefined) return options.mouthBox;
  if (!faceBox) return null;
  return mouthBoxForFace(faceBox);
}

/**
 * Can `spec` be placed in this shot? Tries `placement.anchor` first, then each
 * `placement.alternates` entry in order, and returns the first band that clears
 * the safe area and the mouth box.
 *
 * A rejected verdict reports the *primary* anchor's reason (plus every attempt)
 * so the correction ledger records what the designer's intent hit, not just
 * where the fallback chain ended.
 */
export function validatePlacement(
  spec: GraphicSpec,
  faceBox: CanvasRect | null,
  safeArea: CanvasRect,
  options?: PlacementOptions,
): PlacementVerdict {
  const mouthBox = resolveMouthBox(faceBox, options);
  const clearance = spec.placement.faceClearancePct / 100;
  const paddedMouth = mouthBox ? inflateRect(mouthBox, clearance) : null;
  const anchors: Anchor[] = [spec.placement.anchor, ...spec.placement.alternates];

  const attempts: PlacementAttempt[] = [];
  const degenerate = !(safeArea.w > EPS) || !(safeArea.h > EPS);

  for (const anchor of anchors) {
    const box = placementBox(spec, anchor, safeArea);

    let reason: PlacementReason | null = null;
    if (degenerate) {
      reason = "degenerate_safe_area";
    } else if (!rectContains(safeArea, box)) {
      reason = "outside_safe_area";
    } else if (paddedMouth && rectsOverlap(paddedMouth, box)) {
      reason = "overlaps_mouth_box";
    }

    attempts.push({ anchor, ok: reason === null, reason, box });
    if (reason === null) {
      return {
        ok: true,
        reason: null,
        anchor,
        box,
        mouthBox,
        attempts,
      };
    }
  }

  return {
    ok: false,
    reason: attempts[0]?.reason ?? "outside_safe_area",
    anchor: null,
    box: null,
    mouthBox,
    attempts,
  };
}

// --------------------------------------------------------------------------- //
// Seeded picking
// --------------------------------------------------------------------------- //

/** FNV-1a, 32-bit. Deterministic across platforms and Node versions. */
function hashString(value: string): number {
  let hash = 0x811c9dc5;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

/** Code-point length, so an emoji costs one character, not two. */
function charCount(value: string): number {
  return Array.from(value).length;
}

function textRejection(spec: GraphicSpec, text: readonly string[]): string | null {
  const requiredSlots = spec.slots.filter((slot) => slot.required);
  if (text.length < requiredSlots.length) {
    // Positional fill: the caller must offer at least one string per required slot.
    return "missing_text";
  }
  const limit = Math.min(text.length, spec.slots.length);
  for (let index = 0; index < limit; index += 1) {
    const slot = spec.slots[index];
    const value = text[index];
    if (value === undefined) continue;
    if (charCount(value) > slot.maxChars) return "text_overflow";
  }
  return null;
}

/**
 * Why `spec` cannot serve this context, or `null` when it can. Kept separate so
 * `pickGraphicDetailed` and any caller share one eligibility rule.
 */
export function rejectReason(
  spec: GraphicSpec,
  context: GraphicContext,
): string | null {
  if (context.allowIds && !context.allowIds.includes(spec.id)) return "not_allowed";
  if (context.excludeIds && context.excludeIds.includes(spec.id)) return "excluded";

  if (typeof context.durationSec === "number") {
    const { minSec, maxSec } = spec.durationSec;
    const duration = context.durationSec;
    if (!Number.isFinite(duration)) return "duration_invalid";
    if (duration < minSec - EPS || duration > maxSec + EPS) return "duration_out_of_range";
  }

  if (context.text) {
    const textProblem = textRejection(spec, context.text);
    if (textProblem) return textProblem;
  }

  const verdict = validatePlacement(spec, context.faceBox ?? null, context.safeArea, {
    mouthBox: context.mouthBox,
  });
  if (!verdict.ok) return verdict.reason ?? "placement_rejected";

  return null;
}

/**
 * Pick one graphic for `intent`, or `null` when the catalog has nothing that
 * fits this shot. Same context + same seed always returns the same spec.
 *
 * The seeded tiebreak only orders *eligible* candidates, so a seed can change
 * which valid graphic wins but can never smuggle in an invalid placement.
 */
export function pickGraphicDetailed(
  intent: GraphicIntent,
  context: GraphicContext,
  seed = 0,
): GraphicPick {
  const rejected: { id: string; reason: string }[] = [];
  const eligible: GraphicSpec[] = [];

  for (const spec of graphicsForIntent(intent)) {
    const reason = rejectReason(spec, context);
    if (reason) rejected.push({ id: spec.id, reason });
    else eligible.push(spec);
  }

  if (eligible.length === 0) return { spec: null, rejected };

  const ranked = eligible
    .map((spec) => ({ spec, key: hashString(`${seed}|${intent}|${spec.id}`) }))
    .sort((a, b) => {
      if (a.key !== b.key) return a.key - b.key;
      return a.spec.id < b.spec.id ? -1 : a.spec.id > b.spec.id ? 1 : 0;
    });

  return { spec: ranked[0].spec, rejected };
}

/** `pickGraphicDetailed` without the audit trail. */
export function pickGraphic(
  intent: GraphicIntent,
  context: GraphicContext,
  seed = 0,
): GraphicSpec | null {
  return pickGraphicDetailed(intent, context, seed).spec;
}
