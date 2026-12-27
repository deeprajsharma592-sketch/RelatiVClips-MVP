import { Easing, interpolate, spring } from "remotion";
import type {
  EditMotionCue,
  EditMotionDesign,
  EditMotionEasing,
} from "../types";
import { clamp, safeNumber, withAlpha } from "./motion-math";

export type EasingTuple = [number, number, number, number];

export const MOTION_FONT_DEFAULTS = {
  display: "Anton",
  text: "Inter",
  display_file: "Anton-Regular.ttf",
  text_file: "Inter-ExtraBold.ttf",
} as const;

export const MOTION_COLOR_DEFAULTS = {
  ink: "#101114",
  paper: "#F7F3EA",
  accent: "#FFD233",
  muted: "#6B6A63",
  surface: "#FFFDF7",
  on_accent: "#101114",
} as const;

export const MOTION_TYPE_DEFAULTS = {
  hero: 196,
  display: 148,
  headline: 92,
  title: 64,
  body: 52,
  caption: 76,
  label: 30,
  overline: 26,
} as const;

export const MOTION_LAYOUT_DEFAULTS = {
  width: 1080,
  height: 1920,
  margin_x: 64,
  safe_top: 120,
  safe_bottom: 250,
  caption_center_y_pct: 78,
  top_lane_y_pct: 9,
  max_line_chars: 24,
} as const;

export const MOTION_EASING_DEFAULTS: Record<string, EasingTuple> = {
  outExpo: [0.16, 1, 0.3, 1],
  outQuint: [0.22, 1, 0.36, 1],
  inOutCubic: [0.65, 0, 0.35, 1],
  inCubic: [0.32, 0, 0.67, 0],
};

export const MOTION_MOTION_DEFAULTS = {
  fast_ms: 160,
  base_ms: 280,
  slow_ms: 420,
  stagger_ms: 85,
  settle_s: 0.55,
  exit_ms: 160,
} as const;

export const MOTION_GRADE_DEFAULTS = {
  brightness: 0.97,
  contrast: 1.16,
  saturate: 1.02,
  vignette: 0.28,
  grain: 0.035,
} as const;

export const MOTION_OPENING_DEFAULTS = {
  flash: true,
  flash_ms: 133,
  zoom_from: 1.15,
  zoom_ms: 520,
} as const;

export const MOTION_AUDIO_DEFAULTS = {
  target_lufs: -14.0,
  true_peak_db: -1.5,
  sfx_palette: ["hit", "whoosh", "pop"],
} as const;

export interface ResolvedMotionDesign {
  version: string;
  template: string;
  variant: string;
  faceless: boolean;
  canvas: string;
  caption: {
    font_size: number;
    y_pct: number;
    max_words: number;
    plate: boolean;
    accent: string;
  };
  fonts: {
    display: string;
    text: string;
    display_file: string;
    text_file: string;
  };
  colors: {
    ink: string;
    paper: string;
    accent: string;
    muted: string;
    surface: string;
    on_accent: string;
  };
  type: {
    hero: number;
    display: number;
    headline: number;
    title: number;
    body: number;
    caption: number;
    label: number;
    overline: number;
  };
  layout: {
    width: number;
    height: number;
    margin_x: number;
    safe_top: number;
    safe_bottom: number;
    caption_center_y_pct: number;
    top_lane_y_pct: number;
    max_line_chars: number;
  };
  motion: {
    easing: Record<string, EasingTuple>;
    fast_ms: number;
    base_ms: number;
    slow_ms: number;
    stagger_ms: number;
    settle_s: number;
    exit_ms: number;
  };
  grade: {
    brightness: number;
    contrast: number;
    saturate: number;
    vignette: number;
    grain: number;
  };
  opening: {
    flash: boolean;
    flash_ms: number;
    zoom_from: number;
    zoom_ms: number;
  };
  audio: {
    target_lufs: number;
    true_peak_db: number;
    sfx_palette: string[];
  };
}

function pickString(raw: unknown, fallback: string): string {
  return typeof raw === "string" && raw.trim() ? raw.trim() : fallback;
}

function pickNumber(raw: unknown, fallback: number, min = -Infinity, max = Infinity): number {
  return clamp(safeNumber(raw, fallback), min, max);
}

function parseEasingTuple(raw: unknown, fallback: EasingTuple): EasingTuple {
  if (!Array.isArray(raw) || raw.length !== 4) return fallback;
  const parsed = raw.map((value) => Number(value));
  if (!parsed.every((value) => Number.isFinite(value))) return fallback;
  return [parsed[0], parsed[1], parsed[2], parsed[3]];
}

