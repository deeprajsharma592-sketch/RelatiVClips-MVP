/**
 * Deterministic edit.json -> composition plan.
 *
 * This is the browser-side half of the shared HTML/GSAP contract: it maps the
 * frozen edit document (§0.1) onto the same building blocks the Python composer
 * uses (1080x1920 stage, crop windows, caption safe zone at bottom:250px,
 * seeded shake, punch zoom). Pure functions only — no DOM, no React — so the
 * plan is unit-testable and identical between calls.
 */

import { apiPath } from "./apiBase";
import type {
  BrollCutaway,
  CaptionAnim,
  EditCaption,
  EditCrop,
  EditDocument,
  EditFx,
  EditGradeOverrides,
  EditGraphicCue,
  EditHeroText,
  EditKeyframe,
  EditLayer,
  EditLayoutSegment,
  EditMatteRange,
  HeroAnim,
  LayoutType,
  PrimaryStyleId,
} from "./edit-document";

export const STAGE_W = 1080;
export const STAGE_H = 1920;
export const CAPTION_BOTTOM_PX = 250;
export const CAPTION_SIDE_PX = 48;

export interface CropRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PanelSpec {
  /** Video element slot. Slot 0 is the audible master; the other slots are muted. */
  slot: number;
  x: number;
  y: number;
  width: number;
  height: number;
  cropTrack: number;
  mode: "crop" | "contain" | "cover-blur";
  /** Scene panel: use the full source frame, not a tracked crop. */
  fullFrame?: boolean;
}

export interface PanelStyle {
  left: number;
  top: number;
  width: number;
  height: number;
  objectFit: "cover" | "contain";
  filter?: string;
  opacity?: number;
}

export interface CaptionStyle {
  id: string;
  name: string;
  fontFamily: string;
  fontWeight: number;
  fontSize: number;
  uppercase: boolean;
  color: string;
  emphasisColor: string;
  stroke: string;
  textShadow: string;
}

export const PRIMARY_STYLE_IDS = ["p1", "p2", "p3"] as const;

export interface PrimaryStyleMeta {
  id: PrimaryStyleId;
  badge: string;
  label: string;
  description: string;
}

export const PRIMARY_STYLE_META: Record<PrimaryStyleId, PrimaryStyleMeta> = {
  p1: {
    id: "p1",
    badge: "P1",
    label: "Punchy Kinetic",
    description: "High-impact 1–3 word pops, punch-in zooms, and bold emphasis highlights.",
  },
  p2: {
    id: "p2",
    badge: "P2",
    label: "Hero Depth",
    description: "Subject-occluded hero words behind the speaker with crisp depth parallax.",
  },
  p3: {
    id: "p3",
    badge: "P3",
    label: "Editorial Callout",
    description: "Clean editorial pacing with refined gold callouts and calm legibility.",
  },
};

export function resolvePrimaryStyleId(styleId?: string): PrimaryStyleId {
  switch ((styleId || "").toLowerCase()) {
    case "p2":
    case "text-behind":
    case "karaoke":
      return "p2";
    case "p3":
    case "clean":
      return "p3";
    case "p1":
    case "hormozi":
    default:
      return "p1";
  }
}

export function resolveStyleMeta(styleId?: string): PrimaryStyleMeta {
  return PRIMARY_STYLE_META[resolvePrimaryStyleId(styleId)];
}

export const CAPTION_STYLES: Record<string, CaptionStyle> = {
  p1: {
    id: "p1",
    name: "Punchy Kinetic",
    fontFamily: '"Montserrat ExtraBold", "Montserrat Black", Inter, sans-serif',
    fontWeight: 900,
    fontSize: 90,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#FFE600",
    stroke: "8px #000000",
    textShadow: "0 6px 0 rgba(0,0,0,.38)",
  },
  p2: {
    id: "p2",
    name: "Hero Depth",
    fontFamily: '"Inter ExtraBold", Inter, sans-serif',
    fontWeight: 900,
    fontSize: 78,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#4FD1C5",
    stroke: "4px #000000",
    textShadow: "0 6px 24px rgba(0,0,0,.55)",
  },
  p3: {
    id: "p3",
    name: "Editorial Callout",
    fontFamily: '"Inter ExtraBold", Inter, sans-serif',
    fontWeight: 800,
    fontSize: 72,
    uppercase: false,
    color: "#F5F5F5",
    emphasisColor: "#E7B84B",
    stroke: "0px transparent",
    textShadow: "0 6px 0 rgba(0,0,0,.55), 0 14px 30px rgba(0,0,0,.65)",
  },
  hormozi: {
    id: "hormozi",
    name: "Hormozi",
    fontFamily: '"Montserrat ExtraBold", "Montserrat Black", Inter, sans-serif',
    fontWeight: 900,
    fontSize: 92,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#FFE600",
    stroke: "8px #000000",
    textShadow: "0 6px 0 rgba(0,0,0,.35)",
  },
  clean: {
    id: "clean",
    name: "Clean",
    fontFamily: '"Inter ExtraBold", Inter, sans-serif',
    fontWeight: 900,
    fontSize: 72,
    uppercase: true,
    color: "#F5F5F5",
    emphasisColor: "#FFE45E",
    stroke: "0px transparent",
    textShadow: "0 6px 0 rgba(0,0,0,.55), 0 14px 30px rgba(0,0,0,.65)",
  },
  karaoke: {
    id: "karaoke",
    name: "Karaoke",
    fontFamily: '"Inter ExtraBold", Inter, sans-serif',
    fontWeight: 900,
    fontSize: 78,
    uppercase: true,
    color: "#FFFFFF",
    emphasisColor: "#4FD1C5",
    stroke: "4px #000000",
    textShadow: "0 0 18px rgba(79,209,197,.35)",
  },
};

export const DEFAULT_CAPTION_STYLE = "clean";

export interface HeroStyleConfig {
  fontFamily: string;
  fontWeight: number;
  maxFontSize: number;
  uppercase: boolean;
  fill: string[];
  outline: string;
  outlineWidth: number;
  glow: string;
  inDur: number;
  exitDur: number;
  parallaxPx: number;
  subjectShadow: string;
  maxOcclusion: number;
}

