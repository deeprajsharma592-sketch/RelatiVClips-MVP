/**
 * Motion system — the closed BACKDROP catalog (charter §3.1, layer law).
 *
 * A backdrop is *not* an overlay. It renders above the source and **below the
 * person cutout**, so the tracked subject is composited back on top of it. That
 * buys the product's differentiator — graphics between the person and the
 * background — and it changes the law that governs it:
 *
 * | Class    | Renders                        | Needs matte | Mouth-box rule          |
 * |----------|--------------------------------|-------------|-------------------------|
 * | backdrop | above source, below cutout     | yes         | exempt (matte restores) |
 * | overlay  | above person, below captions   | no          | hard fail               |
 *
 * Consequences encoded here as data, not prose:
 * - `requiresMatte` is literal `true`: no accepted matte range, no backdrop.
 *   A plate over an uncut face is the one failure mode this class cannot have.
 * - The mouth-box exemption is not free: a backdrop must instead clear
 *   `edgeContrastMin` against the matte boundary (`checkEdgeContrast`), so the
 *   silhouette stays readable instead of dissolving into the plate.
 * - Copy (a word, a chapter title) is authored as explicit rects in negative
 *   space. `headZone.box` is the region the head owns; nothing is ever drawn in
 *   it. Static plates also cap `patternCyclesBehindHead`, because a high
 *   frequency pattern behind a face reads as moiré, not design.
 * - No full-bleed white: `MAX_PLATE_LUMA` is below pure paper.
 *
 * Same rules as `catalog.ts`: pure deterministic data, brand *roles* never raw
 * hex, no React, no rendering, no I/O, no clock, no randomness.
 */

import {
  DURATION_CLASSES,
  GRAPHIC_ID_PATTERN,
  GRAPHIC_INTENTS,
  graphicById,
} from "./catalog";
import { rectContains, rectsOverlap } from "./resolve";
import type {
  Anchor,
  CanvasRect,
  DurationClass,
  DurationRange,
  GraphicIntent,
  HAlign,
  MotionEasing,
  MotionInName,
  MotionOutName,
  MotionSpec,
  StaggerPer,
  TextSlot,
  ToneToken,
} from "./types";

// --------------------------------------------------------------------------- //
// Constants
// --------------------------------------------------------------------------- //

/** The discriminant that keeps the two classes from being confused. */
export const BACKDROP_KIND = "backdrop" as const;

/**
 * Platform safe area a copy zone is authored against, matching the 9:16 frame
 * the overlay catalog is tested with: 6% side margin, 10% top/bottom UI room.
 */
export const BACKDROP_NOMINAL_SAFE_AREA: CanvasRect = {
  x: 0.06,
  y: 0.1,
  w: 0.88,
  h: 0.8,
};

/** Lightest a plate may go. Pure paper (~0.94) is already too bright to hold. */
export const MAX_PLATE_LUMA = 0.92;

/** Widest luminance band a *static* plate may declare under the head. */
export const MAX_STATIC_HEAD_ZONE_RANGE = 0.5;

/** Soft marks only behind a head. Three cycles across 1080px is ~360px a mark. */
export const MAX_PATTERN_CYCLES_BEHIND_HEAD = 3;

const MIN_EDGE_CONTRAST = 0.05;
const MAX_EDGE_CONTRAST = 0.6;
const EPS = 1e-6;

// --------------------------------------------------------------------------- //
// Types
// --------------------------------------------------------------------------- //

/** Relative luminance band (0..1), not a colour and not a hex value. */
export interface LumaBand {
  min: number;
  max: number;
}

/** The region the tracked head owns on the plate. */
export interface HeadZoneSpec {
  /** Normalised canvas rect, union of the tracked head across the beat. */
  box: CanvasRect;
  /** Relative luminance the plate must stay inside under the head. */
  luma: LumaBand;
  /** Ceiling for the plate anywhere in the head zone; guards full-bleed white. */
  maxPlateLuma: number;
  /** Literal `true`: no copy and no texture detail is drawn inside `box`. */
  copyExclusion: true;
}

/** Where a backdrop is allowed to put copy: authored negative space. */
export interface CopyZone {
  /** Matches the `TextSlot.id` it carries. */
  id: string;
  /** Normalised canvas rect. Must clear `headZone.box` and the safe area. */
  rect: CanvasRect;
  anchor: Anchor;
  align: HAlign;
  /** `display` is the plate's one huge word; `supporting` is label copy. */
  role: "display" | "supporting";
}

/** What the plate is made of. A recipe name, never generated code. */
export type PlateFill =
  | "paper_ink_gradient"
  | "accent_gradient"
  | "repeated_mark"
  | "type"
  | "chapter_band"
  | "source_filter";

