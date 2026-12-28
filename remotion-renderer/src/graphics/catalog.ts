/**
 * Motion system — the closed graphics catalog (charter section 3).
 *
 * Twelve designer-authored graphics for talking-head edits, expressed as data.
 * The model is only ever allowed to *choose* one of these ids and fill its
 * declared text slots; it may not author geometry, motion or new graphics.
 * Open-ended generated graphics are how this product turns into slop.
 *
 * Rules encoded here rather than in prose:
 * - `durationClass` owns the duration envelope (`DURATION_CLASSES`); a spec may
 *   narrow it but never leave it.
 * - `placement.avoidMouthBox` / `respectSafeArea` are literal `true`: the
 *   charter's hard QC gate ("no caption or graphic overlapping the mouth box")
 *   is enforced in `resolve.ts`, not left to a renderer.
 * - Colour is a brand *role*, never raw hex on a spec; `toneHex` is the single
 *   place the palette is materialised.
 *
 * No React, no rendering, no I/O: this file is pure deterministic data.
 */

import type {
  Anchor,
  DurationClass,
  DurationRange,
  FontRole,
  GraphicIntent,
  GraphicSpec,
  HAlign,
  MotionEasing,
  MotionInName,
  MotionOutName,
  SlotKind,
  StaggerPer,
  SurfaceKind,
  TextSlot,
  ToneToken,
} from "./types";

/** The closed intent set. Every intent must be served by at least one graphic. */
export const GRAPHIC_INTENTS: readonly GraphicIntent[] = [
  "hook",
  "stat",
  "quote",
  "list",
  "chapter",
  "callout",
  "lower_third",
  "name_tag",
  "progress",
  "logo_sting",
  "transition",
  "end_card",
];

/** Brand palette (AGENTS.md "Follow the existing UI language"). */
export const GRAPHIC_BRAND = {
  paper: "#FAF8F3",
  paperAlt: "#F6F3EC",
  ink: "#141519",
  accent: "#2546D8",
  /** Every pixel value on a spec is authored at this canvas; scale from here. */
  referenceSize: { width: 1080, height: 1920 },
} as const;

/** Role token -> hex. The only place colour is materialised. */
export function toneHex(tone: ToneToken): string {
  switch (tone) {
    case "ink":
      return GRAPHIC_BRAND.ink;
    case "paper":
      return GRAPHIC_BRAND.paper;
    case "paper_alt":
      return GRAPHIC_BRAND.paperAlt;
    case "accent":
      return GRAPHIC_BRAND.accent;
  }
}

/**
 * Duration envelopes per class. A spec's `durationSec` must sit inside its
 * class, so "make the hook card last 40 seconds" is a data error, not taste.
 */
export const DURATION_CLASSES = {
  flash: { minSec: 0.4, maxSec: 1.6 },
  beat: { minSec: 1.0, maxSec: 2.8 },
  short: { minSec: 2.0, maxSec: 4.0 },
  medium: { minSec: 2.5, maxSec: 7.0 },
  sustained: { minSec: 3.0, maxSec: 90.0 },
} as const satisfies Record<DurationClass, DurationRange>;

const GRAPHIC_INTENT_SET: ReadonlySet<string> = new Set(GRAPHIC_INTENTS);
const DURATION_CLASS_SET: ReadonlySet<string> = new Set(Object.keys(DURATION_CLASSES));
const ANCHOR_SET: ReadonlySet<string> = new Set<Anchor>(["top", "center", "bottom"]);
const ALIGN_SET: ReadonlySet<string> = new Set<HAlign>(["left", "center", "right"]);
const SLOT_KIND_SET: ReadonlySet<string> = new Set<SlotKind>([
  "text",
  "numeric",
  "asset",
]);
const SURFACE_SET: ReadonlySet<string> = new Set<SurfaceKind>([
  "none",
  "panel",
  "pill",
  "bar",
  "band",
]);
const TONE_SET: ReadonlySet<string> = new Set<ToneToken>([
  "ink",
  "paper",
  "paper_alt",
  "accent",
]);
const FONT_ROLE_SET: ReadonlySet<string> = new Set<FontRole>(["display", "ui", "numeric"]);
const EASING_SET: ReadonlySet<string> = new Set<MotionEasing>([
  "linear",
  "ease_in",
  "ease_out",
  "ease_in_out",
  "hold",
]);
const MOTION_IN_SET: ReadonlySet<string> = new Set<MotionInName>([
  "fade_in",
  "swipe_up",
  "swipe_down",
  "swipe_left",
  "swipe_right",
  "pop",
  "bounce_scale",
  "blur_scale",
  "slam_scale",
  "count_up",
  "type_on",
  "wipe_reveal",
]);
const MOTION_OUT_SET: ReadonlySet<string> = new Set<MotionOutName>([
  "fade_out",
  "blur_out",
  "swipe_up",
  "swipe_down",
  "swipe_left",
  "swipe_right",
  "scale_out",
  "wipe_out",
  "hold",
]);
const STAGGER_SET: ReadonlySet<string> = new Set<StaggerPer>([
  "none",
  "line",
  "item",
  "char",
]);
const WEIGHTS: ReadonlySet<number> = new Set([400, 500, 600, 700, 800]);