export function resolveMotionDesign(design?: EditMotionDesign | null): ResolvedMotionDesign {
  const d = (design || {}) as EditMotionDesign;
  const nested = (
    d.tokens && typeof d.tokens === "object" ? d.tokens : {}
  ) as Record<string, unknown>;
  const mergeObj = (key: string): Record<string, unknown> => ({
    ...((nested[key] && typeof nested[key] === "object" ? nested[key] : {}) as Record<string, unknown>),
    ...(((d as Record<string, unknown>)[key] &&
    typeof (d as Record<string, unknown>)[key] === "object"
      ? (d as Record<string, unknown>)[key]
      : {}) as Record<string, unknown>),
  });
  const fonts = mergeObj("fonts");
  const colors = mergeObj("colors");
  const type = mergeObj("type");
  const layout = mergeObj("layout");
  const motion = mergeObj("motion");
  const easingRaw = (motion.easing || {}) as EditMotionEasing | Record<string, unknown>;
  const grade = mergeObj("grade");
  const opening = mergeObj("opening");
  const audio = mergeObj("audio");
  const captionRaw = mergeObj("caption");

  const easing: Record<string, EasingTuple> = { ...MOTION_EASING_DEFAULTS };
  for (const key of Object.keys(MOTION_EASING_DEFAULTS)) {
    easing[key] = parseEasingTuple(
      (easingRaw as Record<string, unknown>)[key],
      MOTION_EASING_DEFAULTS[key],
    );
  }
  for (const [key, value] of Object.entries(easingRaw as Record<string, unknown>)) {
    if (!(key in easing) && Array.isArray(value)) {
      easing[key] = parseEasingTuple(value, MOTION_EASING_DEFAULTS.outExpo);
    }
  }

  const sfxPaletteRaw = audio.sfx_palette;
  const sfxPalette = Array.isArray(sfxPaletteRaw)
    ? sfxPaletteRaw.map((item) => String(item)).filter(Boolean)
    : [...MOTION_AUDIO_DEFAULTS.sfx_palette];

  const faceless = Boolean(
    (d as Record<string, unknown>).faceless ?? nested.faceless ?? false,
  );
  const canvas = pickString(
    (d as Record<string, unknown>).canvas ?? nested.canvas,
    "auto",
  );
  const captionFont = pickNumber(captionRaw.font_size, MOTION_TYPE_DEFAULTS.caption, 28, 140);

  return {
    version: pickString(d.version ?? nested.version, "relativ-motion-v2"),
    template: pickString(d.template ?? nested.template, "editorial_paper"),
    variant: pickString(d.variant ?? nested.variant, "vivid"),
    faceless,
    canvas,
    caption: {
      font_size: captionFont,
      y_pct: pickNumber(
        captionRaw.y_pct,
        MOTION_LAYOUT_DEFAULTS.caption_center_y_pct,
        30,
        94,
      ),
      max_words: pickNumber(captionRaw.max_words, 4, 1, 6),
      plate: captionRaw.plate === undefined ? true : Boolean(captionRaw.plate),
      accent: pickString(captionRaw.accent, MOTION_COLOR_DEFAULTS.accent),
    },
    fonts: {
      display: pickString(fonts.display, MOTION_FONT_DEFAULTS.display),
      text: pickString(fonts.text, MOTION_FONT_DEFAULTS.text),
      display_file: pickString(fonts.display_file, MOTION_FONT_DEFAULTS.display_file),
      text_file: pickString(fonts.text_file, MOTION_FONT_DEFAULTS.text_file),
    },
    colors: {
      ink: pickString(colors.ink, MOTION_COLOR_DEFAULTS.ink),
      paper: pickString(colors.paper, MOTION_COLOR_DEFAULTS.paper),
      accent: pickString(colors.accent, MOTION_COLOR_DEFAULTS.accent),
      muted: pickString(colors.muted, MOTION_COLOR_DEFAULTS.muted),
      surface: pickString(colors.surface, MOTION_COLOR_DEFAULTS.surface),
      on_accent: pickString(colors.on_accent, MOTION_COLOR_DEFAULTS.on_accent),
    },
    type: {
      hero: pickNumber(type.hero, MOTION_TYPE_DEFAULTS.hero, 60, 320),
      display: pickNumber(type.display, MOTION_TYPE_DEFAULTS.display, 48, 280),
      headline: pickNumber(type.headline, MOTION_TYPE_DEFAULTS.headline, 36, 220),
      title: pickNumber(type.title, MOTION_TYPE_DEFAULTS.title, 28, 180),
      body: pickNumber(type.body, MOTION_TYPE_DEFAULTS.body, 20, 120),
      caption: captionFont,
      label: pickNumber(type.label, MOTION_TYPE_DEFAULTS.label, 14, 80),
      overline: pickNumber(type.overline, MOTION_TYPE_DEFAULTS.overline, 12, 72),
    },
    layout: {
      width: pickNumber(layout.width, MOTION_LAYOUT_DEFAULTS.width, 2, 4096),
      height: pickNumber(layout.height, MOTION_LAYOUT_DEFAULTS.height, 2, 4096),
      margin_x: pickNumber(layout.margin_x, MOTION_LAYOUT_DEFAULTS.margin_x, 0, 400),
      safe_top: pickNumber(layout.safe_top, MOTION_LAYOUT_DEFAULTS.safe_top, 0, 800),
      safe_bottom: pickNumber(layout.safe_bottom, MOTION_LAYOUT_DEFAULTS.safe_bottom, 0, 1000),
      caption_center_y_pct: pickNumber(layout.caption_center_y_pct, MOTION_LAYOUT_DEFAULTS.caption_center_y_pct, 30, 94),
      top_lane_y_pct: pickNumber(layout.top_lane_y_pct, MOTION_LAYOUT_DEFAULTS.top_lane_y_pct, 2, 40),
      max_line_chars: pickNumber(layout.max_line_chars, MOTION_LAYOUT_DEFAULTS.max_line_chars, 8, 60),
    },
    motion: {
      easing,
      fast_ms: pickNumber(motion.fast_ms, MOTION_MOTION_DEFAULTS.fast_ms, 40, 1000),
      base_ms: pickNumber(motion.base_ms, MOTION_MOTION_DEFAULTS.base_ms, 60, 1500),
      slow_ms: pickNumber(motion.slow_ms, MOTION_MOTION_DEFAULTS.slow_ms, 80, 2000),
      stagger_ms: pickNumber(motion.stagger_ms, MOTION_MOTION_DEFAULTS.stagger_ms, 0, 500),
      settle_s: pickNumber(motion.settle_s, MOTION_MOTION_DEFAULTS.settle_s, 0.1, 2.5),
      exit_ms: pickNumber(motion.exit_ms, MOTION_MOTION_DEFAULTS.exit_ms, 40, 800),
    },
    grade: {
      brightness: pickNumber(grade.brightness, MOTION_GRADE_DEFAULTS.brightness, 0.2, 2.5),
      contrast: pickNumber(grade.contrast, MOTION_GRADE_DEFAULTS.contrast, 0.2, 2.5),
      saturate: pickNumber(grade.saturate, MOTION_GRADE_DEFAULTS.saturate, 0, 3),
      vignette: pickNumber(grade.vignette, MOTION_GRADE_DEFAULTS.vignette, 0, 1),
      grain: pickNumber(grade.grain, MOTION_GRADE_DEFAULTS.grain, 0, 0.4),
    },
    opening: {
      flash: opening.flash === undefined ? MOTION_OPENING_DEFAULTS.flash : Boolean(opening.flash),
      flash_ms: pickNumber(opening.flash_ms, MOTION_OPENING_DEFAULTS.flash_ms, 0, 1200),
      zoom_from: pickNumber(opening.zoom_from, MOTION_OPENING_DEFAULTS.zoom_from, 1, 1.6),
      zoom_ms: pickNumber(opening.zoom_ms, MOTION_OPENING_DEFAULTS.zoom_ms, 0, 3000),
    },
    audio: {
      target_lufs: pickNumber(audio.target_lufs, MOTION_AUDIO_DEFAULTS.target_lufs, -40, 0),
      true_peak_db: pickNumber(audio.true_peak_db, MOTION_AUDIO_DEFAULTS.true_peak_db, -12, 0),
      sfx_palette: sfxPalette,
    },
  };
}

