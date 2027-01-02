/**
 * Deterministic speaker layout presets mirrored 1:1 with
 * `backend/pipeline/unified_edit/speaker_layouts.py` (Step 11c).
 *
 * Pure TypeScript (zero browser-global requirements) so browser preview, SSR,
 * and Vitest compute exact matching rectangles, crop windows, easing curves,
 * fallback decisions, masked-keyword gating, chapter tabs, and recap reading
 * times against the Python/FFmpeg compositor.
 *
 * Strict masked-keyword rule:
 *   `masked_keyword` ONLY applies depth layering when an explicit foreground
 *   matte/mask asset is declared AND verified valid. It never synthesizes,
 *   estimates, or fakes a cutout mask in CSS.
 */

import {
  DEFAULT_UNIFIED_PALETTE,
  clamp01,
  easeOutCubic,
  resolveSurfaceColors,
  type UnifiedPaletteLike,
} from "./unified-preview-math";
import { splitGraphemeClusters } from "./unified-typography";
import type {
  UnifiedCameraSegment,
  UnifiedScene,
  UnifiedTimeline,
} from "./unified-edit-api";

export const BASE_WIDTH = 1080;
export const BASE_HEIGHT = 1920;

export const SPEAKER_LAYOUT_PRESETS = [
  "anchored_screen_steps",
  "presenter_inset",
  "divider",
  "pip",
  "masked_keyword",
  "recap",
] as const;

export type SpeakerLayoutPreset = (typeof SPEAKER_LAYOUT_PRESETS)[number];

export const LEGACY_SPLIT_ALIASES: Readonly<Record<string, SpeakerLayoutPreset>> = {
  top_visual_bottom_speaker: "divider",
  top_speaker_bottom_visual: "divider",
  split_divider: "divider",
  visual_speaker_divider: "divider",
  screen_steps: "anchored_screen_steps",
  anchored_speaker_steps: "anchored_screen_steps",
  anchored_speaker: "anchored_screen_steps",
  picture_in_picture: "pip",
  speaker_pip: "pip",
  inset_presenter: "presenter_inset",
  speaker_inset: "presenter_inset",
  behind_speaker_keyword: "masked_keyword",
  keyword_behind_speaker: "masked_keyword",
  recap_card: "recap",
  summary_recap: "recap",
};

const VALID_CORNERS = new Set(["top_left", "top_right", "bottom_left", "bottom_right"]);
const VALID_INSET_SHAPES = new Set(["rounded", "portrait", "circle"]);
const VALID_DIVIDER_ORIENTATIONS = new Set(["vertical", "horizontal"]);
const VALID_DIVIDER_ORDERS = new Set(["visual_first", "speaker_first"]);
const VALID_MASK_SPACES = new Set(["source", "canvas"]);

export const DEFAULT_CLOSEUP_BOX: readonly [number, number, number, number] = [
  0.15, 0.18, 0.85, 0.82,
];

const DEFAULT_WPM = 180;
const DEFAULT_RECAP_BASE_SEC = 1.2;
const DEFAULT_RECAP_ITEM_PAUSE_SEC = 0.35;
const DEFAULT_RECAP_MIN_SEC = 2.5;
const DEFAULT_RECAP_MAX_SEC = 12.0;
const DEFAULT_MAX_RECAP_ITEMS = 6;
const DEFAULT_MAX_CHAPTER_TABS = 5;

const MIN_MASK_DIM = 16;
const MIN_MASK_FG_FRACTION = 0.01;
const MAX_MASK_FG_FRACTION = 0.99;

const DARK_FALLBACK_HEX = "#141519";
const LIGHT_FALLBACK_HEX = "#F8F7F4";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface LayoutRect {
  x: number;
  y: number;
  w: number;
  h: number;
  x_norm: number;
  y_norm: number;
  w_norm: number;
  h_norm: number;
  radius: number;
}

export interface CropWindow {
  x: number;
  y: number;
  w: number;
  h: number;
  top: number;
  height: number;
  flip: boolean;
}

export interface ResolvedColors {
  bg: string;
  text: string;
  accent: string;
  muted: string;
  border: string;
  divider: string;
  panel_bg: string;
  panel_text: string;
}

export interface NormalizedBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface ScreenStepItemState {
  index: number;
  asset_id: string;
  label: string;
  caption: string;
  start_rel: number;
  end_rel: number;
  is_payoff: boolean;
  fit_mode: string;
  focus_box: NormalizedBox | null;
  closeup_box: NormalizedBox | null;
}

export interface ScreenStepState {
  total_steps: number;
  active_index: number;
  active_step: ScreenStepItemState;
  step_progress: number;
  in_payoff: boolean;
  payoff_progress: number;
  payoff_label: string;
  payoff_box: NormalizedBox | null;
  skipped_asset_ids: string[];
  steps: ScreenStepItemState[];
  progress_bar_rect: LayoutRect;
  step_crop: CropWindow;
  active_focus_rect: LayoutRect | null;
}

export interface MaskDescriptor {
  valid?: boolean;
  reason?: string | null;
  width?: number;
  height?: number;
  has_alpha?: boolean;
  is_grayscale?: boolean;
  is_matte?: boolean;
  min_value?: number;
  max_value?: number;
  foreground_fraction?: number;
}

export interface MaskValidationResult {
  valid: boolean;
  reason: string | null;
  foreground_fraction: number;
  width: number;
  height: number;
}

export interface MaskedKeywordState {
  keyword: string;
  mask_asset_id: string | null;
  mask_applied: boolean;
  mask_space: string;
  mask_reason: string | null;
  keyword_y_norm: number;
  keyword_size_px: number;
  keyword_color: string;
  scrim_alpha: number;
  fallback_policy: string;
}

export interface ChapterTabItem {
  index: number;
  tab_id: string;
  label: string;
  display_label: string;
  start: number;
  end: number;
  active: boolean;
  completed: boolean;
  progress: number;
  rect: LayoutRect;
}

export interface ChapterTabsState {
  y_norm: number;
  bar_rect: LayoutRect;
  active_index: number;
  total_chapters: number;
  tabs: ChapterTabItem[];
  active_bg: string;
  active_text: string;
  inactive_bg: string;
  inactive_text: string;
  progress_fill: string;
}

export interface RecapBulletState {
  index: number;
  text: string;
  appear_at_rel: number;
  visible: boolean;
  slide_px: number;
  opacity: number;
}

export interface RecapReadingTime {
  word_count: number;
  wpm: number;
  raw_reading_sec: number;
  recommended_duration_sec: number;
  scene_duration_sec: number;
  sufficient_reading_time: boolean;
  deficit_sec: number;
  reading_time_label: string;
}

export interface RecapState extends RecapReadingTime {
  title: string;
  kicker: string;
  cta: string;
  reading_progress: number;
  truncated_items: number;
  show_speaker: boolean;
  card_rect: LayoutRect;
  bullets: RecapBulletState[];
}

export interface ResolvedSpeakerLayout {
  preset: string;
  requested_preset: string;
  render_mode: string;
  frame_width: number;
  frame_height: number;
  fallback_applied: boolean;
  fallback_reason: string | null;
  assets_used: string[];
  assets_missing: string[];
  mask_applied: boolean;
  mask_space: string | null;
  mask_reason: string | null;
  layer_order: string[];
  speaker_rect: LayoutRect | null;
  speaker_crop: CropWindow | null;
  visual_rect: LayoutRect | null;
  visual_crop: CropWindow | null;
  divider_rect: LayoutRect | null;
  inset_shape: string | null;
  inset_border_px: number;
  entry_slide_px: number;
  entry_opacity: number;
  pip_label: string;
  visual_kicker: string;
  visual_hero: string;
  speaker_label: string;
  visual_label: string;
  step_state: ScreenStepState | null;
  keyword_state: MaskedKeywordState | null;
  chapter_bar: ChapterTabsState | null;
  recap_state: RecapState | null;
  caption_y_norm: number;
  hide_captions: boolean;
  colors: ResolvedColors;
}

export interface ResolveSpeakerLayoutOptions {
  sourceAspect?: number | null;
  assetAspects?: Record<string, number>;
  assetAvailability?: Record<string, boolean>;
  maskDescriptor?: MaskDescriptor | null;
}

// ---------------------------------------------------------------------------
// Deterministic numeric, rounding & color helpers
// ---------------------------------------------------------------------------

export function roundHalfUp(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.floor(value + 0.5);
}

export function easeInOutCubic(x: number): number {
  const t = clamp01(x);
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
}

function clamp(value: number, lo: number, hi: number): number {
  if (!Number.isFinite(value)) return lo;
  return value < lo ? lo : value > hi ? hi : value;
}