/** Same id grammar as `SceneNode.id` in `schemas/edit.py`. */
export const GRAPHIC_ID_PATTERN = /^[A-Za-z0-9_.-]+$/;

// --------------------------------------------------------------------------- //
// The catalog
// --------------------------------------------------------------------------- //

export const CATALOG: readonly GraphicSpec[] = [
  {
    id: "gfx_hook_card",
    label: "Hook card",
    intent: "hook",
    durationClass: "beat",
    durationSec: { minSec: 1.2, maxSec: 2.8 },
    slots: [
      {
        id: "kicker",
        kind: "text",
        required: false,
        maxChars: 22,
        maxLines: 1,
        placeholder: "cold open",
      },
      {
        id: "headline",
        kind: "text",
        required: true,
        maxChars: 34,
        maxLines: 2,
        placeholder: "nobody talks about this",
      },
    ],
    placement: {
      anchor: "top",
      alternates: ["center"],
      align: "center",
      heightPct: 20,
      maxWidthPct: 88,
      edgeInsetPct: 4,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper",
      textTone: "ink",
      fontRole: "display",
      fontWeight: 700,
      trackingEm: -0.02,
      lineHeight: 1.05,
      align: "center",
      accentRule: true,
      cornerRadiusPx: 10,
    },
    motion: {
      in: { anim: "slam_scale", durationMs: 280, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 160, easing: "ease_in" },
      staggerMs: 80,
      staggerPer: "line",
      maxInMs: 700,
    },
  },
  {
    id: "gfx_kinetic_stat",
    label: "Kinetic stat",
    intent: "stat",
    durationClass: "short",
    durationSec: { minSec: 2.0, maxSec: 4.0 },
    slots: [
      {
        id: "value",
        kind: "numeric",
        required: true,
        maxChars: 7,
        maxLines: 1,
        placeholder: "92%",
      },
      {
        id: "label",
        kind: "text",
        required: false,
        maxChars: 28,
        maxLines: 2,
        placeholder: "of creators quit in month one",
      },
    ],
    placement: {
      anchor: "bottom",
      alternates: ["center", "top"],
      align: "center",
      heightPct: 18,
      maxWidthPct: 72,
      edgeInsetPct: 6,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "none",
      tone: "accent",
      textTone: "accent",
      fontRole: "numeric",
      fontWeight: 800,
      trackingEm: -0.01,
      lineHeight: 1,
      align: "center",
      accentRule: false,
      cornerRadiusPx: 0,
    },
    motion: {
      in: { anim: "count_up", durationMs: 700, easing: "ease_out" },
      out: { anim: "swipe_down", durationMs: 200, easing: "ease_in" },
      staggerMs: 90,
      staggerPer: "item",
      maxInMs: 1200,
    },
  },
  {
    id: "gfx_quote_card",
    label: "Quote card",
    intent: "quote",
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 6.5 },
    slots: [
      {
        id: "quote",
        kind: "text",
        required: true,
        maxChars: 96,
        maxLines: 3,
        placeholder: "you do not have a distribution problem",
      },
      {
        id: "attribution",
        kind: "text",
        required: false,
        maxChars: 32,
        maxLines: 1,
        placeholder: "— Dana, ep. 12",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["bottom", "top"],
      align: "center",
      heightPct: 30,
      maxWidthPct: 80,
      edgeInsetPct: 0,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper_alt",
      textTone: "ink",
      fontRole: "display",
      fontWeight: 500,
      trackingEm: -0.01,
      lineHeight: 1.2,
      align: "center",
      accentRule: true,
      cornerRadiusPx: 12,
    },
    motion: {
      in: { anim: "blur_scale", durationMs: 320, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 200, easing: "ease_in" },
      staggerMs: 120,
      staggerPer: "line",
      maxInMs: 900,
    },
  },
  {
    id: "gfx_list_reveal",
    label: "List reveal",
    intent: "list",
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 7.0 },
    slots: [
      {
        id: "title",
        kind: "text",
        required: false,
        maxChars: 30,
        maxLines: 1,
        placeholder: "three things",
      },
      {
        id: "item_1",
        kind: "text",
        required: true,
        maxChars: 42,
        maxLines: 1,
        placeholder: "ship the ugly version",
      },
      {
        id: "item_2",
        kind: "text",
        required: true,
        maxChars: 42,
        maxLines: 1,
        placeholder: "cut the second idea",
      },
      {
        id: "item_3",
        kind: "text",
        required: false,
        maxChars: 42,
        maxLines: 1,
        placeholder: "ask for the money",
      },
    ],
    items: { min: 2, max: 3, slotIdPrefix: "item", maxChars: 42 },
    placement: {
      anchor: "center",
      alternates: ["top", "bottom"],
      align: "left",
      heightPct: 42,
      maxWidthPct: 86,
      edgeInsetPct: 0,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1.25,
      align: "left",
      accentRule: true,
      cornerRadiusPx: 10,
    },
    motion: {
      in: { anim: "swipe_left", durationMs: 240, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
      staggerMs: 140,
      staggerPer: "item",
      maxInMs: 900,
    },
  },
  {
    id: "gfx_chapter_card",
    label: "Chapter card",
    intent: "chapter",
    durationClass: "short",
    durationSec: { minSec: 2.0, maxSec: 4.0 },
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
        maxChars: 26,
        maxLines: 2,
        placeholder: "the pricing mistake",
      },
      {
        id: "subtitle",
        kind: "text",
        required: false,
        maxChars: 40,
        maxLines: 2,
        placeholder: "what we changed after launch",
      },
    ],
    placement: {
      anchor: "top",
      alternates: ["center"],
      align: "left",
      heightPct: 16,
      maxWidthPct: 78,
      edgeInsetPct: 4,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "band",
      tone: "accent",
      textTone: "paper",
      fontRole: "display",
      fontWeight: 700,
      trackingEm: 0.02,
      lineHeight: 1.1,
      align: "left",
      accentRule: false,
      cornerRadiusPx: 0,
    },
    motion: {
      in: { anim: "wipe_reveal", durationMs: 300, easing: "ease_in_out" },
      out: { anim: "wipe_out", durationMs: 220, easing: "ease_in_out" },
      staggerMs: 60,
      staggerPer: "line",
      maxInMs: 600,
    },
  },
  {
    id: "gfx_callout_arrow",
    label: "Callout arrow",
    intent: "callout",
    durationClass: "beat",
    durationSec: { minSec: 1.0, maxSec: 2.4 },
    slots: [
      {
        id: "label",
        kind: "text",
        required: true,
        maxChars: 18,
        maxLines: 1,
        placeholder: "this part",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["top", "bottom"],
      align: "right",
      heightPct: 8,
      maxWidthPct: 38,
      edgeInsetPct: 0,
      faceClearancePct: 4,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "none",
      tone: "accent",
      textTone: "accent",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0.01,
      lineHeight: 1,
      align: "right",
      accentRule: false,
      cornerRadiusPx: 4,
    },
    motion: {
      in: { anim: "swipe_right", durationMs: 200, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 120, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 300,
    },
  },
  {
    id: "gfx_lower_third",
    label: "Lower third",
    intent: "lower_third",
    alsoIntents: ["name_tag"],
    durationClass: "sustained",
    durationSec: { minSec: 5.0, maxSec: 12.0 },
    slots: [
      {
        id: "name",
        kind: "text",
        required: true,
        maxChars: 28,
        maxLines: 1,
        placeholder: "Dana Whitfield",
      },
      {
        id: "role",
        kind: "text",
        required: false,
        maxChars: 44,
        maxLines: 1,
        placeholder: "founder, northfield studio",
      },
    ],
    placement: {
      anchor: "bottom",
      alternates: ["top"],
      align: "left",
      heightPct: 13,
      maxWidthPct: 76,
      edgeInsetPct: 3,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "ink",
      textTone: "paper",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1.15,
      align: "left",
      accentRule: true,
      cornerRadiusPx: 6,
    },
    motion: {
      in: { anim: "swipe_up", durationMs: 260, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 200, easing: "ease_in" },
      staggerMs: 60,
      staggerPer: "line",
      maxInMs: 500,
    },
  },
  {
    id: "gfx_name_tag",
    label: "Name tag",
    intent: "name_tag",
    durationClass: "medium",
    durationSec: { minSec: 2.5, maxSec: 6.0 },
    slots: [
      {
        id: "name",
        kind: "text",
        required: true,
        maxChars: 22,
        maxLines: 1,
        placeholder: "Dana",
      },
    ],
    placement: {
      anchor: "bottom",
      alternates: ["top"],
      align: "right",
      heightPct: 7,
      maxWidthPct: 46,
      edgeInsetPct: 4,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "pill",
      tone: "accent",
      textTone: "paper",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1,
      align: "right",
      accentRule: false,
      cornerRadiusPx: 48,
    },
    motion: {
      in: { anim: "pop", durationMs: 200, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 160, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 300,
    },
  },
  {
    id: "gfx_progress_bar",
    label: "Progress bar",
    intent: "progress",
    durationClass: "sustained",
    durationSec: { minSec: 6.0, maxSec: 90.0 },
    slots: [
      {
        id: "label",
        kind: "text",
        required: false,
        maxChars: 18,
        maxLines: 1,
        placeholder: "step 3 of 5",
      },
    ],
    placement: {
      anchor: "bottom",
      alternates: [],
      align: "center",
      heightPct: 2,
      maxWidthPct: 92,
      edgeInsetPct: 4,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "bar",
      tone: "accent",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 500,
      trackingEm: 0,
      lineHeight: 1,
      align: "center",
      accentRule: false,
      cornerRadiusPx: 2,
    },
    motion: {
      in: { anim: "fade_in", durationMs: 240, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 240, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 240,
    },
  },
  {
    id: "gfx_logo_sting",
    label: "Logo sting",
    intent: "logo_sting",
    durationClass: "flash",
    durationSec: { minSec: 0.5, maxSec: 1.2 },
    slots: [
      {
        id: "brand",
        kind: "text",
        required: false,
        maxChars: 16,
        maxLines: 1,
        placeholder: "northfield",
      },
      {
        id: "mark",
        kind: "asset",
        required: false,
        maxChars: 0,
        maxLines: 1,
        placeholder: "brand mark",
      },
    ],
    placement: {
      anchor: "top",
      alternates: ["bottom"],
      align: "right",
      heightPct: 6,
      maxWidthPct: 24,
      edgeInsetPct: 3,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "none",
      tone: "ink",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 700,
      trackingEm: 0,
      lineHeight: 1,
      align: "right",
      accentRule: false,
      cornerRadiusPx: 0,
    },
    motion: {
      in: { anim: "pop", durationMs: 180, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 200, easing: "ease_in" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 200,
    },
  },
  {
    id: "gfx_transition_wipe",
    label: "Transition wipe card",
    intent: "transition",
    durationClass: "flash",
    durationSec: { minSec: 0.6, maxSec: 1.4 },
    slots: [
      {
        id: "title",
        kind: "text",
        required: false,
        maxChars: 24,
        maxLines: 1,
        placeholder: "meanwhile",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["bottom", "top"],
      align: "center",
      heightPct: 18,
      maxWidthPct: 100,
      edgeInsetPct: 0,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "band",
      tone: "ink",
      textTone: "paper",
      fontRole: "display",
      fontWeight: 800,
      trackingEm: 0.02,
      lineHeight: 1,
      align: "center",
      accentRule: true,
      cornerRadiusPx: 0,
    },
    motion: {
      in: { anim: "wipe_reveal", durationMs: 220, easing: "ease_in_out" },
      out: { anim: "wipe_out", durationMs: 200, easing: "ease_in_out" },
      staggerMs: 0,
      staggerPer: "none",
      maxInMs: 240,
    },
  },
  {
    id: "gfx_end_card",
    label: "End card",
    intent: "end_card",
    alsoIntents: ["logo_sting"],
    durationClass: "sustained",
    durationSec: { minSec: 3.0, maxSec: 10.0 },
    slots: [
      {
        id: "title",
        kind: "text",
        required: true,
        maxChars: 30,
        maxLines: 2,
        placeholder: "full episode in the description",
      },
      {
        id: "subtitle",
        kind: "text",
        required: false,
        maxChars: 44,
        maxLines: 2,
        placeholder: "new drops every tuesday",
      },
      {
        id: "cta",
        kind: "text",
        required: false,
        maxChars: 24,
        maxLines: 1,
        placeholder: "follow for part two",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["bottom", "top"],
      align: "center",
      heightPct: 30,
      maxWidthPct: 84,
      edgeInsetPct: 0,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper",
      textTone: "ink",
      fontRole: "display",
      fontWeight: 700,
      trackingEm: -0.01,
      lineHeight: 1.15,
      align: "center",
      accentRule: true,
      cornerRadiusPx: 12,
    },
    motion: {
      in: { anim: "bounce_scale", durationMs: 300, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 220, easing: "ease_in" },
      staggerMs: 90,
      staggerPer: "line",
      maxInMs: 700,
    },
  },
  {
    id: "gfx_two_state_compare",
    label: "Two-state compare",
    intent: "callout",
    alsoIntents: ["stat"],
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 7.0 },
    slots: [
      {
        id: "title",
        kind: "text",
        required: false,
        maxChars: 30,
        maxLines: 1,
        placeholder: "before and after",
      },
      {
        id: "left_label",
        kind: "text",
        required: true,
        maxChars: 18,
        maxLines: 1,
        placeholder: "before",
      },
      {
        id: "left_value",
        kind: "text",
        required: true,
        maxChars: 32,
        maxLines: 2,
        placeholder: "guessing at clips",
      },
      {
        id: "right_label",
        kind: "text",
        required: true,
        maxChars: 18,
        maxLines: 1,
        placeholder: "after",
      },
      {
        id: "right_value",
        kind: "text",
        required: true,
        maxChars: 32,
        maxLines: 2,
        placeholder: "one clear hook",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["bottom", "top"],
      align: "center",
      heightPct: 34,
      maxWidthPct: 88,
      edgeInsetPct: 2,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1.2,
      align: "center",
      accentRule: true,
      cornerRadiusPx: 12,
    },
    motion: {
      in: { anim: "swipe_left", durationMs: 260, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
      staggerMs: 120,
      staggerPer: "item",
      maxInMs: 700,
    },
    treatments: {
      quiet: {
        emphasis: 0.35,
        showDetail: false,
        note: "Fades both states in place, no slide or arrow punch.",
        motion: {
          in: { anim: "fade_in", durationMs: 200, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 160, easing: "ease_in" },
          staggerMs: 0,
          staggerPer: "none",
          maxInMs: 200,
        },
      },
      expressive: {
        emphasis: 1,
        showDetail: true,
        note: "Slides the states in from opposite sides with an accent divider.",
        motion: {
          in: { anim: "swipe_left", durationMs: 260, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
          staggerMs: 120,
          staggerPer: "item",
          maxInMs: 700,
        },
      },
    },
    note: "Opposing before/after panels. The right state can be word-anchored so the contrast lands when it is spoken.",
  },
  {
    id: "gfx_path_steps",
    label: "Path steps",
    intent: "list",
    alsoIntents: ["chapter", "progress"],
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 7.0 },
    slots: [
      {
        id: "title",
        kind: "text",
        required: false,
        maxChars: 28,
        maxLines: 1,
        placeholder: "the path",
      },
      {
        id: "item_1",
        kind: "text",
        required: true,
        maxChars: 36,
        maxLines: 1,
        placeholder: "pick the moment",
      },
      {
        id: "item_2",
        kind: "text",
        required: true,
        maxChars: 36,
        maxLines: 1,
        placeholder: "cut the filler",
      },
      {
        id: "item_3",
        kind: "text",
        required: false,
        maxChars: 36,
        maxLines: 1,
        placeholder: "publish the clip",
      },
      {
        id: "item_4",
        kind: "text",
        required: false,
        maxChars: 36,
        maxLines: 1,
        placeholder: "double down",
      },
    ],
    items: { min: 2, max: 4, slotIdPrefix: "item", maxChars: 36 },
    placement: {
      anchor: "center",
      alternates: ["top", "bottom"],
      align: "left",
      heightPct: 40,
      maxWidthPct: 86,
      edgeInsetPct: 0,
      faceClearancePct: 2,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper_alt",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1.22,
      align: "left",
      accentRule: true,
      cornerRadiusPx: 12,
    },
    motion: {
      in: { anim: "swipe_up", durationMs: 240, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
      staggerMs: 140,
      staggerPer: "item",
      maxInMs: 800,
    },
    treatments: {
      quiet: {
        emphasis: 0.35,
        showDetail: false,
        note: "Steps fade in place on a single steady rail.",
        motion: {
          in: { anim: "fade_in", durationMs: 180, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 160, easing: "ease_in" },
          staggerMs: 0,
          staggerPer: "none",
          maxInMs: 180,
        },
      },
      expressive: {
        emphasis: 1,
        showDetail: true,
        note: "Each node pops and slides up from the rail as its word is spoken.",
        motion: {
          in: { anim: "swipe_up", durationMs: 240, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
          staggerMs: 140,
          staggerPer: "item",
          maxInMs: 800,
        },
      },
    },
    note: "Stepped path with word-anchored reveal states; earlier steps stay visible while the next one lands.",
  },
  {
    id: "gfx_screen_magnifier",
    label: "Screen magnifier",
    intent: "callout",
    alsoIntents: ["stat"],
    durationClass: "medium",
    durationSec: { minSec: 3.0, maxSec: 6.5 },
    slots: [
      {
        id: "label",
        kind: "text",
        required: true,
        maxChars: 26,
        maxLines: 1,
        placeholder: "the publish button",
      },
      {
        id: "detail",
        kind: "text",
        required: false,
        maxChars: 44,
        maxLines: 2,
        placeholder: "stays visible in the corner",
      },
    ],
    placement: {
      anchor: "center",
      alternates: ["top", "bottom"],
      align: "right",
      heightPct: 28,
      maxWidthPct: 62,
      edgeInsetPct: 3,
      faceClearancePct: 3,
      avoidMouthBox: true,
      respectSafeArea: true,
    },
    style: {
      surface: "panel",
      tone: "paper",
      textTone: "ink",
      fontRole: "ui",
      fontWeight: 600,
      trackingEm: 0,
      lineHeight: 1.2,
      align: "left",
      accentRule: true,
      cornerRadiusPx: 14,
    },
    motion: {
      in: { anim: "blur_scale", durationMs: 260, easing: "ease_out" },
      out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
      staggerMs: 90,
      staggerPer: "line",
      maxInMs: 500,
    },
    treatments: {
      quiet: {
        emphasis: 0.35,
        showDetail: false,
        note: "A steady callout frame with no zoom pulse.",
        motion: {
          in: { anim: "fade_in", durationMs: 180, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 160, easing: "ease_in" },
          staggerMs: 0,
          staggerPer: "none",
          maxInMs: 180,
        },
      },
      expressive: {
        emphasis: 1,
        showDetail: true,
        note: "The lens settles in with a short blur-scale and accent ring.",
        motion: {
          in: { anim: "blur_scale", durationMs: 260, easing: "ease_out" },
          out: { anim: "fade_out", durationMs: 180, easing: "ease_in" },
          staggerMs: 90,
          staggerPer: "line",
          maxInMs: 500,
        },
      },
    },
    note: "Callout/zoom frame for a real uploaded screenshot region. Placement is nudged away from the demonstrated control so it never covers the thing it explains.",
  },
];

// --------------------------------------------------------------------------- //
// Candidate lookup
// --------------------------------------------------------------------------- //

/** Specs that may serve `intent`, in catalog order (deterministic). */
export function graphicsForIntent(intent: GraphicIntent): readonly GraphicSpec[] {
  return CATALOG.filter(
    (spec) =>
      spec.intent === intent ||
      (spec.alsoIntents ?? []).some((served) => served === intent),
  );
}

export function graphicById(id: string): GraphicSpec | null {
  return CATALOG.find((spec) => spec.id === id) ?? null;
}

/** Total entrance length including stagger, per the spec's own stagger unit. */
export function motionInMs(spec: GraphicSpec, units = 1): number {
  const steps = Math.max(1, Math.trunc(units));
  if (spec.motion.staggerPer === "none" || spec.motion.staggerMs === 0) {
    return spec.motion.in.durationMs;
  }
  return spec.motion.in.durationMs + spec.motion.staggerMs * (steps - 1);
}

/** Slot ids in draw order, including the item family when present. */
export function slotIds(spec: GraphicSpec): readonly string[] {
  return spec.slots.map((slot) => slot.id);
}

/** Item slots of a repeating graphic, in order. */
export function itemSlots(spec: GraphicSpec): readonly TextSlot[] {
  if (!spec.items) return [];
  const prefix = `${spec.items.slotIdPrefix}_`;
  return spec.slots.filter((slot) => slot.id.startsWith(prefix));
}

// --------------------------------------------------------------------------- //
// Runtime validation
// --------------------------------------------------------------------------- //
//
// Types are erased at runtime, and the catalog is hand-authored data, so the
// shape is checked explicitly. This never throws at import: `catalogIssues()`
// is called by tests and by the placement brain's self-check.

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isNonNegativeInt(value: unknown): value is number {
  return isFiniteNumber(value) && Number.isInteger(value) && value >= 0;
}

/** Problems with one spec; empty array means it is a valid `GraphicSpec`. */
export function validateGraphicSpec(value: unknown): string[] {
  const problems: string[] = [];
  const push = (message: string) => problems.push(message);

  if (!isPlainObject(value)) return ["spec is not an object"];

  const id = value["id"];
  if (typeof id !== "string" || !GRAPHIC_ID_PATTERN.test(id)) {
    push("id must be a non-empty string matching the scene-node id grammar");
  }
  if (typeof value["label"] !== "string" || value["label"].trim() === "") {
    push("label must be a non-empty string");
  }
  const intent = value["intent"];
  if (typeof intent !== "string" || !GRAPHIC_INTENT_SET.has(intent)) {
    push("intent must be one of GRAPHIC_INTENTS");
  }
  const alsoIntents = value["alsoIntents"];
  if (alsoIntents !== undefined) {
    if (!Array.isArray(alsoIntents) || alsoIntents.length === 0) {
      push("alsoIntents must be a non-empty array when present");
    } else {
      for (const served of alsoIntents) {
        if (typeof served !== "string" || !GRAPHIC_INTENT_SET.has(served)) {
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

  const durationClass = value["durationClass"];
  const durationSec = value["durationSec"];
  if (typeof durationClass !== "string" || !DURATION_CLASS_SET.has(durationClass)) {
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
    if (
      typeof durationClass === "string" &&
      DURATION_CLASS_SET.has(durationClass) &&
      isFiniteNumber(minSec) &&
      isFiniteNumber(maxSec)
    ) {
      const envelope =
        DURATION_CLASSES[durationClass as keyof typeof DURATION_CLASSES];
      if (minSec < envelope.minSec - 1e-9)
        push(`durationSec.minSec is below the ${durationClass} envelope`);
      if (maxSec > envelope.maxSec + 1e-9)
        push(`durationSec.maxSec is above the ${durationClass} envelope`);
    }
  }

  const slots = value["slots"];
  if (!Array.isArray(slots) || slots.length === 0) {
    push("slots must be a non-empty array");
  } else {
    const seen = new Set<string>();
    for (const slot of slots) {
      if (!isPlainObject(slot)) {
        push("every slot must be an object");
        continue;
      }
      const slotId = slot["id"];
      if (typeof slotId !== "string" || !GRAPHIC_ID_PATTERN.test(slotId)) {
        push("slot.id must match the id grammar");
      } else if (seen.has(slotId)) {
        push(`duplicate slot id "${slotId}"`);
      } else {
        seen.add(slotId);
      }
      const kind = slot["kind"];
      if (typeof kind !== "string" || !SLOT_KIND_SET.has(kind)) {
        push("slot.kind must be text, numeric or asset");
      }
      if (typeof slot["required"] !== "boolean") push("slot.required must be boolean");
      const maxChars = slot["maxChars"];
      if (!isNonNegativeInt(maxChars)) {
        push("slot.maxChars must be a non-negative integer");
      } else if (kind !== "asset" && maxChars < 1) {
        push("text and numeric slots need maxChars >= 1");
      }
      if (!isNonNegativeInt(slot["maxLines"]) || (slot["maxLines"] as number) < 1) {
        push("slot.maxLines must be an integer >= 1");
      }
      if (typeof slot["placeholder"] !== "string") {
        push("slot.placeholder must be a string");
      }
    }
  }

  const items = value["items"];
  if (items !== undefined) {
    if (!isPlainObject(items)) {
      push("items must be an object when present");
    } else {
      const min = items["min"];
      const max = items["max"];
      const prefix = items["slotIdPrefix"];
      const itemMaxChars = items["maxChars"];
      if (!isNonNegativeInt(min) || min < 1) push("items.min must be an integer >= 1");
      if (!isNonNegativeInt(max)) push("items.max must be an integer");
      if (isFiniteNumber(min) && isFiniteNumber(max) && max < min) {
        push("items.max must be >= items.min");
      }
      if (typeof prefix !== "string" || prefix === "") push("items.slotIdPrefix is required");
      if (!isNonNegativeInt(itemMaxChars) || itemMaxChars < 1) {
        push("items.maxChars must be an integer >= 1");
      }
      if (Array.isArray(slots) && typeof prefix === "string" && prefix !== "") {
        const family = slots.filter(
          (slot) =>
            isPlainObject(slot) &&
            typeof slot["id"] === "string" &&
            (slot["id"] as string).startsWith(`${prefix}_`),
        );
        const requiredFamily = family.filter(
          (slot) => isPlainObject(slot) && slot["required"] === true,
        );
        if (isFiniteNumber(max) && family.length !== max) {
          push("item slot family size must equal items.max");
        }
        if (isFiniteNumber(min) && requiredFamily.length !== min) {
          push("required item slots must equal items.min");
        }
        for (const slot of family) {
          if (isPlainObject(slot) && slot["maxChars"] !== itemMaxChars) {
            push("item slot maxChars must equal items.maxChars");
          }
        }
      }
    }
  }

  const placement = value["placement"];
  if (!isPlainObject(placement)) {
    push("placement must be an object");
  } else {
    const anchor = placement["anchor"];
    if (typeof anchor !== "string" || !ANCHOR_SET.has(anchor)) {
      push("placement.anchor must be top, center or bottom");
    }
    const alternates = placement["alternates"];
    if (!Array.isArray(alternates)) {
      push("placement.alternates must be an array");
    } else {
      const seen = new Set<string>();
      for (const alternate of alternates) {
        if (typeof alternate !== "string" || !ANCHOR_SET.has(alternate)) {
          push("placement.alternates entries must be anchors");
        } else if (alternate === anchor) {
          push("placement.alternates must not repeat the primary anchor");
        } else if (seen.has(alternate)) {
          push("placement.alternates must not contain duplicates");
        } else {
          seen.add(alternate);
        }
      }
    }
    const align = placement["align"];
    if (typeof align !== "string" || !ALIGN_SET.has(align)) {
      push("placement.align must be left, center or right");
    }
    const heightPct = placement["heightPct"];
    if (!isFiniteNumber(heightPct) || heightPct <= 0 || heightPct > 100) {
      push("placement.heightPct must be in (0, 100]");
    }
    const maxWidthPct = placement["maxWidthPct"];
    if (!isFiniteNumber(maxWidthPct) || maxWidthPct <= 0 || maxWidthPct > 100) {
      push("placement.maxWidthPct must be in (0, 100]");
    }
    const edgeInsetPct = placement["edgeInsetPct"];
    if (!isFiniteNumber(edgeInsetPct) || edgeInsetPct < 0 || edgeInsetPct > 50) {
      push("placement.edgeInsetPct must be in [0, 50]");
    }
    const clearance = placement["faceClearancePct"];
    if (!isFiniteNumber(clearance) || clearance < 0 || clearance > 20) {
      push("placement.faceClearancePct must be in [0, 20]");
    }
    if (placement["avoidMouthBox"] !== true) {
      push("placement.avoidMouthBox must be literally true");
    }
    if (placement["respectSafeArea"] !== true) {
      push("placement.respectSafeArea must be literally true");
    }
  }

  const style = value["style"];
  if (!isPlainObject(style)) {
    push("style must be an object");
  } else {
    if (typeof style["surface"] !== "string" || !SURFACE_SET.has(style["surface"])) {
      push("style.surface must be a known surface");
    }
    for (const key of ["tone", "textTone"] as const) {
      if (typeof style[key] !== "string" || !TONE_SET.has(style[key])) {
        push(`style.${key} must be a brand tone token`);
      }
    }
    if (typeof style["fontRole"] !== "string" || !FONT_ROLE_SET.has(style["fontRole"])) {
      push("style.fontRole must be display, ui or numeric");
    }
    if (!WEIGHTS.has(style["fontWeight"] as number)) {
      push("style.fontWeight must be 400, 500, 600, 700 or 800");
    }
    if (typeof style["align"] !== "string" || !ALIGN_SET.has(style["align"])) {
      push("style.align must be left, center or right");
    }
    const tracking = style["trackingEm"];
    if (!isFiniteNumber(tracking) || tracking < -0.1 || tracking > 0.2) {
      push("style.trackingEm must be in [-0.1, 0.2]");
    }
    const lineHeight = style["lineHeight"];
    if (!isFiniteNumber(lineHeight) || lineHeight < 0.9 || lineHeight > 2) {
      push("style.lineHeight must be in [0.9, 2]");
    }
    if (typeof style["accentRule"] !== "boolean") {
      push("style.accentRule must be boolean");
    }
    const radius = style["cornerRadiusPx"];
    if (!isFiniteNumber(radius) || radius < 0 || radius > 400) {
      push("style.cornerRadiusPx must be in [0, 400]");
    }
  }

  const motion = value["motion"];
  if (!isPlainObject(motion)) {
    push("motion must be an object");
  } else {
    const mIn = motion["in"];
    const mOut = motion["out"];
    if (!isPlainObject(mIn)) {
      push("motion.in must be an object");
    } else {
      if (typeof mIn["anim"] !== "string" || !MOTION_IN_SET.has(mIn["anim"])) {
        push("motion.in.anim must be a known entrance");
      }
      const dur = mIn["durationMs"];
      if (!isFiniteNumber(dur) || dur < 60 || dur > 900) {
        push("motion.in.durationMs must be in [60, 900]");
      }
      if (typeof mIn["easing"] !== "string" || !EASING_SET.has(mIn["easing"])) {
        push("motion.in.easing must be a known easing");
      }
    }
    if (!isPlainObject(mOut)) {
      push("motion.out must be an object");
    } else {
      if (typeof mOut["anim"] !== "string" || !MOTION_OUT_SET.has(mOut["anim"])) {
        push("motion.out.anim must be a known exit");
      }
      const dur = mOut["durationMs"];
      if (!isFiniteNumber(dur) || dur < 0 || dur > 600) {
        push("motion.out.durationMs must be in [0, 600]");
      }
      if (typeof mOut["easing"] !== "string" || !EASING_SET.has(mOut["easing"])) {
        push("motion.out.easing must be a known easing");
      }
    }
    const staggerMs = motion["staggerMs"];
    if (!isFiniteNumber(staggerMs) || staggerMs < 0 || staggerMs > 300) {
      push("motion.staggerMs must be in [0, 300]");
    }
    const staggerPer = motion["staggerPer"];
    if (typeof staggerPer !== "string" || !STAGGER_SET.has(staggerPer)) {
      push("motion.staggerPer must be none, line, item or char");
    }
    if (staggerPer === "none" && isFiniteNumber(staggerMs) && staggerMs !== 0) {
      push("motion.staggerMs must be 0 when staggerPer is none");
    }
    const maxInMs = motion["maxInMs"];
    if (!isFiniteNumber(maxInMs) || maxInMs <= 0) {
      push("motion.maxInMs must be > 0");
    }
    if (isPlainObject(mIn) && isFiniteNumber(maxInMs)) {
      const dur = mIn["durationMs"];
      if (isFiniteNumber(dur) && maxInMs < dur) {
        push("motion.maxInMs must be >= motion.in.durationMs");
      }
      const outDur = isPlainObject(mOut) ? mOut["durationMs"] : undefined;
      if (
        isFiniteNumber(outDur) &&
        isPlainObject(durationSec) &&
        isFiniteNumber(durationSec["minSec"]) &&
        maxInMs + outDur > (durationSec["minSec"] as number) * 1000
      ) {
        push("entrance plus exit must fit inside durationSec.minSec");
      }
    }
  }

  return problems;
}

/**
 * All catalog problems: per-spec shape, duplicate ids, and intent coverage.
 * Empty means the catalog is the closed set the motion system promises.
 */
export function catalogIssues(): string[] {
  const issues: string[] = [];
  const seen = new Map<string, number>();

  for (const spec of CATALOG as readonly unknown[]) {
    const specId =
      isPlainObject(spec) && typeof spec["id"] === "string" ? spec["id"] : "<unknown>";
    for (const problem of validateGraphicSpec(spec)) {
      issues.push(`${specId}: ${problem}`);
    }
    if (isPlainObject(spec) && typeof spec["id"] === "string") {
      seen.set(spec["id"], (seen.get(spec["id"]) ?? 0) + 1);
    }
  }

  for (const [specId, count] of seen) {
    if (count > 1) issues.push(`${specId}: duplicate id (${count} specs)`);
  }

  for (const intent of GRAPHIC_INTENTS) {
    if (graphicsForIntent(intent).length === 0) {
      issues.push(`intent "${intent}" has no graphic`);
    }
  }

  return issues;
}