export const HERO_STYLE_DEFAULTS: Record<string, HeroStyleConfig> = {
  p1: {
    fontFamily: '"Montserrat ExtraBold", Montserrat, Inter, sans-serif',
    fontWeight: 800,
    maxFontSize: 360,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#000000",
    outlineWidth: 0,
    glow: "0 10px 36px rgba(0,0,0,.42)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
    maxOcclusion: 0.4,
  },
  p2: {
    fontFamily: '"Montserrat ExtraBold", Montserrat, Inter, sans-serif',
    fontWeight: 800,
    maxFontSize: 380,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#4FD1C5", "#FF4D6D"],
    outline: "#080808",
    outlineWidth: 2,
    glow: "0 10px 42px rgba(0,0,0,.48)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 10,
    subjectShadow: "0 18px 36px rgba(0,0,0,.32)",
    maxOcclusion: 0.4,
  },
  p3: {
    fontFamily: '"Inter ExtraBold", Inter, sans-serif',
    fontWeight: 800,
    maxFontSize: 320,
    uppercase: false,
    fill: ["#E7B84B", "#F5F5F5", "#4FD1C5", "#FFFFFF"],
    outline: "#080808",
    outlineWidth: 1,
    glow: "0 8px 30px rgba(0,0,0,.40)",
    inDur: 0.28,
    exitDur: 0.16,
    parallaxPx: 6,
    subjectShadow: "0 14px 28px rgba(0,0,0,.28)",
    maxOcclusion: 0.4,
  },
  "text-behind": {
    fontFamily: '"Montserrat ExtraBold", Montserrat, Inter, sans-serif',
    fontWeight: 800,
    maxFontSize: 380,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#080808",
    outlineWidth: 2,
    glow: "0 10px 42px rgba(0,0,0,.48)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
    maxOcclusion: 0.4,
  },
  hormozi: {
    fontFamily: '"Montserrat ExtraBold", Montserrat, Inter, sans-serif',
    fontWeight: 800,
    maxFontSize: 360,
    uppercase: true,
    fill: ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
    outline: "#000000",
    outlineWidth: 0,
    glow: "0 10px 36px rgba(0,0,0,.42)",
    inDur: 0.32,
    exitDur: 0.16,
    parallaxPx: 8,
    subjectShadow: "0 18px 36px rgba(0,0,0,.30)",
    maxOcclusion: 0.4,
  },
};

export function heroStyleFor(styleId?: string): HeroStyleConfig {
  return HERO_STYLE_DEFAULTS[styleId || ""] || HERO_STYLE_DEFAULTS.hormozi;
}

export function matchingMatteForHero(doc: EditDocument, hero: EditHeroText): EditMatteRange | null {
  if (!hero.enabled) return null;
  const tol = 1 / Math.max(1, doc.fps) + 0.001;
  return (
    doc.matte_ranges.find(
      (range) =>
        range.enabled &&
        range.qc.accepted &&
        Boolean(range.proxy_path || range.cutout_path) &&
        Math.abs(range.t0 - hero.t0) <= tol,
    ) || null
  );
}

export interface HeroMotion {
  from: { opacity: number; scale: number; x: number; y: number; filter: string };
  exit: { opacity: number; filter: string };
  inDuration: number;
  outDuration: number;
  ease: string;
}