function safeFloat(value: unknown, fallback: number): number {
  if (typeof value === "boolean" || value === null || value === undefined || value === "") {
    return fallback;
  }
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

function safeInt(value: unknown, fallback: number): number {
  if (typeof value === "boolean" || value === null || value === undefined || value === "") {
    return fallback;
  }
  const n = Number(value);
  return Number.isFinite(n) ? roundHalfUp(n) : fallback;
}

function roundDec(value: number, digits = 6): number {
  if (!Number.isFinite(value)) return 0;
  const factor = 10 ** digits;
  return roundHalfUp(value * factor) / factor;
}

function parseHexRgb(hex: string): [number, number, number] {
  const clean = hex.trim().replace(/^#/, "");
  if (clean.length !== 6) return [20, 21, 25];
  const r = Number.parseInt(clean.slice(0, 2), 16);
  const g = Number.parseInt(clean.slice(2, 4), 16);
  const b = Number.parseInt(clean.slice(4, 6), 16);
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return [20, 21, 25];
  return [r, g, b];
}

function mixHex(hexA: string, hexB: string, weight: number): string {
  const w = clamp01(weight);
  const a = parseHexRgb(hexA);
  const b = parseHexRgb(hexB);
  const byte = (v: number) =>
    Math.max(0, Math.min(255, roundHalfUp(v)))
      .toString(16)
      .padStart(2, "0")
      .toUpperCase();
  return `#${byte(a[0] + (b[0] - a[0]) * w)}${byte(a[1] + (b[1] - a[1]) * w)}${byte(a[2] + (b[2] - a[2]) * w)}`;
}

function linearChannel(val: number): number {
  const c = val / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hexColor: string): number {
  const [r, g, b] = parseHexRgb(hexColor);
  return 0.2126 * linearChannel(r) + 0.7152 * linearChannel(g) + 0.0722 * linearChannel(b);
}

export function contrastRatio(hexA: string, hexB: string): number {
  const la = relativeLuminance(hexA);
  const lb = relativeLuminance(hexB);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

export function pickReadableText(
  bgHex: string,
  darkHex = DARK_FALLBACK_HEX,
  lightHex = LIGHT_FALLBACK_HEX,
): string {
  return contrastRatio(bgHex, darkHex) >= contrastRatio(bgHex, lightHex)
    ? darkHex
    : lightHex;
}

function resolvePaletteToken(
  value: unknown,
  fallback: string,
  palette: UnifiedPaletteLike,
): string {
  if (typeof value !== "string" || !value.trim()) return fallback;
  const key = value.trim();
  if (/^#[0-9a-fA-F]{6}$/.test(key)) return key;
  const lookup: Record<string, string> = {
    primary: palette.primary,
    paper: palette.paper,
    ink: palette.ink,
    accent: palette.accent,
    dark: palette.dark,
    light_text: palette.light_text,
    muted_text: palette.muted_text,
  };
  return lookup[key] ?? palette.light_text;
}

// ---------------------------------------------------------------------------
// Normalization & geometry helpers
// ---------------------------------------------------------------------------

export function makeRect(
  x: number,
  y: number,
  w: number,
  h: number,
  frameW: number,
  frameH: number,
  radius = 0,
): LayoutRect {
  const fw = Math.max(1, Math.trunc(frameW));
  const fh = Math.max(1, Math.trunc(frameH));
  const ix = roundHalfUp(x);
  const iy = roundHalfUp(y);
  const iw = Math.max(1, roundHalfUp(w));
  const ih = Math.max(1, roundHalfUp(h));
  return {
    x: ix,
    y: iy,
    w: iw,
    h: ih,
    x_norm: roundDec(ix / fw),
    y_norm: roundDec(iy / fh),
    w_norm: roundDec(iw / fw),
    h_norm: roundDec(ih / fh),
    radius: Math.max(0, Math.trunc(radius)),
  };
}

export function normalizeSpeakerLayoutPreset(raw: unknown): string {
  const key = String(raw ?? "").trim().toLowerCase();
  if ((SPEAKER_LAYOUT_PRESETS as readonly string[]).includes(key)) return key;
  if (key in LEGACY_SPLIT_ALIASES) return LEGACY_SPLIT_ALIASES[key];
  return key || "divider";
}

export function isSpeakerLayoutPreset(raw: unknown): boolean {
  const norm = normalizeSpeakerLayoutPreset(raw);
  return (SPEAKER_LAYOUT_PRESETS as readonly string[]).includes(norm);
}

export function parseNormalizedBox(raw: unknown): NormalizedBox | null {
  if (!raw) return null;
  let coords: unknown[];
  if (Array.isArray(raw) && raw.length === 4) {
    coords = raw;
  } else if (typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    coords = [obj.x0, obj.y0, obj.x1, obj.y1];
  } else {
    return null;
  }
  const nums = coords.map((v) => Number(v));
  if (nums.some((n) => !Number.isFinite(n))) return null;
  const [x0, y0, x1, y1] = nums;
  if (!(x0 >= 0 && x0 < x1 && x1 <= 1 && y0 >= 0 && y0 < y1 && y1 <= 1)) return null;
  if (x1 - x0 < 0.05 || y1 - y0 < 0.05) return null;
  return {
    x0: roundDec(x0),
    y0: roundDec(y0),
    x1: roundDec(x1),
    y1: roundDec(y1),
  };
}

function stripEdgePunctuation(token: string): string {
  const stripSet = ".,!?;:'\"()[]{}—–-।॥/\\|•·";
  let start = 0;
  let end = token.length;
  while (start < end && stripSet.includes(token[start])) start += 1;
  while (end > start && stripSet.includes(token[end - 1])) end -= 1;
  return token.slice(start, end);
}

export function countUnicodeWords(text: string): number {
  const norm = (text || "").normalize("NFC").trim();
  if (!norm) return 0;
  let count = 0;
  for (const tok of norm.split(/\s+/)) {
    if (stripEdgePunctuation(tok)) count += 1;
  }
  return count;
}

export function shortenLabelToFit(label: string, maxChars: number): string {
  const norm = (label || "").normalize("NFC").trim();
  if (!norm) return "";
  const clusters = splitGraphemeClusters(norm);
  const cap = Math.max(2, Math.trunc(maxChars));
  if (clusters.length <= cap) return norm;
  return `${clusters.slice(0, Math.max(1, cap - 1)).join("").trimEnd()}…`;
}

// ---------------------------------------------------------------------------
// Crop window math (exact mirror of speaker_layouts.py)
// ---------------------------------------------------------------------------

export function computeSpeakerCropWindow(
  sourceAspect: number,
  targetAspect: number,
  params: Record<string, unknown>,
  progress: number,
): CropWindow {
  const srcAr = Number.isFinite(sourceAspect) && sourceAspect > 0 ? sourceAspect : targetAspect;
  const dstAr = Number.isFinite(targetAspect) && targetAspect > 0 ? targetAspect : 9 / 16;
  const p = clamp01(progress);
  const amount = clamp(safeFloat(params.zoom_amount, 0.05), 0, 0.35);
  const motion = String(params.motion ?? "none").trim().toLowerCase();
  const drift = motion === "drift_left" || motion === "drift_right";
  const zoom = drift
    ? 1 + Math.max(0.05, amount)
    : motion === "push_in"
      ? 1 + amount * p
      : motion === "pull_out"
        ? 1 + amount * (1 - p)
        : motion === "punch_in"
          ? 1 + amount
          : 1;
  const dx = drift ? 0.03 * (0.5 - p) * (motion === "drift_left" ? 1 : -1) : 0;
  const fitMode = String(params.fit_mode ?? "cover").trim().toLowerCase();
  const fitWidth = fitMode === "fit_width" || fitMode === "contain";
  const height = fitWidth ? Math.min(1, dstAr / srcAr) : 1;
  const top = fitWidth ? Math.min(1 - height, clamp01(safeFloat(params.fit_y_norm, 0.05))) : 0;

  const w = (fitWidth ? 1 : Math.min(1, dstAr / srcAr)) / zoom;
  const h = (fitWidth ? 1 : Math.min(1, srcAr / dstAr)) / zoom;
  const cx = safeFloat(params.crop_x ?? params.speaker_crop_x, 0.5);
  const cy = safeFloat(params.crop_y ?? params.speaker_crop_y, 0.5);
  const x = clamp(cx + dx - w / 2, 0, Math.max(0, 1 - w));
  const y = clamp(cy - h / 2, 0, Math.max(0, 1 - h));
  return {
    x: roundDec(x),
    y: roundDec(y),
    w: roundDec(w),
    h: roundDec(h),
    top: roundDec(top),
    height: roundDec(height),
    flip: Boolean(params.flip_x),
  };
}

function aspectFitBoxAround(
  box: NormalizedBox,
  srcAspect: number,
  dstAspect: number,
): NormalizedBox {
  const srcAr = Number.isFinite(srcAspect) && srcAspect > 0 ? srcAspect : 1;
  const dstAr = Number.isFinite(dstAspect) && dstAspect > 0 ? dstAspect : 1;
  const bw = box.x1 - box.x0;
  const bh = box.y1 - box.y0;
  const cx = (box.x0 + box.x1) / 2;
  const cy = (box.y0 + box.y1) / 2;
  const dispAr = (bw * srcAr) / Math.max(1e-6, bh);
  let nw: number;
  let nh: number;
  if (dispAr > dstAr) {
    nw = bw;
    nh = (nw * srcAr) / dstAr;
  } else {
    nh = bh;
    nw = (nh * dstAr) / srcAr;
  }
  if (nw > 1) {
    const scale = 1 / nw;
    nw = 1;
    nh = Math.min(1, nh * scale);
  }
  if (nh > 1) {
    const scale = 1 / nh;
    nh = 1;
    nw = Math.min(1, nw * scale);
  }
  const x0 = clamp(cx - nw / 2, 0, Math.max(0, 1 - nw));
  const y0 = clamp(cy - nh / 2, 0, Math.max(0, 1 - nh));
  return {
    x0: roundDec(x0),
    y0: roundDec(y0),
    x1: roundDec(x0 + nw),
    y1: roundDec(y0 + nh),
  };
}

export function computeAssetCropWindow(
  sourceAspect: number,
  targetAspect: number,
  options?: {
    focusBox?: NormalizedBox | null;
    closeupBox?: NormalizedBox | null;
    closeupProgress?: number;
    fitMode?: string;
  },
): CropWindow {
  const srcAr = Number.isFinite(sourceAspect) && sourceAspect > 0 ? sourceAspect : 1;
  const dstAr = Number.isFinite(targetAspect) && targetAspect > 0 ? targetAspect : 1;
  const mode = String(options?.fitMode ?? "contain").trim().toLowerCase();
  const cp = easeInOutCubic(clamp01(options?.closeupProgress ?? 0));
  const focusBox = options?.focusBox ?? null;
  const closeupBox = options?.closeupBox ?? null;

  let startBox: NormalizedBox;
  let endBox: NormalizedBox;
  if (mode === "cover") {
    const baseW = Math.min(1, dstAr / srcAr);
    const baseH = Math.min(1, srcAr / dstAr);
    const startCx = focusBox ? (focusBox.x0 + focusBox.x1) / 2 : 0.5;
    const startCy = focusBox ? (focusBox.y0 + focusBox.y1) / 2 : 0.5;
    const sx0 = clamp(startCx - baseW / 2, 0, Math.max(0, 1 - baseW));
    const sy0 = clamp(startCy - baseH / 2, 0, Math.max(0, 1 - baseH));
    startBox = { x0: sx0, y0: sy0, x1: sx0 + baseW, y1: sy0 + baseH };
    endBox = closeupBox && cp > 0 ? aspectFitBoxAround(closeupBox, srcAr, dstAr) : startBox;
  } else {
    startBox = focusBox ?? { x0: 0, y0: 0, x1: 1, y1: 1 };
    endBox = closeupBox && cp > 0 ? closeupBox : startBox;
  }

  const x0 = startBox.x0 + (endBox.x0 - startBox.x0) * cp;
  const y0 = startBox.y0 + (endBox.y0 - startBox.y0) * cp;
  const x1 = startBox.x1 + (endBox.x1 - startBox.x1) * cp;
  const y1 = startBox.y1 + (endBox.y1 - startBox.y1) * cp;
  const w = Math.max(0.05, x1 - x0);
  const h = Math.max(0.05, y1 - y0);

  let top = 0;
  let height = 1;
  if (mode !== "cover") {
    const dispAr = (w * srcAr) / h;
    height = Math.min(1, dstAr / Math.max(1e-6, dispAr));
    top = (1 - height) / 2;
  }

  return {
    x: roundDec(x0),
    y: roundDec(y0),
    w: roundDec(w),
    h: roundDec(h),
    top: roundDec(top),
    height: roundDec(height),
    flip: false,
  };
}

// ---------------------------------------------------------------------------
// Recap reading time & mask descriptor validation
// ---------------------------------------------------------------------------

export function computeRecapReadingTime(
  title: string,
  items: string[],
  options?: {
    cta?: string;
    sceneDurationSec?: number;
    wpm?: number;
    baseSec?: number;
    perItemPauseSec?: number;
    minSec?: number;
    maxSec?: number;
  },
): RecapReadingTime {
  const safeWpm = clamp(safeFloat(options?.wpm, DEFAULT_WPM), 80, 320);
  const safeBase = clamp(safeFloat(options?.baseSec, DEFAULT_RECAP_BASE_SEC), 0, 5);
  const safePause = clamp(safeFloat(options?.perItemPauseSec, DEFAULT_RECAP_ITEM_PAUSE_SEC), 0, 2);
  const safeMin = clamp(safeFloat(options?.minSec, DEFAULT_RECAP_MIN_SEC), 1, 30);
  const safeMax = Math.max(safeMin, clamp(safeFloat(options?.maxSec, DEFAULT_RECAP_MAX_SEC), safeMin, 60));
  const dur = Math.max(0, safeFloat(options?.sceneDurationSec, 0));
  const cta = options?.cta ?? "";

  const wordCount =
    countUnicodeWords(title) +
    items.reduce((sum, item) => sum + countUnicodeWords(item), 0) +
    countUnicodeWords(cta);
  const raw = safeBase + (wordCount / safeWpm) * 60 + Math.max(0, items.length - 1) * safePause;
  const rawRounded = roundHalfUp(raw * 100) / 100;
  const recommended = clamp(rawRounded, safeMin, safeMax);
  const sufficient = dur + 0.05 >= recommended;
  const deficit = sufficient ? 0 : roundHalfUp((recommended - dur) * 100) / 100;
  const labelSecs = Math.max(1, Math.ceil(recommended - 1e-9));
  return {
    word_count: wordCount,
    wpm: safeWpm,
    raw_reading_sec: rawRounded,
    recommended_duration_sec: recommended,
    scene_duration_sec: roundDec(dur, 3),
    sufficient_reading_time: sufficient,
    deficit_sec: deficit,
    reading_time_label: `${labelSecs}s read`,
  };
}

export function validateSuppliedMaskDescriptor(
  maskAssetId: string | null,
  hasAsset: boolean,
  descriptor?: MaskDescriptor | null,
  explicitValidFlag?: unknown,
): MaskValidationResult {
  if (!maskAssetId || !hasAsset) {
    return { valid: false, reason: "missing_mask_asset", foreground_fraction: 0, width: 0, height: 0 };
  }
  if (descriptor) {
    if (descriptor.valid === false) {
      return {
        valid: false,
        reason: descriptor.reason ?? "invalid_mask_asset",
        foreground_fraction: descriptor.foreground_fraction ?? 0,
        width: descriptor.width ?? 0,
        height: descriptor.height ?? 0,
      };
    }
    const w = descriptor.width ?? 0;
    const h = descriptor.height ?? 0;
    if (w < MIN_MASK_DIM || h < MIN_MASK_DIM) {
      return { valid: false, reason: "degenerate_mask_size", foreground_fraction: 0, width: w, height: h };
    }
    if (descriptor.is_matte === false) {
      return { valid: false, reason: "non_matte_rgb_mask", foreground_fraction: 0, width: w, height: h };
    }
    if (!descriptor.has_alpha && !descriptor.is_grayscale) {
      return { valid: false, reason: "unsupported_mask_mode", foreground_fraction: 0, width: w, height: h };
    }
    if (descriptor.min_value !== undefined && descriptor.max_value !== undefined) {
      if (descriptor.max_value === 0) {
        return { valid: false, reason: "empty_mask", foreground_fraction: 0, width: w, height: h };
      }
      if (descriptor.min_value === 255) {
        return { valid: false, reason: "solid_mask", foreground_fraction: 1, width: w, height: h };
      }
      if (descriptor.min_value === descriptor.max_value) {
        return {
          valid: false,
          reason: "uniform_mask",
          foreground_fraction: descriptor.min_value / 255,
          width: w,
          height: h,
        };
      }
    }
    if (descriptor.foreground_fraction !== undefined) {
      if (descriptor.foreground_fraction < MIN_MASK_FG_FRACTION) {
        return {
          valid: false,
          reason: "mask_too_small",
          foreground_fraction: descriptor.foreground_fraction,
          width: w,
          height: h,
        };
      }
      if (descriptor.foreground_fraction > MAX_MASK_FG_FRACTION) {
        return {
          valid: false,
          reason: "mask_covers_frame",
          foreground_fraction: descriptor.foreground_fraction,
          width: w,
          height: h,
        };
      }
    }
    if (
      descriptor.valid === true ||
      (descriptor.min_value !== undefined &&
        descriptor.max_value !== undefined &&
        descriptor.foreground_fraction !== undefined)
    ) {
      return {
        valid: true,
        reason: null,
        foreground_fraction: roundDec(descriptor.foreground_fraction ?? 0.5, 4),
        width: w,
        height: h,
      };
    }
  }
  if (explicitValidFlag === true) {
    return { valid: true, reason: null, foreground_fraction: 0.5, width: BASE_WIDTH, height: BASE_HEIGHT };
  }
  // Fail-closed: never assume an unverified asset is a valid matte.
  return { valid: false, reason: "mask_unverified", foreground_fraction: 0, width: 0, height: 0 };
}

// ---------------------------------------------------------------------------
// Chapter tabs resolver (exact mirror of speaker_layouts.py)
// ---------------------------------------------------------------------------

export function resolveChapterTabs(
  rawTabs: unknown,
  t: number,
  totalDuration: number,
  frameW: number,
  frameH: number,
  palette?: Partial<UnifiedPaletteLike> | null,
  options?: {
    yNorm?: number;
    maxTabs?: number;
    activeIndexOverride?: number | null;
  },
): ChapterTabsState | null {
  if (!Array.isArray(rawTabs) || rawTabs.length === 0) return null;
  const cleaned: Array<{ id: string; label: string; start: number | null; end: number | null }> = [];
  rawTabs.forEach((item, idx) => {
    if (typeof item === "string" && item.trim()) {
      cleaned.push({ id: `ch_${idx + 1}`, label: item.trim(), start: null, end: null });
    } else if (item && typeof item === "object") {
      const obj = item as Record<string, unknown>;
      const label = String(obj.label ?? obj.title ?? "").trim();
      if (!label) return;
      const startV = obj.start !== undefined && obj.start !== null ? safeFloat(obj.start, -1) : null;
      const endV = obj.end !== undefined && obj.end !== null ? safeFloat(obj.end, -1) : null;
      cleaned.push({
        id: String(obj.id || `ch_${idx + 1}`),
        label,
        start: startV !== null && startV >= 0 ? startV : null,
        end: endV !== null && endV >= 0 ? endV : null,
      });
    }
  });
  if (cleaned.length === 0) return null;

  const dur = Math.max(0.001, safeFloat(totalDuration, cleaned.length));
  const stepSpan = dur / cleaned.length;
  const entries = cleaned.map((c, idx) => {
    const s = c.start !== null ? c.start : idx * stepSpan;
    const nextStart = idx + 1 < cleaned.length ? cleaned[idx + 1].start : null;
    let e =
      c.end !== null && c.end > s
        ? c.end
        : nextStart !== null && nextStart > s
          ? nextStart
          : Math.min(dur, s + stepSpan);
    if (e <= s) e = s + Math.max(0.2, stepSpan);
    return { id: c.id, label: c.label, start: roundDec(s, 3), end: roundDec(e, 3) };
  });

  let activeIdx = 0;
  if (options?.activeIndexOverride !== undefined && options.activeIndexOverride !== null) {
    activeIdx = Math.max(0, Math.min(entries.length - 1, Math.trunc(options.activeIndexOverride)));
  } else {
    for (let idx = 0; idx < entries.length; idx++) {
      const ent = entries[idx];
      if (t >= ent.start) activeIdx = idx;
      if (t >= ent.start && t < ent.end) {
        activeIdx = idx;
        break;
      }
    }
  }

  const cap = Math.max(1, Math.min(6, Math.trunc(options?.maxTabs ?? DEFAULT_MAX_CHAPTER_TABS)));
  const winStart =
    entries.length <= cap ? 0 : Math.max(0, Math.min(entries.length - cap, activeIdx - Math.floor(cap / 2)));
  const windowEntries = entries.slice(winStart, winStart + cap);

  const scaleX = frameW / BASE_WIDTH;
  const scaleY = frameH / BASE_HEIGHT;
  const padX = 40 * scaleX;
  const gap = 10 * scaleX;
  const barH = Math.max(36, 56 * scaleY);
  const safeY = clamp(safeFloat(options?.yNorm, 0.052), 0.035, 0.14);
  const barY = safeY * frameH;
  const barW = Math.max(100, frameW - padX * 2);
  const barRect = makeRect(padX, barY, barW, barH, frameW, frameH, roundHalfUp(barH / 2));

  const tabW = (barW - gap * (windowEntries.length - 1)) / windowEntries.length;
  const maxChars = Math.max(5, Math.min(18, roundHalfUp(tabW / Math.max(10, 15 * scaleX))));

  const pal: UnifiedPaletteLike = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const activeBg = pal.paper;
  const activeText = pickReadableText(activeBg, pal.ink, DARK_FALLBACK_HEX);
  const inactiveBg = mixHex(pal.dark, "#000000", 0.25);
  const inactiveText = pickReadableText(inactiveBg, pal.ink, pal.light_text);
  const progressFill = contrastRatio(pal.accent, activeText) >= 3.0 ? pal.accent : pal.primary;

  const tabs: ChapterTabItem[] = windowEntries.map((ent, offset) => {
    const realIdx = winStart + offset;
    const tx = padX + offset * (tabW + gap);
    const rect = makeRect(tx, barY, tabW, barH, frameW, frameH, roundHalfUp(barH / 2));
    const active = realIdx === activeIdx;
    const completed = realIdx < activeIdx;
    const progress = completed ? 1 : active ? clamp01((t - ent.start) / Math.max(0.001, ent.end - ent.start)) : 0;
    return {
      index: realIdx,
      tab_id: ent.id,
      label: ent.label,
      display_label: shortenLabelToFit(ent.label, maxChars),
      start: ent.start,
      end: ent.end,
      active,
      completed,
      progress: roundDec(progress, 4),
      rect,
    };
  });

  return {
    y_norm: roundDec(safeY),
    bar_rect: barRect,
    active_index: activeIdx,
    total_chapters: entries.length,
    tabs,
    active_bg: activeBg,
    active_text: activeText,
    inactive_bg: inactiveBg,
    inactive_text: inactiveText,
    progress_fill: progressFill,
  };
}

// ---------------------------------------------------------------------------
// Palette & speaker parameter helpers
// ---------------------------------------------------------------------------

function resolveColors(
  params: Record<string, unknown>,
  palette: UnifiedPaletteLike,
): ResolvedColors {
  const rawSurface = String(params.surface ?? "primary").trim().toLowerCase();
  const surfaceKey = rawSurface === "paper" || rawSurface === "dark" ? rawSurface : "primary";
  const base = resolveSurfaceColors(surfaceKey, palette);
  const accentOverride = params.accent_color
    ? resolvePaletteToken(params.accent_color, base.accent, palette)
    : base.accent;
  const borderHex = params.border_color
    ? resolvePaletteToken(params.border_color, accentOverride, palette)
    : accentOverride;
  const dividerHex = params.divider_color
    ? resolvePaletteToken(params.divider_color, accentOverride, palette)
    : accentOverride;
  const panelBg = surfaceKey !== "paper" ? palette.paper : palette.dark;
  const panelText = pickReadableText(panelBg, palette.ink, palette.light_text);
  const readableText =
    contrastRatio(base.bg, base.text) >= 4.5
      ? base.text
      : pickReadableText(base.bg, palette.ink, palette.light_text);
  return {
    bg: base.bg,
    text: readableText,
    accent: accentOverride,
    muted: palette.muted_text,
    border: borderHex,
    divider: dividerHex,
    panel_bg: panelBg,
    panel_text: panelText,
  };
}

function mergeSpeakerParams(
  params: Record<string, unknown>,
  cam: UnifiedCameraSegment | undefined,
): Record<string, unknown> {
  const merged: Record<string, unknown> = {};
  if (cam) {
    merged.crop_x = cam.crop_x;
    merged.crop_y = cam.crop_y;
    merged.flip_x = cam.flip_x;
    merged.motion = cam.motion;
    merged.zoom_amount = cam.zoom_amount;
    merged.fit_mode = cam.fit_mode;
    merged.fit_y_norm = cam.fit_y_norm;
    merged.caption_y = cam.caption_y;
  }
  Object.assign(merged, params);
  if ("speaker_crop_x" in params && !("crop_x" in params)) {
    merged.crop_x = params.speaker_crop_x;
  }
  if ("speaker_crop_y" in params && !("crop_y" in params)) {
    merged.crop_y = params.speaker_crop_y;
  }
  return merged;
}

function buildFallback(args: {
  preset: string;
  requestedPreset: string;
  reason: string;
  frameW: number;
  frameH: number;
  sourceAspect: number;
  spkParams: Record<string, unknown>;
  prog: number;
  colors: ResolvedColors;
  chapterBar: ChapterTabsState | null;
  assetsMissing: string[];
  hideCaptions: boolean;
  captionYNorm: number;
  keywordState?: MaskedKeywordState | null;
  maskReason?: string | null;
}): ResolvedSpeakerLayout {
  return {
    preset: args.preset,
    requested_preset: args.requestedPreset,
    render_mode: "speaker_camera",
    frame_width: args.frameW,
    frame_height: args.frameH,
    fallback_applied: true,
    fallback_reason: args.reason,
    assets_used: [],
    assets_missing: args.assetsMissing,
    mask_applied: false,
    mask_space: null,
    mask_reason: args.maskReason ?? null,
    layer_order: args.chapterBar ? ["speaker_bg", "chapter_tabs"] : ["speaker_bg"],
    speaker_rect: makeRect(0, 0, args.frameW, args.frameH, args.frameW, args.frameH),
    speaker_crop: computeSpeakerCropWindow(
      args.sourceAspect,
      args.frameW / Math.max(1, args.frameH),
      args.spkParams,
      args.prog,
    ),
    visual_rect: null,
    visual_crop: null,
    divider_rect: null,
    inset_shape: null,
    inset_border_px: 0,
    entry_slide_px: 0,
    entry_opacity: 1,
    pip_label: "",
    visual_kicker: "",
    visual_hero: "",
    speaker_label: "",
    visual_label: "",
    step_state: null,
    keyword_state: args.keywordState ?? null,
    chapter_bar: args.chapterBar,
    recap_state: null,
    caption_y_norm: roundDec(args.captionYNorm, 4),
    hide_captions: args.hideCaptions,
    colors: args.colors,
  };
}

// ---------------------------------------------------------------------------
// Main deterministic layout resolver (exact mirror of Python)
// ---------------------------------------------------------------------------

export function resolveSpeakerLayoutState(
  timeline: UnifiedTimeline,
  scene: UnifiedScene,
  t: number,
  options?: ResolveSpeakerLayoutOptions,
): ResolvedSpeakerLayout {
  const p = { ...(scene.params ?? {}) };
  const fw = Math.max(1, Math.trunc(timeline.width || BASE_WIDTH));
  const fh = Math.max(1, Math.trunc(timeline.height || BASE_HEIGHT));
  const scaleX = fw / BASE_WIDTH;
  const scaleY = fh / BASE_HEIGHT;
  const pal: UnifiedPaletteLike = {
    ...DEFAULT_UNIFIED_PALETTE,
    ...(timeline.art_direction?.palette ?? {}),
  };
  const heroScale = safeFloat(timeline.art_direction?.typography?.hero_scale, 1);
  const colors = resolveColors(p, pal);

  const requestedPreset = String(p.speaker_layout ?? p.layout ?? "divider");
  const preset = normalizeSpeakerLayoutPreset(requestedPreset);
  const rel = Math.max(0, safeFloat(t, scene.start) - scene.start);
  const dur = Math.max(0.001, scene.end - scene.start);
  const prog = clamp01(rel / dur);
  const entry = easeOutCubic(rel * 5);
  const entrySlide = roundHalfUp(22 * scaleY * (1 - entry));

  const cam = (timeline.camera_tracks ?? []).find((seg) => t >= seg.start && t < seg.end);
  const spkParams = mergeSpeakerParams(p, cam);
  const srcAr =
    options?.sourceAspect && Number.isFinite(options.sourceAspect) && options.sourceAspect > 0
      ? options.sourceAspect
      : fw / fh;
  const hideCaptions = Boolean(p.hide_captions);
  const defaultCapY = safeFloat(p.caption_y ?? cam?.caption_y, 0.695);

  const assetsMap = timeline.assets ?? {};
  const hasAsset = (aid: string): boolean => {
    if (!aid || !(aid in assetsMap)) return false;
    if (options?.assetAvailability) {
      return Boolean(options.assetAvailability[aid]);
    }
    return true;
  };
  const getAssetAr = (aid: string, fallback = 16 / 9): number => {
    const v = options?.assetAspects?.[aid];
    return v !== undefined && Number.isFinite(v) && v > 0 ? v : fallback;
  };

  const rawChapters =
    p.chapter_tabs !== undefined ? p.chapter_tabs : timeline.metadata?.chapter_tabs;
  const chapterBar = resolveChapterTabs(rawChapters, t, timeline.duration, fw, fh, pal, {
    yNorm: safeFloat(p.chapter_tabs_y_norm, 0.052),
    maxTabs: safeInt(p.chapter_max_tabs, DEFAULT_MAX_CHAPTER_TABS),
    activeIndexOverride:
      p.chapter_active_index !== undefined && p.chapter_active_index !== null
        ? safeInt(p.chapter_active_index, 0)
        : null,
  });
  const topSafeNorm = chapterBar ? 0.105 : 0.05;

  const visualKicker = String(p.kicker ?? "").trim();
  const visualHero = String(p.hero ?? "").trim();
  const speakerLabel = String(p.speaker_label ?? "").trim();
  const visualLabel = String(p.visual_label ?? "").trim();
  const pipLabel = String(p.pip_label ?? "").trim();

  // 1. anchored_screen_steps
  if (preset === "anchored_screen_steps") {
    const rawSteps = Array.isArray(p.screen_steps) ? p.screen_steps : [];
    const validRaw: Array<Record<string, unknown> & { asset_id: string }> = [];
    const skipped: string[] = [];
    rawSteps.forEach((item, idx) => {
      let obj: Record<string, unknown>;
      let aid: string;
      if (typeof item === "string") {
        aid = item.trim();
        obj = { asset_id: aid, label: `Step ${idx + 1}` };
      } else if (item && typeof item === "object") {
        obj = { ...(item as Record<string, unknown>) };
        aid = String(obj.asset_id ?? "").trim();
      } else {
        return;
      }
      if (hasAsset(aid)) validRaw.push({ ...obj, asset_id: aid });
      else if (aid) skipped.push(aid);
    });

    if (validRaw.length === 0) {
      return buildFallback({
        preset,
        requestedPreset,
        reason: "missing_screen_steps",
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: skipped,
        hideCaptions,
        captionYNorm: defaultCapY,
      });
    }

    const speakerOnTop = String(p.speaker_position ?? "bottom").trim().toLowerCase() === "top";
    const splitRatio = clamp(safeFloat(p.split_ratio, 0.56), 0.38, 0.68);
    const divThick = roundHalfUp(clamp(safeFloat(p.divider_thickness, 6), 2, 20) * scaleY);
    const padX = 38 * scaleX;

    let spkRect: LayoutRect;
    let divRect: LayoutRect;
    let visRect: LayoutRect;
    let progBarRect: LayoutRect;
    let capY: number;

    if (speakerOnTop) {
      const spkH = roundHalfUp(fh * (1 - splitRatio));
      const scrH = fh - spkH;
      spkRect = makeRect(0, 0, fw, spkH, fw, fh);
      divRect = makeRect(0, spkH - divThick / 2, fw, divThick, fw, fh);
      const padTop = 24 * scaleY;
      const padBot = 68 * scaleY;
      visRect = makeRect(
        padX,
        spkH + padTop,
        fw - padX * 2,
        Math.max(120, scrH - padTop - padBot),
        fw,
        fh,
        roundHalfUp(22 * scaleX),
      );
      progBarRect = makeRect(
        padX,
        fh - 48 * scaleY,
        fw - padX * 2,
        Math.max(14, 14 * scaleY),
        fw,
        fh,
        roundHalfUp(7 * scaleY),
      );
      capY = safeFloat(p.caption_y, 0.33);
    } else {
      const scrH = roundHalfUp(fh * splitRatio);
      spkRect = makeRect(0, scrH, fw, fh - scrH, fw, fh);
      divRect = makeRect(0, scrH - divThick / 2, fw, divThick, fw, fh);
      const padTop = fh * topSafeNorm;
      const padBot = 54 * scaleY;
      visRect = makeRect(
        padX,
        padTop,
        fw - padX * 2,
        Math.max(120, scrH - padTop - padBot),
        fw,
        fh,
        roundHalfUp(22 * scaleX),
      );
      progBarRect = makeRect(
        padX,
        scrH - 36 * scaleY,
        fw - padX * 2,
        Math.max(12, 12 * scaleY),
        fw,
        fh,
        roundHalfUp(6 * scaleY),
      );
      capY = safeFloat(p.caption_y, 0.855);
    }

    const nSteps = validRaw.length;
    const explicitStarts = validRaw.map((st) =>
      st.at_rel !== undefined && st.at_rel !== null ? safeFloat(st.at_rel, -1) : null,
    );
    const starts = explicitStarts.every((s): s is number => s !== null && s >= 0)
      ? explicitStarts.map((s) => Math.min(dur - 0.05, Math.max(0, s)))
      : Array.from({ length: nSteps }, (_, idx) => (idx * dur) / nSteps);

    const payoffEnabled = p.payoff_closeup !== false;
    const explicitPayoffIdx = validRaw.findIndex((st) => Boolean(st.is_payoff));
    const payoffIdx = explicitPayoffIdx >= 0 ? explicitPayoffIdx : payoffEnabled ? nSteps - 1 : -1;

    const steps: ScreenStepItemState[] = validRaw.map((st, idx) => {
      const sRel = starts[idx];
      let eRel = idx + 1 < nSteps && starts[idx + 1] > sRel ? starts[idx + 1] : dur;
      if (eRel <= sRel) eRel = Math.min(dur, sRel + Math.max(0.1, dur / nSteps));
      const isPayoff = payoffEnabled && idx === payoffIdx;
      const fBox = parseNormalizedBox(st.focus_box);
      let cBox = parseNormalizedBox(st.closeup_box);
      if (isPayoff && !cBox) {
        cBox = {
          x0: DEFAULT_CLOSEUP_BOX[0],
          y0: DEFAULT_CLOSEUP_BOX[1],
          x1: DEFAULT_CLOSEUP_BOX[2],
          y1: DEFAULT_CLOSEUP_BOX[3],
        };
      }
      return {
        index: idx,
        asset_id: st.asset_id,
        label: String(st.label ?? `Step ${idx + 1}`).trim(),
        caption: String(st.caption ?? "").trim(),
        start_rel: roundDec(sRel, 3),
        end_rel: roundDec(eRel, 3),
        is_payoff: isPayoff,
        fit_mode: String(st.fit_mode ?? p.screen_fit_mode ?? "contain").trim().toLowerCase(),
        focus_box: fBox,
        closeup_box: cBox,
      };
    });

    let activeStep = steps[0];
    for (const st of steps) {
      if (rel >= st.start_rel) activeStep = st;
    }
    const stepDur = Math.max(0.05, activeStep.end_rel - activeStep.start_rel);
    const stepProg = clamp01((rel - activeStep.start_rel) / stepDur);

    const inPayoff = activeStep.is_payoff && activeStep.closeup_box !== null;
    let payoffProg = 0;
    if (inPayoff) {
      const payoffDelay = safeFloat(p.payoff_delay_rel, Math.min(0.35, stepDur * 0.22));
      const payoffRamp = safeFloat(p.payoff_ramp_sec, Math.min(0.65, Math.max(0.25, stepDur * 0.45)));
      payoffProg = clamp01((rel - activeStep.start_rel - payoffDelay) / Math.max(0.1, payoffRamp));
    }

    const stepCrop = computeAssetCropWindow(
      getAssetAr(activeStep.asset_id, 16 / 9),
      visRect.w / Math.max(1, visRect.h),
      {
        focusBox: activeStep.focus_box,
        closeupBox: inPayoff ? activeStep.closeup_box : null,
        closeupProgress: payoffProg,
        fitMode: activeStep.fit_mode,
      },
    );
    const spkCrop = computeSpeakerCropWindow(srcAr, spkRect.w / Math.max(1, spkRect.h), spkParams, prog);

    let activeFocusRect: LayoutRect | null = null;
    if (inPayoff && activeStep.closeup_box) {
      const cb = activeStep.closeup_box;
      const fx = visRect.x + ((cb.x0 - stepCrop.x) / Math.max(1e-4, stepCrop.w)) * visRect.w;
      const fy =
        visRect.y +
        stepCrop.top * visRect.h +
        ((cb.y0 - stepCrop.y) / Math.max(1e-4, stepCrop.h)) * (stepCrop.height * visRect.h);
      const fwBox = ((cb.x1 - cb.x0) / Math.max(1e-4, stepCrop.w)) * visRect.w;
      const fhBox = ((cb.y1 - cb.y0) / Math.max(1e-4, stepCrop.h)) * (stepCrop.height * visRect.h);
      const cx0 = clamp(fx, visRect.x, visRect.x + visRect.w - 4);
      const cy0 = clamp(fy, visRect.y, visRect.y + visRect.h - 4);
      const cx1 = clamp(fx + fwBox, cx0 + 4, visRect.x + visRect.w);
      const cy1 = clamp(fy + fhBox, cy0 + 4, visRect.y + visRect.h);
      activeFocusRect = makeRect(cx0, cy0, cx1 - cx0, cy1 - cy0, fw, fh, roundHalfUp(14 * scaleX));
    }

    const layers = ["screen_step", "speaker_anchored", "divider"];
    if (chapterBar) layers.push("chapter_tabs");

    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "anchored_screen_steps",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: skipped.length > 0,
      fallback_reason: skipped.length > 0 ? "partial_missing_screen_steps" : null,
      assets_used: steps.map((st) => st.asset_id),
      assets_missing: skipped,
      mask_applied: false,
      mask_space: null,
      mask_reason: null,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: visRect,
      visual_crop: stepCrop,
      divider_rect: divRect,
      inset_shape: null,
      inset_border_px: roundHalfUp(4 * scaleX),
      entry_slide_px: 0,
      entry_opacity: 1,
      pip_label: "",
      visual_kicker: visualKicker,
      visual_hero: visualHero,
      speaker_label: speakerLabel,
      visual_label: visualLabel || activeStep.label,
      step_state: {
        total_steps: nSteps,
        active_index: activeStep.index,
        active_step: activeStep,
        step_progress: roundDec(stepProg, 4),
        in_payoff: inPayoff,
        payoff_progress: roundDec(payoffProg, 4),
        payoff_label: String(p.payoff_label ?? "PAYOFF").trim(),
        payoff_box: inPayoff ? activeStep.closeup_box : null,
        skipped_asset_ids: skipped,
        steps,
        progress_bar_rect: progBarRect,
        step_crop: stepCrop,
        active_focus_rect: activeFocusRect,
      },
      keyword_state: null,
      chapter_bar: chapterBar,
      recap_state: null,
      caption_y_norm: roundDec(capY, 4),
      hide_captions: hideCaptions,
      colors,
    };
  }

  // 2. presenter_inset
  if (preset === "presenter_inset") {
    const aid = String(p.asset_id ?? p.visual_asset_id ?? "").trim();
    if (!hasAsset(aid)) {
      return buildFallback({
        preset,
        requestedPreset,
        reason: "missing_visual_asset",
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: aid ? [aid] : [],
        hideCaptions,
        captionYNorm: defaultCapY,
      });
    }

    const rawCorner = String(p.inset_corner ?? "bottom_right").trim().toLowerCase();
    const corner = VALID_CORNERS.has(rawCorner) ? rawCorner : "bottom_right";
    const rawShape = String(p.inset_shape ?? "rounded").trim().toLowerCase();
    const shape = VALID_INSET_SHAPES.has(rawShape) ? rawShape : "rounded";

    const marginX = 48 * scaleX;
    const marginTop = fh * (chapterBar ? 0.115 : 0.065);
    const marginBot = fh * 0.115;

    let iw: number;
    let ih: number;
    let radius: number;
    if (shape === "circle") {
      const size = fw * clamp(safeFloat(p.inset_size_norm, 0.27), 0.18, 0.4);
      iw = size;
      ih = size;
      radius = roundHalfUp(size / 2);
    } else if (shape === "portrait") {
      iw = fw * clamp(safeFloat(p.inset_w_norm, 0.31), 0.2, 0.44);
      ih = fh * clamp(safeFloat(p.inset_h_norm, 0.27), 0.16, 0.38);
      radius = roundHalfUp(20 * scaleX);
    } else {
      iw = fw * clamp(safeFloat(p.inset_w_norm, 0.285), 0.2, 0.44);
      ih = fh * clamp(safeFloat(p.inset_h_norm, 0.215), 0.15, 0.34);
      radius = roundHalfUp(28 * scaleX);
    }

    const ix = corner.includes("left") ? marginX : fw - marginX - iw;
    const iy = corner.includes("top") ? marginTop : fh - marginBot - ih;
    const spkRect = makeRect(ix, iy, iw, ih, fw, fh, radius);
    const visRect = makeRect(0, 0, fw, fh, fw, fh);

    const visCrop = computeAssetCropWindow(getAssetAr(aid, 16 / 9), fw / fh, {
      focusBox: parseNormalizedBox(p.focus_box),
      closeupBox: parseNormalizedBox(p.closeup_box),
      closeupProgress: p.closeup_box ? prog : 0,
      fitMode: String(p.visual_fit_mode ?? "contain").trim().toLowerCase(),
    });
    const spkCrop = computeSpeakerCropWindow(srcAr, spkRect.w / Math.max(1, spkRect.h), spkParams, prog);
    const capY = safeFloat(p.caption_y, corner.includes("top") ? 0.72 : 0.62);
    const layers = ["visual_bg", "speaker_inset"];
    if (chapterBar) layers.push("chapter_tabs");

    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "presenter_inset",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: false,
      fallback_reason: null,
      assets_used: [aid],
      assets_missing: [],
      mask_applied: false,
      mask_space: null,
      mask_reason: null,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: visRect,
      visual_crop: visCrop,
      divider_rect: null,
      inset_shape: shape,
      inset_border_px: Math.max(2, roundHalfUp(6 * scaleX)),
      entry_slide_px: entrySlide,
      entry_opacity: roundDec(entry, 4),
      pip_label: "",
      visual_kicker: visualKicker,
      visual_hero: visualHero,
      speaker_label: speakerLabel,
      visual_label: visualLabel,
      step_state: null,
      keyword_state: null,
      chapter_bar: chapterBar,
      recap_state: null,
      caption_y_norm: roundDec(capY, 4),
      hide_captions: hideCaptions,
      colors,
    };
  }

  // 3. divider
  if (preset === "divider") {
    const aid = String(p.asset_id ?? p.visual_asset_id ?? "").trim();
    const assetOk = hasAsset(aid);
    const allowTextSurface = p.allow_text_surface_fallback !== false;
    const hasPanelText = Boolean(visualKicker || visualHero);

    if (!assetOk && !(allowTextSurface && hasPanelText)) {
      return buildFallback({
        preset,
        requestedPreset,
        reason: "missing_visual_asset",
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: aid ? [aid] : [],
        hideCaptions,
        captionYNorm: defaultCapY,
      });
    }

    const rawOrient = String(p.orientation ?? "vertical").trim().toLowerCase();
    const orientation = VALID_DIVIDER_ORIENTATIONS.has(rawOrient) ? rawOrient : "vertical";
    const defaultOrder =
      requestedPreset.trim().toLowerCase() === "top_speaker_bottom_visual"
        ? "speaker_first"
        : "visual_first";
    const rawOrder = String(p.order ?? defaultOrder).trim().toLowerCase();
    const order = VALID_DIVIDER_ORDERS.has(rawOrder) ? rawOrder : "visual_first";
    const visualFirst = order === "visual_first";

    const splitRatio = clamp(safeFloat(p.split_ratio, 0.5), 0.3, 0.7);
    const divThick = roundHalfUp(
      clamp(safeFloat(p.divider_thickness, 6), 2, 20) * (orientation === "vertical" ? scaleY : scaleX),
    );

    let visRect: LayoutRect;
    let spkRect: LayoutRect;
    let divRect: LayoutRect;
    let capY: number;

    if (orientation === "horizontal") {
      const firstW = roundHalfUp(fw * splitRatio);
      const secondW = fw - firstW;
      if (visualFirst) {
        visRect = makeRect(0, 0, firstW, fh, fw, fh);
        spkRect = makeRect(firstW, 0, secondW, fh, fw, fh);
      } else {
        spkRect = makeRect(0, 0, firstW, fh, fw, fh);
        visRect = makeRect(firstW, 0, secondW, fh, fw, fh);
      }
      divRect = makeRect(firstW - divThick / 2, 0, divThick, fh, fw, fh);
      capY = safeFloat(p.caption_y, 0.72);
    } else {
      const topH = roundHalfUp(fh * splitRatio);
      const botH = fh - topH;
      if (visualFirst) {
        visRect = makeRect(0, 0, fw, topH, fw, fh);
        spkRect = makeRect(0, topH, fw, botH, fw, fh);
        capY = safeFloat(p.caption_y, 0.84);
      } else {
        spkRect = makeRect(0, 0, fw, topH, fw, fh);
        visRect = makeRect(0, topH, fw, botH, fw, fh);
        capY = safeFloat(p.caption_y, 0.41);
      }
      divRect = makeRect(0, topH - divThick / 2, fw, divThick, fw, fh);
    }

    const visCrop = assetOk
      ? computeAssetCropWindow(getAssetAr(aid, 16 / 9), visRect.w / Math.max(1, visRect.h), {
          fitMode: String(p.visual_fit_mode ?? "cover").trim().toLowerCase(),
        })
      : null;
    const spkCrop = computeSpeakerCropWindow(srcAr, spkRect.w / Math.max(1, spkRect.h), spkParams, prog);
    const layers = visualFirst
      ? ["visual_panel", "speaker_panel", "divider"]
      : ["speaker_panel", "visual_panel", "divider"];
    if (chapterBar) layers.push("chapter_tabs");

    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "divider",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: !assetOk,
      fallback_reason: assetOk ? null : "missing_visual_asset_text_surface",
      assets_used: assetOk ? [aid] : [],
      assets_missing: assetOk ? [] : aid ? [aid] : [],
      mask_applied: false,
      mask_space: null,
      mask_reason: null,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: visRect,
      visual_crop: visCrop,
      divider_rect: divRect,
      inset_shape: null,
      inset_border_px: divThick,
      entry_slide_px: 0,
      entry_opacity: 1,
      pip_label: "",
      visual_kicker: visualKicker,
      visual_hero: visualHero,
      speaker_label: speakerLabel,
      visual_label: visualLabel,
      step_state: null,
      keyword_state: null,
      chapter_bar: chapterBar,
      recap_state: null,
      caption_y_norm: roundDec(capY, 4),
      hide_captions: hideCaptions,
      colors,
    };
  }

  // 4. pip
  if (preset === "pip") {
    const aid = String(p.pip_asset_id ?? p.asset_id ?? "").trim();
    if (!hasAsset(aid)) {
      return buildFallback({
        preset,
        requestedPreset,
        reason: "missing_pip_asset",
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: aid ? [aid] : [],
        hideCaptions,
        captionYNorm: defaultCapY,
      });
    }

    const rawCorner = String(p.pip_corner ?? "top_right").trim().toLowerCase();
    const corner = VALID_CORNERS.has(rawCorner) ? rawCorner : "top_right";
    const pw = fw * clamp(safeFloat(p.pip_w_norm, 0.36), 0.24, 0.46);
    const pipAr = clamp(safeFloat(p.pip_aspect, getAssetAr(aid, 4 / 3)), 0.5, 2.0);
    const ph = Math.min(fh * 0.3, pw / pipAr);

    const marginX = 48 * scaleX;
    const marginTop = fh * (chapterBar ? 0.115 : 0.065);
    const marginBot = fh * (hideCaptions ? 0.18 : 0.28);
    const px = corner.includes("left") ? marginX : fw - marginX - pw;
    const py = corner.includes("top") ? marginTop : fh - marginBot - ph;

    const spkRect = makeRect(0, 0, fw, fh, fw, fh);
    const visRect = makeRect(px, py, pw, ph, fw, fh, roundHalfUp(22 * scaleX));
    const spkCrop = computeSpeakerCropWindow(srcAr, fw / fh, spkParams, prog);
    const visCrop = computeAssetCropWindow(getAssetAr(aid, pipAr), visRect.w / Math.max(1, visRect.h), {
      fitMode: String(p.pip_fit_mode ?? "cover").trim().toLowerCase(),
    });
    const layers = ["speaker_bg", "pip_window"];
    if (chapterBar) layers.push("chapter_tabs");

    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "pip",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: false,
      fallback_reason: null,
      assets_used: [aid],
      assets_missing: [],
      mask_applied: false,
      mask_space: null,
      mask_reason: null,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: visRect,
      visual_crop: visCrop,
      divider_rect: null,
      inset_shape: "rounded",
      inset_border_px: Math.max(2, roundHalfUp(5 * scaleX)),
      entry_slide_px: entrySlide,
      entry_opacity: roundDec(entry, 4),
      pip_label: pipLabel,
      visual_kicker: visualKicker,
      visual_hero: visualHero,
      speaker_label: speakerLabel,
      visual_label: visualLabel,
      step_state: null,
      keyword_state: null,
      chapter_bar: chapterBar,
      recap_state: null,
      caption_y_norm: roundDec(defaultCapY, 4),
      hide_captions: hideCaptions,
      colors,
    };
  }

  // 5. masked_keyword (STRICTLY requires supplied verified mask)
  if (preset === "masked_keyword") {
    const keyword = String(p.keyword ?? p.hero ?? "").trim();
    const maskAssetId = String(p.mask_asset_id ?? "").trim() || null;
    const rawSpace = String(p.mask_space ?? "source").trim().toLowerCase();
    const maskSpace = VALID_MASK_SPACES.has(rawSpace) ? rawSpace : "source";
    const rawFallback = String(p.mask_fallback ?? "foreground_overlay").trim().toLowerCase();
    const fallbackPolicy = rawFallback === "speaker_only" ? "speaker_only" : "foreground_overlay";

    const spkRect = makeRect(0, 0, fw, fh, fw, fh);
    const spkCrop = computeSpeakerCropWindow(srcAr, fw / fh, spkParams, prog);

    if (!keyword) {
      return buildFallback({
        preset,
        requestedPreset,
        reason: "empty_keyword",
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: maskAssetId && !hasAsset(maskAssetId) ? [maskAssetId] : [],
        hideCaptions,
        captionYNorm: defaultCapY,
        maskReason: "empty_keyword",
      });
    }

    const maskCheck = validateSuppliedMaskDescriptor(
      maskAssetId,
      maskAssetId ? hasAsset(maskAssetId) : false,
      options?.maskDescriptor,
      p.mask_valid,
    );
    const kwColor = resolvePaletteToken(p.keyword_color ?? pal.accent, pal.accent, pal);

    if (maskCheck.valid && maskAssetId) {
      const kwY = clamp(safeFloat(p.keyword_y_norm, 0.25), 0.14, 0.55);
      const kwSz = roundHalfUp(clamp(safeFloat(p.keyword_size, 210), 72, 290) * heroScale * scaleX);
      const layers = ["speaker_bg", "keyword", "speaker_fg_masked"];
      if (chapterBar) layers.push("chapter_tabs");
      return {
        preset,
        requested_preset: requestedPreset,
        render_mode: "masked_keyword",
        frame_width: fw,
        frame_height: fh,
        fallback_applied: false,
        fallback_reason: null,
        assets_used: [maskAssetId],
        assets_missing: [],
        mask_applied: true,
        mask_space: maskSpace,
        mask_reason: null,
        layer_order: layers,
        speaker_rect: spkRect,
        speaker_crop: spkCrop,
        visual_rect: null,
        visual_crop: null,
        divider_rect: null,
        inset_shape: null,
        inset_border_px: 0,
        entry_slide_px: entrySlide,
        entry_opacity: roundDec(entry, 4),
        pip_label: "",
        visual_kicker: visualKicker,
        visual_hero: keyword,
        speaker_label: speakerLabel,
        visual_label: "",
        step_state: null,
        keyword_state: {
          keyword,
          mask_asset_id: maskAssetId,
          mask_applied: true,
          mask_space: maskSpace,
          mask_reason: null,
          keyword_y_norm: roundDec(kwY, 4),
          keyword_size_px: kwSz,
          keyword_color: kwColor,
          scrim_alpha: 0.22,
          fallback_policy: fallbackPolicy,
        },
        chapter_bar: chapterBar,
        recap_state: null,
        caption_y_norm: roundDec(defaultCapY, 4),
        hide_captions: hideCaptions,
        colors,
      };
    }

    const missingList = maskAssetId && !hasAsset(maskAssetId) ? [maskAssetId] : [];
    const reason = maskCheck.reason ?? "missing_mask_asset";
    if (fallbackPolicy === "speaker_only") {
      return buildFallback({
        preset,
        requestedPreset,
        reason,
        frameW: fw,
        frameH: fh,
        sourceAspect: srcAr,
        spkParams,
        prog,
        colors,
        chapterBar,
        assetsMissing: missingList,
        hideCaptions,
        captionYNorm: defaultCapY,
        maskReason: reason,
        keywordState: {
          keyword,
          mask_asset_id: maskAssetId,
          mask_applied: false,
          mask_space: maskSpace,
          mask_reason: reason,
          keyword_y_norm: roundDec(chapterBar ? 0.2 : 0.16, 4),
          keyword_size_px: 0,
          keyword_color: kwColor,
          scrim_alpha: 0,
          fallback_policy: fallbackPolicy,
        },
      });
    }

    const fbY = chapterBar ? 0.2 : 0.165;
    const fbSz = roundHalfUp(
      clamp(Math.min(safeFloat(p.keyword_size, 118), 118), 56, 128) * heroScale * scaleX,
    );
    const layers = ["speaker_bg", "scrim", "keyword"];
    if (chapterBar) layers.push("chapter_tabs");
    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "speaker_overlay_fallback",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: true,
      fallback_reason: reason,
      assets_used: [],
      assets_missing: missingList,
      mask_applied: false,
      mask_space: null,
      mask_reason: reason,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: null,
      visual_crop: null,
      divider_rect: null,
      inset_shape: null,
      inset_border_px: 0,
      entry_slide_px: entrySlide,
      entry_opacity: roundDec(entry, 4),
      pip_label: "",
      visual_kicker: visualKicker,
      visual_hero: keyword,
      speaker_label: speakerLabel,
      visual_label: "",
      step_state: null,
      keyword_state: {
        keyword,
        mask_asset_id: maskAssetId,
        mask_applied: false,
        mask_space: maskSpace,
        mask_reason: reason,
        keyword_y_norm: roundDec(fbY, 4),
        keyword_size_px: fbSz,
        keyword_color: kwColor,
        scrim_alpha: 0.58,
        fallback_policy: fallbackPolicy,
      },
      chapter_bar: chapterBar,
      recap_state: null,
      caption_y_norm: roundDec(defaultCapY, 4),
      hide_captions: hideCaptions,
      colors,
    };
  }

  // 6. recap
  if (preset === "recap") {
    const rawItems = p.items ?? p.bullets ?? p.points ?? [];
    const allItems: string[] = [];
    if (Array.isArray(rawItems)) {
      for (const item of rawItems) {
        let txt = "";
        if (item && typeof item === "object") {
          const obj = item as Record<string, unknown>;
          txt = String(obj.text ?? obj.label ?? "").trim();
        } else {
          txt = String(item ?? "").trim();
        }
        if (txt) allItems.push(txt);
      }
    }
    const maxItems = Math.max(1, Math.min(8, safeInt(p.max_items, DEFAULT_MAX_RECAP_ITEMS)));
    const items = allItems.slice(0, maxItems);
    const truncatedItems = Math.max(0, allItems.length - items.length);

    const title = String(p.title ?? p.hero ?? "Recap").trim();
    const kicker = String(p.kicker ?? "KEY TAKEAWAYS").trim();
    const cta = String(p.cta ?? "").trim();
    const showSpeaker = Boolean(p.show_speaker);

    const rt = computeRecapReadingTime(title, items, {
      cta,
      sceneDurationSec: dur,
      wpm: safeFloat(p.wpm, DEFAULT_WPM),
      baseSec: safeFloat(p.base_sec, DEFAULT_RECAP_BASE_SEC),
      perItemPauseSec: safeFloat(p.per_item_pause_sec, DEFAULT_RECAP_ITEM_PAUSE_SEC),
      minSec: safeFloat(p.min_reading_sec, DEFAULT_RECAP_MIN_SEC),
      maxSec: safeFloat(p.max_reading_sec, DEFAULT_RECAP_MAX_SEC),
    });
    const readingProgress = clamp01(rel / Math.max(0.001, rt.recommended_duration_sec));
    const revealWindow = Math.min(dur * 0.55, Math.max(0.35, rt.recommended_duration_sec * 0.35));
    const stepDt = revealWindow / Math.max(1, items.length);
    const bullets: RecapBulletState[] = items.map((text, idx) => {
      const appearAt = roundHalfUp(idx * stepDt * 1000) / 1000;
      const visible = rel >= appearAt;
      const bProg = visible ? easeOutCubic((rel - appearAt) * 5) : 0;
      return {
        index: idx,
        text,
        appear_at_rel: appearAt,
        visible,
        slide_px: roundHalfUp(20 * scaleY * (1 - bProg)),
        opacity: roundDec(bProg, 4),
      };
    });

    const cardX = 68 * scaleX;
    const cardY = fh * (chapterBar ? 0.145 : 0.115);
    const cardW = fw - cardX * 2;
    const cardH = fh * (chapterBar ? 0.71 : 0.74);
    const cardRect = makeRect(cardX, cardY, cardW, cardH, fw, fh, roundHalfUp(32 * scaleX));

    const spkRect = showSpeaker ? makeRect(0, 0, fw, fh, fw, fh) : null;
    const spkCrop = showSpeaker
      ? computeSpeakerCropWindow(srcAr, fw / fh, spkParams, prog)
      : null;
    const layers = showSpeaker ? ["speaker_bg", "recap_card"] : ["surface_bg", "recap_card"];
    if (chapterBar) layers.push("chapter_tabs");

    return {
      preset,
      requested_preset: requestedPreset,
      render_mode: "recap",
      frame_width: fw,
      frame_height: fh,
      fallback_applied: false,
      fallback_reason: null,
      assets_used: [],
      assets_missing: [],
      mask_applied: false,
      mask_space: null,
      mask_reason: null,
      layer_order: layers,
      speaker_rect: spkRect,
      speaker_crop: spkCrop,
      visual_rect: cardRect,
      visual_crop: null,
      divider_rect: null,
      inset_shape: "rounded",
      inset_border_px: Math.max(2, roundHalfUp(4 * scaleX)),
      entry_slide_px: 0,
      entry_opacity: 1,
      pip_label: "",
      visual_kicker: kicker,
      visual_hero: title,
      speaker_label: "",
      visual_label: "",
      step_state: null,
      keyword_state: null,
      chapter_bar: chapterBar,
      recap_state: {
        title,
        kicker,
        cta,
        ...rt,
        reading_progress: roundDec(readingProgress, 4),
        truncated_items: truncatedItems,
        show_speaker: showSpeaker,
        card_rect: cardRect,
        bullets,
      },
      caption_y_norm: roundDec(defaultCapY, 4),
      hide_captions: true,
      colors,
    };
  }

  return buildFallback({
    preset: "speaker_camera",
    requestedPreset,
    reason: "unknown_layout_preset",
    frameW: fw,
    frameH: fh,
    sourceAspect: srcAr,
    spkParams,
    prog,
    colors,
    chapterBar,
    assetsMissing: [],
    hideCaptions,
    captionYNorm: defaultCapY,
  });
}

// ---------------------------------------------------------------------------
// Preview CSS geometry helpers (so TSX renders exact exported coordinates)
// ---------------------------------------------------------------------------

export function rectToPercentStyle(rect: LayoutRect): {
  left: string;
  top: string;
  width: string;
  height: string;
  borderRadius: string;
} {
  return {
    left: `${rect.x_norm * 100}%`,
    top: `${rect.y_norm * 100}%`,
    width: `${rect.w_norm * 100}%`,
    height: `${rect.h_norm * 100}%`,
    borderRadius: rect.radius > 0 ? `${(100 * rect.radius) / BASE_WIDTH}cqw` : "0px",
  };
}

export function cropWindowToMediaStyle(crop: CropWindow): {
  width: string;
  height: string;
  left: string;
  top: string;
  transform?: string;
} {
  return {
    width: `${100 / Math.max(1e-4, crop.w)}%`,
    height: `${100 / Math.max(1e-4, crop.h)}%`,
    left: `${(-100 * crop.x) / Math.max(1e-4, crop.w)}%`,
    top: `${(-100 * crop.y) / Math.max(1e-4, crop.h)}%`,
    ...(crop.flip ? { transform: "scaleX(-1)" } : {}),
  };
}