export function displayFontCss(design: ResolvedMotionDesign): string {
  return `"${design.fonts.display}", "Arial Narrow", Impact, sans-serif`;
}

export function textFontCss(design: ResolvedMotionDesign): string {
  return `"${design.fonts.text}", system-ui, -apple-system, "Segoe UI", sans-serif`;
}

function normalizeEaseKey(name: string): string {
  return name.toLowerCase().replace(/[^a-z]/g, "");
}

/** Resolves a token easing name (or a cubic-bezier array) to an easing function. */
export function easeFunction(
  design: ResolvedMotionDesign,
  name?: string | readonly number[] | null,
): (p: number) => number {
  if (Array.isArray(name) && name.length === 4) {
    const tuple = parseEasingTuple(name, design.motion.easing.outExpo);
    return Easing.bezier(tuple[0], tuple[1], tuple[2], tuple[3]);
  }
  const wanted = normalizeEaseKey(typeof name === "string" ? name : "outExpo");
  let tuple: EasingTuple = design.motion.easing.outExpo || MOTION_EASING_DEFAULTS.outExpo;
  for (const [key, value] of Object.entries(design.motion.easing)) {
    if (normalizeEaseKey(key) === wanted) {
      tuple = value;
      break;
    }
  }
  if (wanted === "linear") return (p: number) => clamp(p, 0, 1);
  return Easing.bezier(tuple[0], tuple[1], tuple[2], tuple[3]);
}