/** How the plate is built from brand roles and the source frame. */
export interface PlateRecipe {
  fill: PlateFill;
  /** Brand roles only. `toneHex` materialises them at render time. */
  tones: readonly ToneToken[];
  /** 0..1: how much of the source stays visible *through* the plate. */
  sourceOpacity: number;
  /** 0..1: dimming applied to the source before the plate draws. */
  dim: number;
  /** 0..1: desaturation applied to the source before the plate draws. */
  desaturate: number;
  vignette: "none" | "head_anchor" | "corners";
  /** Peak cycles across the canvas behind the head; 0 means a flat field. */
  patternCyclesBehindHead: number;
}

/**
 * One entry of the closed backdrop catalog. Deliberately `GraphicSpec`-shaped
 * (same intents, durations, slots and motion vocabulary) so the picker and the
 * correction ledger can treat both classes alike, with a `kind` discriminant
 * and a plate contract that only backdrops have.
 */
export interface BackdropSpec {
  kind: typeof BACKDROP_KIND;
  /** Stable id; also the `SceneNode.id` of the plate's root node. */
  id: string;
  label: string;
  intent: GraphicIntent;
  alsoIntents?: readonly GraphicIntent[];
  durationClass: DurationClass;
  durationSec: DurationRange;
  slots: readonly TextSlot[];
  /** Literal `true`: §3.1 — no accepted matte range, no backdrop. */
  requiresMatte: true;
  headZone: HeadZoneSpec;
  copyZones: readonly CopyZone[];
  plate: PlateRecipe;
  motion: MotionSpec;
  /** Minimum |plate − matte boundary| luma separation, 0..1. */
  edgeContrastMin: number;
  /** Why this plate exists, in one line, for pickers and the ledger. */
  note: string;
}

/** Why a boundary check failed. */
export type EdgeContrastReason =
  | "luma_invalid"
  | "plate_too_bright"
  | "plate_outside_head_zone_band"
  | "edge_contrast_low";

export interface EdgeContrastVerdict {
  ok: boolean;
  reason: EdgeContrastReason | null;
  /** Measured separation, `null` when an input was unusable. */
  delta: number | null;
}

/** Why a copy placement was refused. */
export type BackdropCopyReason = "copy_overlaps_face" | "copy_outside_safe_area";

export interface BackdropCopyVerdict {
  ok: boolean;
  reason: BackdropCopyReason | null;
  /** Offending zone ids, in spec order. */
  blocked: readonly string[];
}

// --------------------------------------------------------------------------- //
// Closed sets, exhaustively checked against the shared types
// --------------------------------------------------------------------------- //

// `satisfies Record<...>` means adding a name to the union in `types.ts` breaks
// this file at compile time, so these tables cannot silently drift.
const MOTION_IN_NAMES = {
  fade_in: true,
  swipe_up: true,
  swipe_down: true,
  swipe_left: true,
  swipe_right: true,
  pop: true,
  bounce_scale: true,
  blur_scale: true,
  slam_scale: true,
  count_up: true,
  type_on: true,
  wipe_reveal: true,
} satisfies Record<MotionInName, true>;

const MOTION_OUT_NAMES = {
  fade_out: true,
  blur_out: true,
  swipe_up: true,
  swipe_down: true,
  swipe_left: true,
  swipe_right: true,
  scale_out: true,
  wipe_out: true,
  hold: true,
} satisfies Record<MotionOutName, true>;

const EASING_NAMES = {
  linear: true,
  ease_in: true,
  ease_out: true,
  ease_in_out: true,
  hold: true,
} satisfies Record<MotionEasing, true>;

const STAGGER_NAMES = {
  none: true,
  line: true,
  item: true,
  char: true,
} satisfies Record<StaggerPer, true>;

const TONE_NAMES = {
  ink: true,
  paper: true,
  paper_alt: true,
  accent: true,
} satisfies Record<ToneToken, true>;

const ANCHOR_NAMES: Record<Anchor, true> = { top: true, center: true, bottom: true };
const ALIGN_NAMES: Record<HAlign, true> = { left: true, center: true, right: true };
const PLATE_FILLS: Record<PlateFill, true> = {
  paper_ink_gradient: true,
  accent_gradient: true,
  repeated_mark: true,
  type: true,
  chapter_band: true,
  source_filter: true,
};
const VIGNETTES: Record<PlateRecipe["vignette"], true> = {
  none: true,
  head_anchor: true,
  corners: true,
};
const SLOT_KINDS: Record<TextSlot["kind"], true> = {
  text: true,
  numeric: true,
  asset: true,
};

function isKeyOf<T extends string>(table: Record<T, true>, value: unknown): value is T {
  return typeof value === "string" && Object.hasOwn(table, value);
}

// --------------------------------------------------------------------------- //
// The catalog
// --------------------------------------------------------------------------- //