export function heroMotion(anim: HeroAnim, spanSeconds: number, style: HeroStyleConfig): HeroMotion {
  const span = Math.max(0.1, spanSeconds);
  const inDuration = Math.min(style.inDur, span * 0.45);
  const outDuration = Math.min(style.exitDur, span * 0.25);
  switch (anim) {
    case "swipe_up":
      return { from: { opacity: 0, scale: 1, x: 0, y: 64, filter: "blur(0px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "power3.out" };
    case "swipe_down":
      return { from: { opacity: 0, scale: 1, x: 0, y: -64, filter: "blur(0px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "power3.out" };
    case "swipe_left":
      return { from: { opacity: 0, scale: 1, x: 72, y: 0, filter: "blur(0px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "power3.out" };
    case "swipe_right":
      return { from: { opacity: 0, scale: 1, x: -72, y: 0, filter: "blur(0px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "power3.out" };
    case "bounce_scale":
      return { from: { opacity: 0, scale: 0.7, x: 0, y: 0, filter: "blur(0px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "back.out(2.2)" };
    case "blur_scale":
      return { from: { opacity: 0, scale: 0.9, x: 0, y: 0, filter: "blur(10px)" }, exit: { opacity: 0, filter: "blur(4px)" }, inDuration, outDuration, ease: "expo.out" };
    case "slam_scale":
    default:
      return { from: { opacity: 0, scale: 1.4, x: 0, y: 0, filter: "blur(14px)" }, exit: { opacity: 0, filter: "blur(8px)" }, inDuration, outDuration, ease: "expo.out" };
  }
}

export function heroFontSizePx(word: string, widthPct: number, maxFontSize = 360): number {
  return Math.min(maxFontSize, Math.floor((STAGE_W * widthPct) / 100 / Math.max(1, word.length * 0.62)));
}

export function heroParallaxScale(doc: EditDocument, t: number, style: HeroStyleConfig): number {
  if (!style.parallaxPx) return 1;
  for (const hero of doc.hero_text) {
    if (!matchingMatteForHero(doc, hero)) continue;
    if (t < hero.t0 || t >= hero.t1) continue;
    const fxClash = doc.fx.some((effect) => hero.t0 < effect.t + effect.dur && effect.t < hero.t1);
    if (fxClash) continue;
    const span = Math.max(0.1, hero.t1 - hero.t0);
    const progress = (t - hero.t0) / span;
    const ramp = progress < 0.85 ? progress / 0.85 : (1 - progress) / 0.15;
    return 1 + 0.022 * Math.max(0, Math.min(1, ramp));
  }
  return 1;
}

export interface HeroStyleTarget {
  text: EditHeroText;
  matte: EditMatteRange;
}

export function captionStyleFor(group: EditCaption | null, projectStyleId?: string): CaptionStyle {
  const id = group?.style || projectStyleId || DEFAULT_CAPTION_STYLE;
  return CAPTION_STYLES[id] || CAPTION_STYLES[DEFAULT_CAPTION_STYLE];
}

export function captionStyleIds(): string[] {
  return Object.keys(CAPTION_STYLES);
}

/** Linear interpolation between crop keyframes; the crop planner emits sparse keys. */
export function interpolateCrop(keyframes: EditKeyframe[], t: number): CropRect | null {
  if (keyframes.length === 0) return null;
  if (keyframes.length === 1 || t <= keyframes[0].t) {
    const first = keyframes[0];
    return { x: first.x, y: first.y, w: first.w, h: first.h };
  }
  const last = keyframes[keyframes.length - 1];
  if (t >= last.t) return { x: last.x, y: last.y, w: last.w, h: last.h };
  for (let index = 1; index < keyframes.length; index += 1) {
    const previous = keyframes[index - 1];
    const next = keyframes[index];
    if (t <= next.t) {
      const span = next.t - previous.t;
      const ratio = span <= 0 ? 0 : (t - previous.t) / span;
      return {
        x: previous.x + (next.x - previous.x) * ratio,
        y: previous.y + (next.y - previous.y) * ratio,
        w: previous.w + (next.w - previous.w) * ratio,
        h: previous.h + (next.h - previous.h) * ratio,
      };
    }
  }
  return { x: last.x, y: last.y, w: last.w, h: last.h };
}

export function cropForTrack(crop: EditCrop | undefined, t: number, segment?: EditLayoutSegment): CropRect {
  if (crop && crop.keyframes.length > 0) return interpolateCrop(crop.keyframes, t) as CropRect;
  if (segment && segment.crops[0]) {
    const fallback = interpolateCrop(segment.crops[0].keyframes, t);
    if (fallback) return fallback;
  }
  return { x: 0, y: 0, w: 1, h: 1 };
}

export function activeSegmentIndex(doc: EditDocument, t: number): number {
  if (doc.layout_segments.length === 0) return -1;
  const clamped = Math.max(0, t);
  for (let index = 0; index < doc.layout_segments.length; index += 1) {
    const segment = doc.layout_segments[index];
    if (clamped >= segment.t0 && clamped < segment.t1) return index;
  }
  return clamped < doc.layout_segments[0].t0 ? 0 : doc.layout_segments.length - 1;
}

export function activeSegment(doc: EditDocument, t: number): EditLayoutSegment | null {
  const index = activeSegmentIndex(doc, t);
  return index < 0 ? null : doc.layout_segments[index];
}

/** Panel geometry in stage pixels. Mirrors the four §0.1 layout types. */
export function panelsForSegment(segment: EditLayoutSegment | null): PanelSpec[] {
  if (!segment) return [{ slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H, cropTrack: 0, mode: "contain" }];
  const type: LayoutType = segment.type;
  if (type === "stack_n") {
    // Match framing/grid.py, including the shorter first row for odd counts.
    const count = Math.min(9, segment.crops.length);
    const columns = count <= 6 ? 2 : 3;
    const rows = Math.ceil(count / columns);
    const sceneH = segment.scene ? Math.round(STAGE_H * (segment.scene.height_frac ?? 0.3164)) : 0;
    const offset = segment.scene?.position === "bottom" ? 0 : sceneH;
    const panels: PanelSpec[] = [];
    for (let row = 0; row < rows; row++) {
      const cols = Math.min(columns, count - (rows - row - 1) * columns);
      const y = offset + Math.floor((STAGE_H - sceneH) * row / rows);
      const bottom = offset + Math.floor((STAGE_H - sceneH) * (row + 1) / rows);
      for (let col = 0; col < cols; col++) {
        panels.push({ slot: panels.length, x: col * STAGE_W / cols, y, width: STAGE_W / cols,
          height: bottom - y, cropTrack: panels.length, mode: "crop" });
      }
    }
    if (sceneH) panels.push({ slot: count, x: 0, y: offset ? 0 : STAGE_H - sceneH,
      width: STAGE_W, height: sceneH, cropTrack: 0, mode: "contain", fullFrame: true });
    return panels;
  }
  if (type === "stack_2") {
    return [
      { slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H / 2, cropTrack: 0, mode: "crop" },
      { slot: 1, x: 0, y: STAGE_H / 2, width: STAGE_W, height: STAGE_H / 2, cropTrack: 1, mode: "crop" },
    ];
  }
  if (type === "facecam_stack") {
    if (segment.crops.length >= 2) {
      return [
        { slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H - 440, cropTrack: 0, mode: "crop" },
        { slot: 1, x: STAGE_W - 360, y: STAGE_H - 400, width: 300, height: 340, cropTrack: 1, mode: "crop" },
      ];
    }
    // Agent 1 emits one tracked facecrop + `scene`; draw the scene as the
    // other half. Default: scene on top, facecam below.
    const facecamTop = segment.scene?.position === "bottom";
    const sceneH = Math.round(STAGE_H * (segment.scene?.height_frac ?? 0.5));
    return [
      { slot: 0, x: 0, y: facecamTop ? STAGE_H - sceneH : 0, width: STAGE_W, height: sceneH, cropTrack: 0, mode: "contain", fullFrame: true },
      { slot: 1, x: 0, y: facecamTop ? 0 : sceneH, width: STAGE_W, height: STAGE_H - sceneH, cropTrack: 0, mode: "crop" },
    ];
  }
  if (type === "blur_fit") {
    return [
      { slot: 2, x: 0, y: 0, width: STAGE_W, height: STAGE_H, cropTrack: 0, mode: "cover-blur" },
      { slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H, cropTrack: 0, mode: "contain" },
    ];
  }
  return [{ slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H, cropTrack: 0, mode: "crop" }];
}

/**
 * Map a normalised source crop onto a panel. The source is scaled so that the
 * crop rectangle exactly fills the panel; no other scaling is applied.
 */
export function panelCropStyle(panel: PanelSpec, crop: CropRect): PanelStyle {
  if (panel.mode === "contain") {
    return {
      left: panel.x,
      top: panel.y,
      width: panel.width,
      height: panel.height,
      objectFit: "contain",
    };
  }
  if (panel.mode === "cover-blur") {
    return {
      left: panel.x,
      top: panel.y,
      width: panel.width,
      height: panel.height,
      objectFit: "cover",
      filter: "blur(32px) brightness(0.55) saturate(0.9)",
      opacity: 0.9,
    };
  }
  const w = Math.max(0.001, crop.w);
  const h = Math.max(0.001, crop.h);
  return {
    left: panel.x - crop.x * (panel.width / w),
    top: panel.y - crop.y * (panel.height / h),
    width: panel.width / w,
    height: panel.height / h,
    objectFit: "cover",
  };
}

/**
 * Panel-local crop coordinates for compositions that wrap each panel inside
 * an overflow:hidden container positioned at (panel.x, panel.y).
 */
export function panelInnerCropStyle(panel: PanelSpec, crop: CropRect): PanelStyle {
  const style = panelCropStyle(panel, crop);
  if (panel.mode === "contain" || panel.mode === "cover-blur") {
    return { ...style, left: 0, top: 0 };
  }
  return {
    ...style,
    left: style.left - panel.x,
    top: style.top - panel.y,
  };
}

export interface CaptionMotion {
  from: Record<string, number | string>;
  inDuration: number;
  outDuration: number;
  ease: string;
}

/** Preset timing copied from blocks/caption_style/anim.js so preview and render agree. */
export function captionMotion(anim: CaptionAnim, groupDuration: number): CaptionMotion {
  const inDuration = Math.min(0.32, Math.max(0.12, groupDuration * 0.4));
  const outDuration = Math.min(0.14, Math.max(0.06, groupDuration * 0.2));
  const base: CaptionMotion = { from: { opacity: 0 }, inDuration, outDuration, ease: "power4.out" };
  switch (anim) {
    case "swipe_up":
      return { ...base, from: { opacity: 0, x: 0, y: 48, scale: 1, filter: "blur(0px)" } };
    case "swipe_down":
      return { ...base, from: { opacity: 0, x: 0, y: -48, scale: 1, filter: "blur(0px)" } };
    case "swipe_left":
      return { ...base, from: { opacity: 0, x: 64, y: 0, scale: 1, filter: "blur(0px)" } };
    case "swipe_right":
      return { ...base, from: { opacity: 0, x: -64, y: 0, scale: 1, filter: "blur(0px)" } };
    case "bounce_scale":
      return {
        ...base,
        from: { opacity: 0, x: 0, y: 0, scale: 0.76, filter: "blur(0px)" },
        ease: "back.out(1.4)",
      };
    case "blur_scale":
      return { ...base, from: { opacity: 0, x: 0, y: 0, scale: 0.88, filter: "blur(8px)" } };
    case "pop":
    default:
      return {
        ...base,
        from: { opacity: 0, x: 0, y: 12, scale: 0.86, filter: "blur(0px)" },
        ease: "back.out(1.7)",
      };
  }
}

export interface ShakeStep {
  at: number;
  x: number;
  y: number;
  rotation: number;
  duration: number;
  ease: string;
}

/**
 * Seeded LCG jitter. Same fx.seed + intensity + dur => same steps, always.
 * Amplitudes follow blocks/shake/anim.js (34px x / 26px y at intensity 1).
 */
export function shakeSteps(seedValue: number, intensity: number, duration: number): ShakeStep[] {
  let seed = (seedValue || 1) >>> 0;
  const random = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967295;
  };
  const dur = Math.max(0.08, duration);
  const steps = Math.max(2, Math.round(dur * 6 * 2));
  const stepDuration = dur / steps;
  const out: ShakeStep[] = [];
  for (let index = 0; index < steps; index += 1) {
    const progress = index / steps;
    const falloff = Math.pow(1 - progress, 1.2);
    out.push({
      at: index * stepDuration,
      x: (random() * 2 - 1) * intensity * 34 * falloff,
      y: (random() * 2 - 1) * intensity * 26 * falloff,
      rotation: (random() * 2 - 1) * 0.6 * intensity * falloff,
      duration: stepDuration,
      ease: "none",
    });
  }
  return out;
}

export function punchZoomScale(intensity: number): number {
  return 1 + Math.min(1, Math.max(0, intensity)) * 0.16;
}

export function activeCaptions(doc: EditDocument, t: number): EditCaption[] {
  return doc.captions.filter((caption) => t >= caption.t0 - 0.001 && t < caption.t1);
}

const GRAPHIC_ACCENTS: Record<string, string> = {
  p1: "#FFE600",
  p2: "#4FD1C5",
  p3: "#E7B84B",
  hormozi: "#FFE600",
};

const GRAPHIC_ACCENT_FALLBACK = "#E7B84B";

export function graphicAccent(styleId?: string): string {
  return GRAPHIC_ACCENTS[styleId || "p3"] || GRAPHIC_ACCENT_FALLBACK;
}

function graphicEaseOutCubic(p: number): number {
  return 1 - Math.pow(1 - p, 3);
}

function graphicEaseOutBack(p: number): number {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
}

/** Catalog graphic cues active at time `t` (inclusive start, held through exit). */
export function activeGraphics(
  doc: Pick<EditDocument, "meta"> | EditDocument,
  t: number,
): EditGraphicCue[] {
  const cues = doc.meta?.style_overrides?.graphics;
  if (!Array.isArray(cues)) return [];
  return cues.filter(
    (cue) => cue && typeof cue.spec_id === "string" && t >= cue.t0 - 0.001 && t < cue.t1 + 0.02,
  );
}

export type GraphicTreatment = "quiet" | "expressive";

export interface EditGraphicRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface GraphicMagnifierLayout {
  box: EditGraphicRect;
  region: EditGraphicRect;
  control: EditGraphicRect | null;
  asset: string;
  avoidsControl: boolean;
  shifted: boolean;
}

const GRAPHIC_SAFE_AREA: EditGraphicRect = { x: 0.06, y: 0.1, w: 0.88, h: 0.8 };

/** Quiet/expressive treatment for explanatory primitives (default expressive). */
export function graphicTreatment(cue: EditGraphicCue): GraphicTreatment {
  const raw =
    cue.treatment ??
    (cue.motion as { treatment?: string } | undefined)?.treatment ??
    (cue as { variant?: string }).variant;
  return String(raw || "").toLowerCase() === "quiet" ? "quiet" : "expressive";
}

function graphicRevealTime(cue: EditGraphicCue, slots: readonly string[]): number {
  const reveals = cue.reveals || [];
  for (const slot of slots) {
    const match = reveals.find((item) => item.slot === slot);
    if (match) return match.t;
  }
  return cue.t0;
}

/** Entrance, settle and exit envelope for one graphic card. */
export function graphicPanelState(
  cue: EditGraphicCue,
  t: number,
): { opacity: number; y: number; scale: number } {
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const outS = Math.max(0.06, (cue.motion?.out_ms ?? 180) / 1000);
  const enterP = clamp((t - cue.t0) / inS, 0, 1);
  const exitP = clamp((cue.t1 - t) / outS, 0, 1);
  const quiet = graphicTreatment(cue) === "quiet";
  const eased = !quiet && cue.spec_id === "gfx_kinetic_stat"
    ? graphicEaseOutBack(enterP)
    : graphicEaseOutCubic(enterP);
  const bounce = !quiet && cue.spec_id === "gfx_kinetic_stat";
  return {
    opacity: Math.min(graphicEaseOutCubic(enterP), exitP),
    y: bounce ? 0 : (1 - graphicEaseOutCubic(enterP)) * (quiet ? 6 : 14),
    scale: bounce ? 0.92 + 0.08 * eased : 1,
  };
}

/** Word-anchored progressive reveal for one list item slot. */
export function graphicItemState(
  cue: EditGraphicCue,
  slot: string,
  t: number,
): { visible: boolean; opacity: number; x: number } {
  const reveal = (cue.reveals || []).find((item) => item.slot === slot);
  const revealT = reveal ? reveal.t : cue.t0;
  const quiet = graphicTreatment(cue) === "quiet";
  const distance = quiet ? 10 : 26;
  if (t < revealT - 0.001) return { visible: false, opacity: 0, x: -distance };
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = graphicEaseOutCubic(clamp((t - revealT) / inS, 0, 1));
  return { visible: true, opacity: p, x: (1 - p) * -distance };
}

/** Two-state compare reveal: left state at t0, right state at its word anchor. */
export function graphicCompareState(
  cue: EditGraphicCue,
  t: number,
): {
  treatment: GraphicTreatment;
  leftOpacity: number;
  leftX: number;
  rightOpacity: number;
  rightX: number;
  dividerOpacity: number;
  highlight: number;
} {
  const treatment = graphicTreatment(cue);
  const quiet = treatment === "quiet";
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const revealState = (slots: readonly string[], direction: number) => {
    const revealT = graphicRevealTime(cue, slots);
    if (t < revealT - 0.001) return { opacity: 0, x: direction * (quiet ? 8 : 26) };
    const p = graphicEaseOutCubic(clamp((t - revealT) / inS, 0, 1));
    return { opacity: p, x: (1 - p) * direction * (quiet ? 8 : 26) };
  };
  const left = revealState(["left_label", "left_value"], -1);
  const right = revealState(["right_label", "right_value"], 1);
  const dividerOpacity = Math.min(left.opacity, right.opacity);
  return {
    treatment,
    leftOpacity: left.opacity,
    leftX: left.x,
    rightOpacity: right.opacity,
    rightX: right.x,
    dividerOpacity,
    highlight: (quiet ? 0.35 : 1) * right.opacity,
  };
}

/** Normalise the visible path steps in order (max four). */
export function graphicPathSteps(
  cue: EditGraphicCue,
): { title: string; steps: Array<{ slot: string; label: string; index: number }> } {
  const slots = cue.slots || {};
  const steps: Array<{ slot: string; label: string; index: number }> = [];
  for (let index = 1; index <= 4; index += 1) {
    const slot = `item_${index}`;
    const label = String(slots[slot] || "").trim();
    if (label) steps.push({ slot, label, index });
  }
  return { title: String(slots.title || "").trim(), steps };
}

/** Word-anchored reveal on the stepped path; earlier steps stay visible. */
export function graphicStepState(
  cue: EditGraphicCue,
  slot: string,
  t: number,
): { visible: boolean; opacity: number; x: number; y: number; scale: number; complete: boolean } {
  const quiet = graphicTreatment(cue) === "quiet";
  const revealT = graphicRevealTime(cue, [slot]);
  if (t < revealT - 0.001) {
    return {
      visible: false,
      opacity: 0,
      x: quiet ? 0 : -18,
      y: quiet ? 6 : 18,
      scale: quiet ? 1 : 0.96,
      complete: false,
    };
  }
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = graphicEaseOutCubic(clamp((t - revealT) / inS, 0, 1));
  return {
    visible: true,
    opacity: p,
    x: quiet ? 0 : (1 - p) * -18,
    y: (1 - p) * (quiet ? 6 : 18),
    scale: quiet ? 1 : 0.96 + 0.04 * p,
    complete: p >= 0.999,
  };
}

function normaliseGraphicRect(raw: unknown, fallback: EditGraphicRect): EditGraphicRect {
  if (!raw || typeof raw !== "object") return { ...fallback };
  const value = raw as Record<string, unknown>;
  const read = (key: string, base: number) => {
    const number = Number(value[key]);
    return Number.isFinite(number) ? number : base;
  };
  const x = clamp(read("x", fallback.x), 0, 1);
  const y = clamp(read("y", fallback.y), 0, 1);
  const w = clamp(read("w", fallback.w), 0.02, 1 - x);
  const h = clamp(read("h", fallback.h), 0.02, 1 - y);
  return { x, y, w, h };
}

function graphicRectOverlapArea(a: EditGraphicRect, b: EditGraphicRect): number {
  const overlapX = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const overlapY = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return overlapX * overlapY;
}

/** Magnifier frame geometry: nudged away from the demonstrated control. */
export function graphicMagnifierLayout(cue: EditGraphicCue): GraphicMagnifierLayout {
  const rawBox = normaliseGraphicRect(cue.box, GRAPHIC_SAFE_AREA);
  const controlRaw = cue.control ?? cue.magnifier?.control;
  const control = controlRaw ? normaliseGraphicRect(controlRaw, { x: 0, y: 0, w: 0, h: 0 }) : null;
  const region = normaliseGraphicRect(cue.region ?? cue.magnifier?.region, {
    x: 0.1,
    y: 0.1,
    w: 0.8,
    h: 0.8,
  });
  const asset = String(
    cue.asset || cue.magnifier?.asset || cue.magnifier?.src || (cue.slots || {}).source || "",
  ).trim();
  if (!control) {
    return { box: rawBox, region, control: null, asset, avoidsControl: true, shifted: false };
  }
  if (graphicRectOverlapArea(rawBox, control) <= 1e-9) {
    return { box: rawBox, region, control, asset, avoidsControl: true, shifted: false };
  }
  const candidates: EditGraphicRect[] = [
    { ...rawBox, y: GRAPHIC_SAFE_AREA.y + 0.01 },
    { ...rawBox, y: GRAPHIC_SAFE_AREA.y + GRAPHIC_SAFE_AREA.h - rawBox.h - 0.01 },
    { ...rawBox, x: GRAPHIC_SAFE_AREA.x },
    { ...rawBox, x: GRAPHIC_SAFE_AREA.x + GRAPHIC_SAFE_AREA.w - rawBox.w },
  ];
  let best = candidates[0];
  let bestOverlap = graphicRectOverlapArea(best, control);
  for (const candidate of candidates.slice(1)) {
    const overlap = graphicRectOverlapArea(candidate, control);
    if (overlap < bestOverlap - 1e-9) {
      best = candidate;
      bestOverlap = overlap;
    }
  }
  return {
    box: best,
    region,
    control,
    asset,
    avoidsControl: bestOverlap <= 1e-9,
    shifted: true,
  };
}

/** Lens entrance envelope for gfx_screen_magnifier. */
export function graphicMagnifierState(
  cue: EditGraphicCue,
  t: number,
): { treatment: GraphicTreatment; lensScale: number; lensOpacity: number; leaderOpacity: number } {
  const treatment = graphicTreatment(cue);
  const quiet = treatment === "quiet";
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = graphicEaseOutCubic(clamp((t - cue.t0) / inS, 0, 1));
  return {
    treatment,
    lensScale: 1 + (quiet ? 0.02 : 0.12) * (1 - p),
    lensOpacity: p,
    leaderOpacity: p,
  };
}

export function activeFx(doc: EditDocument, t: number): EditFx[] {
  return doc.fx.filter((effect) => t >= effect.t - 0.001 && t < effect.t + effect.dur);
}

export interface CueMarker {
  t: number;
  id: string;
  lufs: number;
}

export function sfxCues(doc: EditDocument): CueMarker[] {
  return doc.sfx.map((cue) => ({ t: cue.t, id: cue.id, lufs: cue.lufs }));
}

export interface TimelineBand {
  kind: "layout" | "caption" | "hero" | "fx" | "sfx";
  t0: number;
  t1: number;
  label: string;
}

/** Compact rail data for the editor timeline. Pure and testable. */
export function timelineBands(doc: EditDocument): TimelineBand[] {
  const bands: TimelineBand[] = [];
  for (const segment of doc.layout_segments) {
    bands.push({ kind: "layout", t0: segment.t0, t1: segment.t1, label: segment.type });
  }
  for (const caption of doc.captions) {
    bands.push({ kind: "caption", t0: caption.t0, t1: caption.t1, label: caption.anim });
  }
  for (const hero of doc.hero_text) {
    bands.push({ kind: "hero", t0: hero.t0, t1: hero.t1, label: hero.word });
  }
  for (const effect of doc.fx) {
    bands.push({ kind: "fx", t0: effect.t, t1: effect.t + effect.dur, label: effect.type });
  }
  for (const cue of doc.sfx) {
    bands.push({ kind: "sfx", t0: cue.t, t1: cue.t + 0.06, label: cue.id });
  }
  return bands;
}

export interface CompositionScene {
  clipId: string;
  duration: number;
  activeSegment: number;
  panels: Array<{ spec: PanelSpec; style: PanelStyle }>;
  captions: Array<{
    index: number;
    t0: number;
    t1: number;
    anim: CaptionAnim;
    motion: CaptionMotion;
    style: CaptionStyle;
    words: Array<{ text: string; t0: number; t1: number; emphasis: boolean; color: string }>;
  }>;
  fx: EditFx[];
  cues: CueMarker[];
  bands: TimelineBand[];
}

export function gradeFilter(grade?: Partial<EditGradeOverrides> | null): string | undefined {
  if (!grade) return undefined;
  const pickFactor = (primary: unknown, legacy: unknown, min: number, max: number): number | undefined => {
    const raw = primary !== undefined && primary !== null ? primary : legacy;
    if (raw === undefined || raw === null) return undefined;
    const parsed = typeof raw === "number" ? raw : Number(raw);
    if (!Number.isFinite(parsed)) return undefined;
    return Math.round(Math.min(max, Math.max(min, parsed)) * 1000) / 1000;
  };
  const b = pickFactor(grade.brightness, grade.css_brightness, 0.2, 2.5);
  const c = pickFactor(grade.contrast, grade.css_contrast, 0.2, 2.5);
  const s = pickFactor(grade.saturate, grade.css_saturate, 0, 3);
  if (b === undefined && c === undefined && s === undefined) return undefined;
  return `brightness(${b ?? 1}) contrast(${c ?? 1}) saturate(${s ?? 1})`;
}

export function gradeFilterForDocument(doc?: Pick<EditDocument, "meta"> | null): string | undefined {
  return gradeFilter(doc?.meta?.style_overrides?.grade);
}

/**
 * JSON -> DOM plan. This is the builder the React composition renders and the
 * unit test asserts: every crop keyframe becomes an exact pixel transform.
 */
export function buildCompositionScene(
  doc: EditDocument,
  t = 0,
  options: { styleId?: string } = {},
): CompositionScene {
  const segmentIndex = activeSegmentIndex(doc, t);
  const segment = segmentIndex >= 0 ? doc.layout_segments[segmentIndex] : null;
  const activeGradeFilter = gradeFilterForDocument(doc);
  const panels = panelsForSegment(segment).map((spec) => {
    const crop = spec.fullFrame
      ? { x: 0, y: 0, w: 1, h: 1 }
      : cropForTrack(segment?.crops[spec.cropTrack], t, segment ?? undefined);
    const baseStyle = panelCropStyle(spec, crop);
    if (!activeGradeFilter) return { spec, style: baseStyle };
    const filter = baseStyle.filter ? `${baseStyle.filter} ${activeGradeFilter}` : activeGradeFilter;
    return { spec, style: { ...baseStyle, filter } };
  });
  const effectiveStyleId = options.styleId || doc.meta?.style_overrides?.style || doc.style;
  const captions = activeCaptions(doc, t).map((caption) => {
    const style = captionStyleFor(caption, effectiveStyleId);
    const motion = captionMotion(caption.anim, Math.max(0.1, caption.t1 - caption.t0));
    return {
      index: doc.captions.indexOf(caption),
      t0: caption.t0,
      t1: caption.t1,
      anim: caption.anim,
      motion,
      style,
      words: caption.words.map((word, wordIndex) => {
        const emphasis = caption.emphasis.includes(wordIndex);
        return {
          text: word.w,
          t0: word.t0,
          t1: word.t1,
          emphasis,
          color: emphasis ? style.emphasisColor : style.color,
        };
      }),
    };
  });
  return {
    clipId: doc.clip_id,
    duration: doc.duration,
    activeSegment: segmentIndex,
    panels,
    captions,
    fx: activeFx(doc, t),
    cues: sfxCues(doc),
    bands: timelineBands(doc),
  };
}

/** Stage px -> CSS px scaling for a responsive preview. */
export function stageScale(containerWidth: number): number {
  return Math.max(0.05, Math.min(1, containerWidth / STAGE_W));
}

export function clamp(val: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, val));
}

export function easeOutCubic(p: number): number {
  const t = clamp(p, 0, 1);
  return 1 - Math.pow(1 - t, 3);
}

export function easeOutBack(p: number, overshoot = 1.4): number {
  const t = clamp(p, 0, 1);
  const c1 = overshoot;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

export function evaluateCaptionTransform(
  anim: CaptionAnim,
  elapsed: number,
  groupDuration: number,
): { opacity: number; x: number; y: number; scale: number; blurPx: number } {
  const span = Math.max(0.1, groupDuration);
  const inDur = Math.min(0.32, Math.max(0.12, span * 0.4));
  const outDur = Math.min(0.14, Math.max(0.06, span * 0.2));
  const inP = clamp(elapsed / inDur, 0, 1);
  const outRemain = span - elapsed;
  const outAlpha = outRemain < outDur ? clamp(outRemain / outDur, 0, 1) : 1;
  const eased = easeOutCubic(inP);
  const opacity = Math.min(eased, outAlpha);

  switch (anim) {
    case "swipe_up":
      return { opacity, x: 0, y: 48 * (1 - eased), scale: 1, blurPx: 0 };
    case "swipe_down":
      return { opacity, x: 0, y: -48 * (1 - eased), scale: 1, blurPx: 0 };
    case "swipe_left":
      return { opacity, x: 64 * (1 - eased), y: 0, scale: 1, blurPx: 0 };
    case "swipe_right":
      return { opacity, x: -64 * (1 - eased), y: 0, scale: 1, blurPx: 0 };
    case "bounce_scale":
      return { opacity, x: 0, y: 0, scale: 0.76 + 0.24 * easeOutBack(inP, 1.4), blurPx: 0 };
    case "blur_scale":
      return { opacity, x: 0, y: 0, scale: 0.88 + 0.12 * eased, blurPx: 8 * (1 - eased) };
    case "pop":
    default:
      return {
        opacity,
        x: 0,
        y: 12 * (1 - easeOutBack(inP, 1.7)),
        scale: 0.86 + 0.14 * easeOutBack(inP, 1.7),
        blurPx: 0,
      };
  }
}

export function evaluateHeroTransform(
  anim: HeroAnim,
  elapsed: number,
  span: number,
  style: HeroStyleConfig,
): { opacity: number; x: number; y: number; scale: number; blurPx: number } {
  const safeSpan = Math.max(0.1, span);
  const inDur = Math.min(style.inDur, safeSpan * 0.45);
  const outDur = Math.min(style.exitDur, safeSpan * 0.25);
  const inP = clamp(elapsed / Math.max(0.04, inDur), 0, 1);
  const outRemain = safeSpan - elapsed;
  const outP = outRemain < outDur ? clamp(outRemain / Math.max(0.04, outDur), 0, 1) : 1;
  const eased = easeOutCubic(inP);
  const opacity = Math.min(eased, outP);

  let x = 0;
  let y = 0;
  let scale = 1;
  let inBlur = 0;
  switch (anim) {
    case "swipe_up":
      y = 64 * (1 - eased);
      break;
    case "swipe_down":
      y = -64 * (1 - eased);
      break;
    case "swipe_left":
      x = 72 * (1 - eased);
      break;
    case "swipe_right":
      x = -72 * (1 - eased);
      break;
    case "bounce_scale":
      scale = 0.7 + 0.3 * easeOutBack(inP, 2.2);
      break;
    case "blur_scale":
      scale = 0.9 + 0.1 * eased;
      inBlur = 10 * (1 - eased);
      break;
    case "slam_scale":
    default:
      scale = 1.4 - 0.4 * eased;
      inBlur = 14 * (1 - eased);
      break;
  }
  const outBlur = outP < 1 ? (anim === "slam_scale" ? 8 : 4) * (1 - outP) : 0;
  return { opacity, x, y, scale, blurPx: Math.max(inBlur, outBlur) };
}

export function evaluateStageFx(
  effects: EditFx[],
  t: number,
): { scale: number; x: number; y: number; rotation: number } {
  let scale = 1;
  let x = 0;
  let y = 0;
  let rotation = 0;

  for (const fx of effects) {
    if (t < fx.t || t >= fx.t + fx.dur) continue;
    const dur = Math.max(0.08, fx.dur);
    const local = t - fx.t;
    if (fx.type === "punch_zoom") {
      const peak = 1 + clamp(fx.intensity, 0, 1) * 0.16;
      const inDur = Math.min(0.14, dur * 0.35);
      if (local <= inDur) {
        scale = Math.max(scale, 1 + (peak - 1) * easeOutCubic(local / Math.max(0.02, inDur)));
      } else {
        const outP = (local - inDur) / Math.max(0.02, dur - inDur);
        scale = Math.max(scale, peak - (peak - 1) * easeOutCubic(outP));
      }
    } else if (fx.type === "shake") {
      let seed = (fx.seed || 1) >>> 0;
      const nextRand = () => {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        return seed / 4294967295;
      };
      const steps = Math.max(2, Math.round(dur * 12));
      const stepIdx = Math.min(steps - 1, Math.floor((local / dur) * steps));
      for (let i = 0; i <= stepIdx; i += 1) {
        const falloff = Math.pow(1 - i / steps, 1.2);
        const sx = (nextRand() * 2 - 1) * fx.intensity * 34 * falloff;
        const sy = (nextRand() * 2 - 1) * fx.intensity * 26 * falloff;
        const sr = (nextRand() * 2 - 1) * 0.6 * fx.intensity * falloff;
        if (i === stepIdx) {
          x += sx;
          y += sy;
          rotation += sr;
        }
      }
    }
  }
  return { scale, x, y, rotation };
}

export function lufsToGain(lufs = -16): number {
  const dbDiff = clamp(lufs, -60, 0) - -14;
  return clamp(Math.pow(10, dbDiff / 20), 0.05, 1.2);
}

export function resolveCutaways(
  doc: Pick<EditDocument, "duration" | "meta">,
  explicit?: BrollCutaway[],
): BrollCutaway[] {
  const raw = explicit ?? doc.meta?.style_overrides?.broll_cutaways;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((item) => Boolean(item && item.src && Number(item.t1) > Number(item.t0)))
    .map((item) => ({
      ...item,
      t0: Math.max(0, Number(item.t0)),
      t1: Math.min(doc.duration, Number(item.t1)),
    }))
    .filter((item) => item.t1 - item.t0 >= 0.2);
}

function normalizeProxyAssetPath(raw: string, pathResolver: (path: string) => string = apiPath): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (/^(https?:|blob:|data:)/i.test(trimmed)) return trimmed;
  if (trimmed.startsWith("/api/proxy/")) return trimmed;
  if (trimmed.startsWith("/api/")) return pathResolver(trimmed);
  if (trimmed.startsWith("/")) return trimmed;
  return "";
}

/**
 * Resolve a B-roll cutaway source into a browser-playable URL.
 * Supports explicit overrides, full URLs, `/api/...` paths, and bare `asset_id`s
 * served via the authenticated `/api/v1/edit/broll/{asset_id}` endpoint.
 */
export function resolveBrollSrc(
  cutaway: Pick<BrollCutaway, "id" | "src">,
  brollUrls?: Record<string, string>,
  pathResolver: (path: string) => string = apiPath,
): string {
  const bySrc = cutaway.src ? brollUrls?.[cutaway.src] : undefined;
  if (bySrc) return bySrc;
  const byId = cutaway.id ? brollUrls?.[cutaway.id] : undefined;
  if (byId) return byId;

  const raw = (cutaway.src || cutaway.id || "").trim();
  if (!raw) return "";
  const direct = normalizeProxyAssetPath(raw, pathResolver);
  if (direct) return direct;
  return pathResolver(`/api/v1/edit/broll/${encodeURIComponent(raw)}`);
}

export function resolveMatteSrc(
  matte: Pick<EditMatteRange, "proxy_path" | "cutout_path">,
  matteUrls?: Record<string, string>,
  pathResolver: (path: string) => string = apiPath,
): string {
  const rawKey = (matte.proxy_path || matte.cutout_path || "").trim();
  if (!rawKey) return "";
  if (matteUrls?.[rawKey]) return matteUrls[rawKey];
  const normalized = normalizeProxyAssetPath(rawKey, pathResolver);
  if (normalized) return normalized;
  return pathResolver(rawKey.startsWith("/") ? rawKey : `/${rawKey}`);
}

/**
 * Prevent double-applying overlays onto already-rendered clips.
 * When only a baked clip URL is available (`hasCleanSource === false`), layout,
 * captions, hero, fx, and sfx are suppressed so Remotion does not re-crop or
 * draw duplicate captions over burned-in ones.
 */
export function resolvePreviewLayersForSource(
  doc: Pick<EditDocument, "meta">,
  options: {
    hasCleanSource: boolean;
    isDemo?: boolean;
    requestedLayers?: Partial<Record<EditLayer, boolean>>;
  },
): { layers: Record<EditLayer, boolean>; bakedLayersDisabled: boolean } {
  const base: Record<EditLayer, boolean> = {
    layout: options.requestedLayers?.layout ?? true,
    captions: options.requestedLayers?.captions ?? true,
    hero: options.requestedLayers?.hero ?? true,
    fx: options.requestedLayers?.fx ?? true,
    sfx: options.requestedLayers?.sfx ?? true,
  };

  if (!options.hasCleanSource && !options.isDemo) {
    return {
      layers: { layout: false, captions: false, hero: false, fx: false, sfx: false },
      bakedLayersDisabled: true,
    };
  }

  const bakedMeta = doc.meta?.baked_layers;
  let disabledAny = false;
  if (Array.isArray(bakedMeta)) {
    for (const key of bakedMeta) {
      if (key in base && base[key]) {
        base[key] = false;
        disabledAny = true;
      }
    }
  } else if (bakedMeta && typeof bakedMeta === "object") {
    for (const key of ["layout", "captions", "hero", "fx", "sfx"] as EditLayer[]) {
      if (bakedMeta[key] && base[key]) {
        base[key] = false;
        disabledAny = true;
      }
    }
  }

  return { layers: base, bakedLayersDisabled: disabledAny };
}