/** Interpolate a value from `from` to `to` between start and start+duration. */
export function tween(
  t: number,
  start: number,
  durationS: number,
  from: number,
  to: number,
  ease: (p: number) => number,
): number {
  const end = start + Math.max(0.0001, durationS);
  return interpolate(t, [start, end], [from, to], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: ease,
  });
}

/** 0→1 enter progress starting at `start`. */
export function enterProgress(
  t: number,
  start: number,
  durationS: number,
  ease: (p: number) => number,
): number {
  return tween(t, start, durationS, 0, 1, ease);
}

/** 1→0 exit alpha ending exactly at `endT` (0 at or after endT). */
export function exitAlpha(
  t: number,
  endT: number,
  exitS: number,
  ease: (p: number) => number,
): number {
  const start = endT - Math.max(0.0001, exitS);
  return interpolate(t, [start, endT], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: ease,
  });
}

/** Deterministic Remotion spring pop (0 before start). */
export function springPop(
  t: number,
  start: number,
  fps: number,
  config?: { damping?: number; stiffness?: number; mass?: number },
): number {
  if (t < start) return 0;
  const safeFps = Math.max(1, fps);
  return spring({
    frame: Math.max(0, (t - start) * safeFps),
    fps: safeFps,
    config: {
      damping: config?.damping ?? 14,
      stiffness: config?.stiffness ?? 180,
      mass: config?.mass ?? 0.7,
    },
  });
}

export interface CueTiming {
  inS: number;
  outS: number;
  staggerS: number;
  settleS: number;
  fastS: number;
  slowS: number;
  ease: (p: number) => number;
  exitEase: (p: number) => number;
}

/** Timing envelope for a cue: cue.motion overrides design.motion defaults. */
export function cueTiming(design: ResolvedMotionDesign, cue: EditMotionCue): CueTiming {
  const motion = (cue.motion || {}) as Record<string, unknown>;
  const inMs = clamp(safeNumber(motion.in_ms, design.motion.base_ms), 40, 1500);
  const outMs = clamp(safeNumber(motion.out_ms, design.motion.exit_ms), 40, 800);
  const staggerMs = clamp(safeNumber(motion.stagger_ms, design.motion.stagger_ms), 0, 500);
  const settleS = clamp(safeNumber(motion.settle_s, design.motion.settle_s), 0.1, 2.5);
  const easeName =
    typeof motion.ease === "string"
      ? motion.ease
      : typeof motion.gsap_ease === "string"
        ? motion.gsap_ease
        : "outExpo";
  return {
    inS: inMs / 1000,
    outS: outMs / 1000,
    staggerS: staggerMs / 1000,
    settleS,
    fastS: design.motion.fast_ms / 1000,
    slowS: design.motion.slow_ms / 1000,
    ease: easeFunction(design, easeName),
    exitEase: easeFunction(design, "inCubic"),
  };
}

/** Per-cue accent override with design fallback. */
export function cueAccent(cue: EditMotionCue, design: ResolvedMotionDesign): string {
  const raw = typeof cue.accent === "string" ? cue.accent.trim() : "";
  if (raw && (/^#[0-9a-fA-F]{3,8}$/.test(raw) || /^rgba?\(/i.test(raw))) return raw;
  return design.colors.accent;
}

/** Master opening zoom factor (1.15 → 1.0 over zoom_ms with outExpo). */
export function openingZoomAt(design: ResolvedMotionDesign, t: number): number {
  const { zoom_from, zoom_ms } = design.opening;
  if (!Number.isFinite(zoom_from) || zoom_from <= 1.0001 || zoom_ms <= 0) return 1;
  const ease = easeFunction(design, "outExpo");
  return tween(t, 0, zoom_ms / 1000, zoom_from, 1, ease);
}

/** Opening flash alpha (white/accent wash fading to 0 over flash_ms). */
export function openingFlashAlphaAt(design: ResolvedMotionDesign, t: number): number {
  const { flash, flash_ms } = design.opening;
  if (!flash || flash_ms <= 0) return 0;
  if (t < 0) return 0;
  const flashS = flash_ms / 1000;
  if (t >= flashS) return 0;
  return interpolate(t, [0, flashS], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
}

export function cueEnterExit(
  t: number,
  cue: EditMotionCue,
  timing: CueTiming,
): { enter: number; exit: number } {
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  return { enter, exit };
}

export { withAlpha };