export const BACKDROPS: readonly BackdropSpec[] = [
  {
    kind: "backdrop",
    id: "bd_brand_wash",
    label: "Brand wash",
    intent: "hook",
    alsoIntents: ["end_card", "logo_sting"],
    durationClass: "sustained",
    durationSec: { minSec: 5.0, maxSec: 90.0 },
    slots: [],
    requiresMatte: true,
    headZone: {
      box: { x: 0.1, y: 0.14, w: 0.8, h: 0.58 },
      luma: { min: 0.74, max: 0.86 },
      maxPlateLuma: 0.9,
      copyExclusion: true,
    },
    copyZones: [],
    plate: {
      fill: "paper_ink_gradient",
      tones: ["paper", "ink"],
      sourceOpacity: 1,
      dim: 0,
      desaturate: 0,
      vignette: "corners",
      patternCyclesBehindHead: 0,
    },
    motion: {
      in: { anim: "fade_in", durationMs: 420, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 320, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 420,
    },
    edgeContrastMin: 0.16,
    note: "Paper ground with an ink foot. The upper third stays flat and slightly warm so a face separates from it without a halo.",
  },
  {
    kind: "backdrop",
    id: "bd_gradient_field",
    label: "Gradient field",
    intent: "stat",
    alsoIntents: ["progress"],
    durationClass: "sustained",
    durationSec: { minSec: 4.0, maxSec: 90.0 },
    slots: [],
    requiresMatte: true,
    headZone: {
      box: { x: 0.12, y: 0.16, w: 0.76, h: 0.56 },
      luma: { min: 0.1, max: 0.34 },
      maxPlateLuma: 0.38,
      copyExclusion: true,
    },
    copyZones: [],
    plate: {
      fill: "accent_gradient",
      tones: ["accent", "ink"],
      sourceOpacity: 1,
      dim: 0,
      desaturate: 0,
      vignette: "head_anchor",
      patternCyclesBehindHead: 0,
    },
    motion: {
      in: { anim: "fade_in", durationMs: 500, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 360, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 500,
    },
    edgeContrastMin: 0.22,
    note: "Accent swell anchoring to the head: the vignette darkens exactly where the face sits so the cutout edge reads against a lit rim.",
  },
  {
    kind: "backdrop",
    id: "bd_pattern_field",
    label: "Pattern field",
    intent: "list",
    alsoIntents: ["quote"],
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 7.0 },
    slots: [],
    requiresMatte: true,
    headZone: {
      box: { x: 0.12, y: 0.14, w: 0.76, h: 0.56 },
      luma: { min: 0.44, max: 0.7 },
      maxPlateLuma: 0.74,
      copyExclusion: true,
    },
    copyZones: [],
    plate: {
      fill: "repeated_mark",
      tones: ["paper_alt", "ink"],
      sourceOpacity: 1,
      dim: 0,
      desaturate: 0,
      vignette: "none",
      patternCyclesBehindHead: 2,
    },
    motion: {
      in: { anim: "wipe_reveal", durationMs: 480, easing: "ease_in_out" },
      out: { anim: "wipe_out", durationMs: 360, easing: "ease_in_out" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 480,
    },
    edgeContrastMin: 0.18,
    note: "Two big soft marks per canvas width. Deliberately under the three-cycle cap: anything tighter beats against skin texture and reads as moiré.",
  },
  {
    kind: "backdrop",
    id: "bd_word_behind",
    label: "Word behind",
    intent: "quote",
    alsoIntents: ["hook", "end_card"],
    durationClass: "short",
    durationSec: { minSec: 2.4, maxSec: 4.0 },
    slots: [
      {
        id: "word",
        kind: "text",
        required: true,
        maxChars: 18,
        maxLines: 1,
        placeholder: "DISTRIBUTION",
      },
    ],
    requiresMatte: true,
    headZone: {
      box: { x: 0.2, y: 0.1, w: 0.6, h: 0.5 },
      luma: { min: 0.06, max: 0.22 },
      maxPlateLuma: 0.26,
      copyExclusion: true,
    },
    copyZones: [
      {
        id: "word",
        rect: { x: 0.06, y: 0.62, w: 0.88, h: 0.24 },
        anchor: "bottom",
        align: "center",
        role: "display",
      },
    ],
    plate: {
      fill: "type",
      tones: ["ink"],
      sourceOpacity: 1,
      dim: 0,
      desaturate: 0,
      vignette: "none",
      patternCyclesBehindHead: 0,
    },
    motion: {
      in: { anim: "type_on", durationMs: 520, easing: "ease_out" },
      out: { anim: "swipe_up", durationMs: 400, easing: "ease_in" },
      staggerMs: 90,
      staggerPer: "char",
      maxInMs: 700,
    },
    edgeContrastMin: 0.26,
    note: "One huge word in the bottom negative space. The plate is near-ink so the word can be paper and the cutout edge is guaranteed to clear contrast.",
  },
  {
    kind: "backdrop",
    id: "bd_chapter_plate",
    label: "Chapter plate",
    intent: "chapter",
    alsoIntents: ["transition"],
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 6.0 },
    slots: [
      {
        id: "number",
        kind: "numeric",
        required: true,
        maxChars: 3,
        maxLines: 1,
        placeholder: "02",
      },
      {
        id: "title",
        kind: "text",
        required: true,
        maxChars: 28,
        maxLines: 2,
        placeholder: "the pricing mistake",
      },
    ],
    requiresMatte: true,
    headZone: {
      box: { x: 0.14, y: 0.1, w: 0.72, h: 0.5 },
      luma: { min: 0.05, max: 0.18 },
      maxPlateLuma: 0.22,
      copyExclusion: true,
    },
    copyZones: [
      {
        id: "number",
        rect: { x: 0.06, y: 0.66, w: 0.22, h: 0.1 },
        anchor: "bottom",
        align: "left",
        role: "supporting",
      },
      {
        id: "title",
        rect: { x: 0.06, y: 0.77, w: 0.76, h: 0.12 },
        anchor: "bottom",
        align: "left",
        role: "supporting",
      },
    ],
    plate: {
      fill: "chapter_band",
      tones: ["ink", "accent"],
      sourceOpacity: 1,
      dim: 0,
      desaturate: 0,
      vignette: "corners",
      patternCyclesBehindHead: 0,
    },
    motion: {
      in: { anim: "wipe_reveal", durationMs: 360, easing: "ease_in_out" },
      out: { anim: "wipe_out", durationMs: 300, easing: "ease_in_out" },
      staggerMs: 60,
      staggerPer: "line",
      maxInMs: 420,
    },
    edgeContrastMin: 0.24,
    note: "Full-bleed low-luminance plate for chapter breaks. Number and title live in the bottom band, never behind the head box.",
  },
  {
    kind: "backdrop",
    id: "bd_focus_dim",
    label: "Focus dim",
    intent: "callout",
    alsoIntents: ["lower_third", "name_tag"],
    durationClass: "sustained",
    durationSec: { minSec: 6.0, maxSec: 90.0 },
    slots: [],
    requiresMatte: true,
    headZone: {
      box: { x: 0.1, y: 0.12, w: 0.8, h: 0.62 },
      luma: { min: 0.0, max: 0.55 },
      maxPlateLuma: 0.55,
      copyExclusion: true,
    },
    copyZones: [],
    plate: {
      fill: "source_filter",
      tones: ["ink"],
      sourceOpacity: 1,
      dim: 0.55,
      desaturate: 0.9,
      vignette: "head_anchor",
      patternCyclesBehindHead: 0,
    },
    motion: {
      in: { anim: "fade_in", durationMs: 600, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 420, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 600,
    },
    edgeContrastMin: 0.1,
    note: "The source itself, dimmed and desaturated below the cutout. Cheapest way to separate a speaker on any footage; needs the tightest luminance band of the six.",
  },
];

// --------------------------------------------------------------------------- //
// Lookup
// --------------------------------------------------------------------------- //

/** Backdrops that may serve `intent`, in catalog order (deterministic). */
export function backdropsForIntent(intent: GraphicIntent): readonly BackdropSpec[] {
  return BACKDROPS.filter(
    (spec) =>
      spec.intent === intent ||
      (spec.alsoIntents ?? []).some((served) => served === intent),
  );
}

export function backdropById(id: string): BackdropSpec | null {
  return BACKDROPS.find((spec) => spec.id === id) ?? null;
}

// --------------------------------------------------------------------------- //
// Boundary check (§3.1 replaces the mouth-box gate for this class)
// --------------------------------------------------------------------------- //

/**
 * Can this plate hold the matte boundary? Backdrops are exempt from the
 * mouth-box rule because the cutout restores the face, so this is the check
 * that replaces it: `plateLuma` (the plate's luminance where the silhouette
 * edge lands) must differ from `matteBoundaryLuma` (the subject's luminance at
 * that same edge) by at least `edgeContrastMin`.
 *
 * Checks run in a fixed order so the reported reason is the actionable one:
 * unusable input, then glare, then the head-zone band, then separation.
 */
export function checkEdgeContrast(
  spec: BackdropSpec,
  matteBoundaryLuma: number,
  plateLuma: number,
): EdgeContrastVerdict {
  if (
    !Number.isFinite(matteBoundaryLuma) ||
    !Number.isFinite(plateLuma) ||
    matteBoundaryLuma < 0 ||
    matteBoundaryLuma > 1 ||
    plateLuma < 0 ||
    plateLuma > 1
  ) {
    return { ok: false, reason: "luma_invalid", delta: null };
  }

  const delta = Math.abs(plateLuma - matteBoundaryLuma);

  if (plateLuma > spec.headZone.maxPlateLuma + EPS) {
    return { ok: false, reason: "plate_too_bright", delta };
  }
  if (
    plateLuma < spec.headZone.luma.min - EPS ||
    plateLuma > spec.headZone.luma.max + EPS
  ) {
    return { ok: false, reason: "plate_outside_head_zone_band", delta };
  }
  if (delta + EPS < spec.edgeContrastMin) {
    return { ok: false, reason: "edge_contrast_low", delta };
  }

  return { ok: true, reason: null, delta };
}

/**
 * Can this plate put its copy where it wants to, given the *tracked* face? The
 * authored rects already clear the nominal head box; a real framing can still
 * land on them, in which case the caller degrades to overlay-only rather than
 * printing type through a cheek.
 *
 * `faceBox: null` means no face was tracked, so there is nothing to collide
 * with — the matte requirement is a separate gate, not this one.
 */
export function validateBackdropCopy(
  spec: BackdropSpec,
  faceBox: CanvasRect | null,
  safeArea: CanvasRect = BACKDROP_NOMINAL_SAFE_AREA,
): BackdropCopyVerdict {
  const blocked: string[] = [];

  for (const zone of spec.copyZones) {
    if (!rectContains(safeArea, zone.rect)) {
      blocked.push(zone.id);
      continue;
    }
    if (faceBox && rectsOverlap(faceBox, zone.rect)) blocked.push(zone.id);
  }

  if (blocked.length === 0) return { ok: true, reason: null, blocked };

  // Safe-area breaches are a designer bug and are reported first; a face
  // collision is the ordinary, expected degradation.
  const outside = spec.copyZones.some(
    (zone) => blocked.includes(zone.id) && !rectContains(safeArea, zone.rect),
  );
  return {
    ok: false,
    reason: outside ? "copy_outside_safe_area" : "copy_overlaps_face",
    blocked,
  };
}

/** Every authored copy rect, in spec order. */
export function copyZoneBoxes(spec: BackdropSpec): readonly CanvasRect[] {
  return spec.copyZones.map((zone) => zone.rect);
}

// --------------------------------------------------------------------------- //
// Runtime validation
// --------------------------------------------------------------------------- //
//
// Same contract as `validateGraphicSpec`: never throws at import, returns a
// problem list. `backdropCatalogIssues()` is what the snapshot script and the
// tests call.

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isNonNegativeInt(value: unknown): value is number {
  return isFiniteNumber(value) && Number.isInteger(value) && value >= 0;
}

function rectProblems(value: unknown, name: string): string[] {
  if (!isPlainObject(value)) return [`${name} must be an object`];
  const problems: string[] = [];
  for (const key of ["x", "y", "w", "h"] as const) {
    if (!isFiniteNumber(value[key])) problems.push(`${name}.${key} must be a number`);
  }
  const w = value["w"];
  const h = value["h"];
  if (isFiniteNumber(w) && (w <= 0 || w > 1)) problems.push(`${name}.w must be in (0, 1]`);
  if (isFiniteNumber(h) && (h <= 0 || h > 1)) problems.push(`${name}.h must be in (0, 1]`);
  const x = value["x"];
  const y = value["y"];
  if (isFiniteNumber(x) && (x < 0 || x > 1)) problems.push(`${name}.x must be in [0, 1]`);
  if (isFiniteNumber(y) && (y < 0 || y > 1)) problems.push(`${name}.y must be in [0, 1]`);
  if (
    isFiniteNumber(x) &&
    isFiniteNumber(y) &&
    isFiniteNumber(w) &&
    isFiniteNumber(h) &&
    (x + w > 1 + EPS || y + h > 1 + EPS)
  ) {
    problems.push(`${name} must stay on the canvas`);
  }
  return problems;
}

function motionProblems(motion: unknown, durationSec: unknown): string[] {
  if (!isPlainObject(motion)) return ["motion must be an object"];
  const problems: string[] = [];
  const mIn = motion["in"];
  const mOut = motion["out"];

  if (!isPlainObject(mIn)) {
    problems.push("motion.in must be an object");
  } else {
    if (!isKeyOf(MOTION_IN_NAMES, mIn["anim"])) {
      problems.push("motion.in.anim must be a known entrance");
    }
    const dur = mIn["durationMs"];
    if (!isFiniteNumber(dur) || dur < 60 || dur > 900) {
      problems.push("motion.in.durationMs must be in [60, 900]");
    }
    if (!isKeyOf(EASING_NAMES, mIn["easing"])) {
      problems.push("motion.in.easing must be a known easing");
    }
  }

  if (!isPlainObject(mOut)) {
    problems.push("motion.out must be an object");
  } else {
    if (!isKeyOf(MOTION_OUT_NAMES, mOut["anim"])) {
      problems.push("motion.out.anim must be a known exit");
    }
    const dur = mOut["durationMs"];
    if (!isFiniteNumber(dur) || dur < 0 || dur > 600) {
      problems.push("motion.out.durationMs must be in [0, 600]");
    }
    if (!isKeyOf(EASING_NAMES, mOut["easing"])) {
      problems.push("motion.out.easing must be a known easing");
    }
  }

  const staggerMs = motion["staggerMs"];
  if (!isFiniteNumber(staggerMs) || staggerMs < 0 || staggerMs > 300) {
    problems.push("motion.staggerMs must be in [0, 300]");
  }
  const staggerPer = motion["staggerPer"];
  if (!isKeyOf(STAGGER_NAMES, staggerPer)) {
    problems.push("motion.staggerPer must be none, line, item or char");
  } else if (staggerPer === "none" && isFiniteNumber(staggerMs) && staggerMs !== 0) {
    problems.push("motion.staggerMs must be 0 when staggerPer is none");
  }

  const maxInMs = motion["maxInMs"];
  if (!isFiniteNumber(maxInMs) || maxInMs <= 0) {
    problems.push("motion.maxInMs must be > 0");
  }
  if (isPlainObject(mIn) && isFiniteNumber(maxInMs)) {
    const dur = mIn["durationMs"];
    if (isFiniteNumber(dur) && maxInMs < dur) {
      problems.push("motion.maxInMs must be >= motion.in.durationMs");
    }
    const outDur = isPlainObject(mOut) ? mOut["durationMs"] : undefined;
    if (
      isFiniteNumber(outDur) &&
      isPlainObject(durationSec) &&
      isFiniteNumber(durationSec["minSec"]) &&
      maxInMs + outDur > (durationSec["minSec"] as number) * 1000
    ) {
      problems.push("entrance plus exit must fit inside durationSec.minSec");
    }
  }

  return problems;
}

/** Problems with one spec; empty array means it is a valid `BackdropSpec`. */
export function validateBackdropSpec(value: unknown): string[] {
  if (!isPlainObject(value)) return ["spec is not an object"];
  const problems: string[] = [];
  const push = (message: string) => problems.push(message);

  if (value["kind"] !== BACKDROP_KIND) {
    push(`kind must be literally "${BACKDROP_KIND}"`);
  }

  const id = value["id"];
  if (typeof id !== "string" || !GRAPHIC_ID_PATTERN.test(id)) {
    push("id must be a non-empty string matching the scene-node id grammar");
  }
  if (typeof value["label"] !== "string" || value["label"].trim() === "") {
    push("label must be a non-empty string");
  }
  if (typeof value["note"] !== "string" || value["note"].trim() === "") {
    push("note must be a non-empty string");
  }

  const intent = value["intent"];
  if (typeof intent !== "string" || !(GRAPHIC_INTENTS as readonly string[]).includes(intent)) {
    push("intent must be one of GRAPHIC_INTENTS");
  }
  const alsoIntents = value["alsoIntents"];
  if (alsoIntents !== undefined) {
    if (!Array.isArray(alsoIntents) || alsoIntents.length === 0) {
      push("alsoIntents must be a non-empty array when present");
    } else {
      for (const served of alsoIntents) {
        if (
          typeof served !== "string" ||
          !(GRAPHIC_INTENTS as readonly string[]).includes(served)
        ) {
          push("alsoIntents entries must be one of GRAPHIC_INTENTS");
        } else if (served === intent) {
          push("alsoIntents must not repeat the primary intent");
        }
      }
      if (new Set(alsoIntents).size !== alsoIntents.length) {
        push("alsoIntents must not contain duplicates");
      }
    }
  }

  // Duration: a backdrop may narrow its class envelope, never leave it.
  const durationClass = value["durationClass"];
  const durationSec = value["durationSec"];
  if (typeof durationClass !== "string" || !(durationClass in DURATION_CLASSES)) {
    push("durationClass must be one of DURATION_CLASSES");
  }
  if (!isPlainObject(durationSec)) {
    push("durationSec must be an object");
  } else {
    const minSec = durationSec["minSec"];
    const maxSec = durationSec["maxSec"];
    if (!isFiniteNumber(minSec) || minSec <= 0) push("durationSec.minSec must be > 0");
    if (!isFiniteNumber(maxSec)) push("durationSec.maxSec must be a number");
    if (isFiniteNumber(minSec) && isFiniteNumber(maxSec) && maxSec < minSec) {
      push("durationSec.maxSec must be >= minSec");
    }
    if (typeof durationClass === "string" && durationClass in DURATION_CLASSES) {
      const envelope = DURATION_CLASSES[durationClass as DurationClass];
      if (isFiniteNumber(minSec) && minSec < envelope.minSec - EPS) {
        push(`durationSec.minSec is below the ${durationClass} envelope`);
      }
      if (isFiniteNumber(maxSec) && maxSec > envelope.maxSec + EPS) {
        push(`durationSec.maxSec is above the ${durationClass} envelope`);
      }
    }
  }

  // The matte requirement is the class's defining law.
  if (value["requiresMatte"] !== true) {
    push("requiresMatte must be literally true: no accepted matte, no backdrop");
  }

  // Head zone: the region no copy and no high-frequency detail may enter.
  const headZone = value["headZone"];
  if (!isPlainObject(headZone)) {
    push("headZone must be an object");
  } else {
    problems.push(...rectProblems(headZone["box"], "headZone.box"));
    if (headZone["copyExclusion"] !== true) {
      push("headZone.copyExclusion must be literally true");
    }

    const luma = headZone["luma"];
    if (!isPlainObject(luma)) {
      push("headZone.luma must be an object");
    } else {
      const min = luma["min"];
      const max = luma["max"];
      if (!isFiniteNumber(min) || min < 0 || min > 1) {
        push("headZone.luma.min must be in [0, 1]");
      }
      if (!isFiniteNumber(max) || max < 0 || max > 1) {
        push("headZone.luma.max must be in [0, 1]");
      }
      if (isFiniteNumber(min) && isFiniteNumber(max) && max < min) {
        push("headZone.luma.max must be >= min");
      }
    }

    const ceiling = headZone["maxPlateLuma"];
    if (!isFiniteNumber(ceiling) || ceiling <= 0 || ceiling > MAX_PLATE_LUMA) {
      push(`headZone.maxPlateLuma must be in (0, ${MAX_PLATE_LUMA}]`);
    }
    if (
      isPlainObject(luma) &&
      isFiniteNumber(luma["max"]) &&
      isFiniteNumber(ceiling) &&
      (luma["max"] as number) > (ceiling as number) + EPS
    ) {
      push("headZone.luma.max must not exceed headZone.maxPlateLuma");
    }
  }

  // Plate recipe: brand roles only, no full-bleed white, low frequency behind
  // the head.
  const plate = value["plate"];
  const staticPlate =
    isPlainObject(plate) && plate["fill"] !== "source_filter";
  if (!isPlainObject(plate)) {
    push("plate must be an object");
  } else {
    if (!isKeyOf(PLATE_FILLS, plate["fill"])) {
      push("plate.fill must be a known plate recipe");
    }
    const tones = plate["tones"];
    if (!Array.isArray(tones) || tones.length === 0) {
      push("plate.tones must be a non-empty array of brand tone tokens");
    } else {
      for (const tone of tones) {
        if (!isKeyOf(TONE_NAMES, tone)) push("plate.tones entries must be brand tones");
      }
    }
    for (const key of ["sourceOpacity", "dim", "desaturate"] as const) {
      const amount = plate[key];
      if (!isFiniteNumber(amount) || amount < 0 || amount > 1) {
        push(`plate.${key} must be in [0, 1]`);
      }
    }
    if (!isKeyOf(VIGNETTES, plate["vignette"])) {
      push("plate.vignette must be none, head_anchor or corners");
    }
    const cycles = plate["patternCyclesBehindHead"];
    if (!isNonNegativeInt(cycles)) {
      push("plate.patternCyclesBehindHead must be a non-negative integer");
    } else if (cycles > MAX_PATTERN_CYCLES_BEHIND_HEAD) {
      push(
        `plate.patternCyclesBehindHead must be <= ${MAX_PATTERN_CYCLES_BEHIND_HEAD}: no high-frequency pattern behind a face`,
      );
    }
  }

  // A static plate must hold a narrow band under the head; a source filter
  // inherits the footage, so it declares the *post-filter* envelope instead.
  if (staticPlate && isPlainObject(headZone) && isPlainObject(headZone["luma"])) {
    const band = headZone["luma"];
    const min = band["min"];
    const max = band["max"];
    if (
      isFiniteNumber(min) &&
      isFiniteNumber(max) &&
      max - min > MAX_STATIC_HEAD_ZONE_RANGE + EPS
    ) {
      push(
        `static headZone.luma band must be <= ${MAX_STATIC_HEAD_ZONE_RANGE} wide so the head sits on low contrast`,
      );
    }
  }

  // Slots and copy zones are a bijection: every slot has exactly one authored
  // place to live, and no plate promises space it does not declare.
  const slots = value["slots"];
  const slotIds: string[] = [];
  if (!Array.isArray(slots)) {
    push("slots must be an array");
  } else {
    for (const slot of slots) {
      if (!isPlainObject(slot)) {
        push("every slot must be an object");
        continue;
      }
      const slotId = slot["id"];
      if (typeof slotId !== "string" || !GRAPHIC_ID_PATTERN.test(slotId)) {
        push("slot.id must match the id grammar");
      } else if (slotIds.includes(slotId)) {
        push(`duplicate slot id "${slotId}"`);
      } else {
        slotIds.push(slotId);
      }
      if (!isKeyOf(SLOT_KINDS, slot["kind"])) {
        push("slot.kind must be text, numeric or asset");
      }
      if (typeof slot["required"] !== "boolean") push("slot.required must be boolean");
      if (!isNonNegativeInt(slot["maxChars"])) {
        push("slot.maxChars must be a non-negative integer");
      }
      if (!isNonNegativeInt(slot["maxLines"]) || (slot["maxLines"] as number) < 1) {
        push("slot.maxLines must be an integer >= 1");
      }
      if (typeof slot["placeholder"] !== "string") {
        push("slot.placeholder must be a string");
      }
    }
  }

  const copyZones = value["copyZones"];
  const zoneIds: string[] = [];
  if (!Array.isArray(copyZones)) {
    push("copyZones must be an array");
  } else {
    for (const zone of copyZones) {
      if (!isPlainObject(zone)) {
        push("every copy zone must be an object");
        continue;
      }
      const zoneId = zone["id"];
      if (typeof zoneId !== "string" || !GRAPHIC_ID_PATTERN.test(zoneId)) {
        push("copyZones.id must match the id grammar");
      } else if (zoneIds.includes(zoneId)) {
        push(`duplicate copy zone id "${zoneId}"`);
      } else {
        zoneIds.push(zoneId);
      }
      if (!isKeyOf(ANCHOR_NAMES, zone["anchor"])) {
        push("copyZones.anchor must be top, center or bottom");
      }
      if (!isKeyOf(ALIGN_NAMES, zone["align"])) {
        push("copyZones.align must be left, center or right");
      }
      if (zone["role"] !== "display" && zone["role"] !== "supporting") {
        push("copyZones.role must be display or supporting");
      }

      const rect = zone["rect"];
      problems.push(...rectProblems(rect, "copyZones.rect"));
      if (isPlainObject(rect) && rectContains(BACKDROP_NOMINAL_SAFE_AREA, rect as unknown as CanvasRect) === false) {
        push("copyZones.rect must stay inside the nominal safe area");
      }
      // The law this class exists to keep: nothing drawn behind the head.
      if (
        isPlainObject(rect) &&
        isPlainObject(headZone) &&
        isPlainObject(headZone["box"]) &&
        rectsOverlap(headZone["box"] as unknown as CanvasRect, rect as unknown as CanvasRect)
      ) {
        push("copyZones.rect must not intersect headZone.box");
      }
    }

    // Authored zones must not fight each other for the same pixels.
    for (let a = 0; a < copyZones.length; a += 1) {
      for (let b = a + 1; b < copyZones.length; b += 1) {
        const left = copyZones[a];
        const right = copyZones[b];
        if (!isPlainObject(left) || !isPlainObject(right)) continue;
        if (!isPlainObject(left["rect"]) || !isPlainObject(right["rect"])) continue;
        if (
          rectsOverlap(
            left["rect"] as unknown as CanvasRect,
            right["rect"] as unknown as CanvasRect,
          )
        ) {
          push("copyZones must not overlap each other");
        }
      }
    }
  }

  if (slotIds.length !== zoneIds.length) {
    push("every slot needs exactly one copy zone (slots and copyZones must match)");
  }
  for (const slotId of slotIds) {
    if (!zoneIds.includes(slotId)) push(`slot "${slotId}" has no copy zone`);
  }
  for (const zoneId of zoneIds) {
    if (!slotIds.includes(zoneId)) push(`copy zone "${zoneId}" has no slot`);
  }

  // Boundary check threshold.
  const edgeContrastMin = value["edgeContrastMin"];
  if (
    !isFiniteNumber(edgeContrastMin) ||
    edgeContrastMin < MIN_EDGE_CONTRAST ||
    edgeContrastMin > MAX_EDGE_CONTRAST
  ) {
    push(`edgeContrastMin must be in [${MIN_EDGE_CONTRAST}, ${MAX_EDGE_CONTRAST}]`);
  }

  problems.push(...motionProblems(value["motion"], durationSec));

  return problems;
}

/**
 * All backdrop-catalog problems: per-spec shape, duplicate ids, and collisions
 * with the overlay catalog (one id namespace, two classes).
 */
export function backdropCatalogIssues(): string[] {
  const issues: string[] = [];
  const seen = new Map<string, number>();

  for (const spec of BACKDROPS as readonly unknown[]) {
    const specId =
      isPlainObject(spec) && typeof spec["id"] === "string" ? spec["id"] : "<unknown>";
    for (const problem of validateBackdropSpec(spec)) {
      issues.push(`${specId}: ${problem}`);
    }
    if (isPlainObject(spec) && typeof spec["id"] === "string") {
      seen.set(spec["id"], (seen.get(spec["id"]) ?? 0) + 1);
      if (graphicById(spec["id"])) {
        issues.push(`${specId}: id collides with an overlay spec`);
      }
    }
  }

  for (const [specId, count] of seen) {
    if (count > 1) issues.push(`${specId}: duplicate id (${count} specs)`);
  }

  return issues;
}
