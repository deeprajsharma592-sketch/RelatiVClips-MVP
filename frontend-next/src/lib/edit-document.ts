/**
 * edit.json — the single source of truth shared by the server renderer and the
 * browser preview.
 *
 * The field definitions here mirror docs/AGENTIC_EDIT.md §0.1 exactly. This
 * module only *reads* the contract; it never invents server data. When a clip
 * has no server edit document yet, `buildDraftEditDocument()` produces a
 * provisional document that the UI labels as a local draft.
 */

import type { Clip } from "@/types";

export const EDIT_SCHEMA_VERSION = "1.0.0";
export const EDIT_CANVAS: [number, number] = [1080, 1920];

export type PrimaryStyleId = "p1" | "p2" | "p3";
export type LegacyStyleId = "hormozi" | "clean" | "karaoke" | "text-behind";
export type EditStyleId = PrimaryStyleId | LegacyStyleId;

export const PRIMARY_STYLE_IDS: readonly PrimaryStyleId[] = ["p1", "p2", "p3"] as const;
export const EDIT_STYLE_IDS: readonly EditStyleId[] = [
  "p1",
  "p2",
  "p3",
  "hormozi",
  "clean",
  "karaoke",
  "text-behind",
] as const;

export interface EditGradeOverrides {
  brightness?: number;
  contrast?: number;
  saturate?: number;
  css_brightness?: number;
  css_contrast?: number;
  css_saturate?: number;
  sat?: number;
  black?: number;
  white?: number;
  mean_l?: number;
  mean_b?: number;
  look?: string;
  tone?: string;
}

export interface BrollCutaway {
  id?: string;
  src: string;
  t0: number;
  t1: number;
  label?: string;
  mode?: "fullscreen" | "pip";
  muted?: boolean;
}

export interface EditGraphicReveal {
  slot: string;
  word_id?: string;
  t: number;
}

export interface EditGraphicMotion {
  in?: string;
  in_ms?: number;
  out?: string;
  out_ms?: number;
  stagger_ms?: number;
  stagger_per?: string;
  ease?: string;
  gsap_ease?: string;
  settle_s?: number;
  [key: string]: unknown;
}

export interface EditGraphicRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface EditGraphicCue {
  id: string;
  spec_id: string;
  kind?: "overlay" | "backdrop" | string;
  intent?: string;
  t0: number;
  t1: number;
  anchor?: string;
  box: EditGraphicRect;
  slots: Record<string, string>;
  reveals?: EditGraphicReveal[];
  motion?: EditGraphicMotion;
  variant?: "quiet" | "expressive";
  /** Optional treatment selection for explanatory primitives. */
  treatment?: "quiet" | "expressive" | string;
  /** Optional screenshot source/region/control for gfx_screen_magnifier. */
  asset?: string;
  region?: EditGraphicRect;
  control?: EditGraphicRect;
  magnifier?: {
    asset?: string;
    src?: string;
    region?: EditGraphicRect;
    control?: EditGraphicRect;
  };
  reason?: string;
  source?: string;
}

export interface EditStyleOverrides {
  style?: PrimaryStyleId;
  zoom_every_sec?: number[];
  punch_scale?: number;
  caption_anim?: string;
  grade?: EditGradeOverrides;
  broll_cutaways?: BrollCutaway[];
  /** Catalog graphic cues produced by the word-anchored direction pass. */
  graphics?: EditGraphicCue[];
  story_beats?: Record<string, unknown>[];
  graphics_source?: string;
  look?: string;
  density?: number;
  reduced_motion?: boolean;
  mute_decorative_sfx?: boolean;
  zoom?: {
    every_sec?: [number, number] | number[];
    punch_scale?: number;
    dur?: number;
  };
  cadence?: {
    punch_every_sec?: [number, number] | number[];
  };
}

export type LayoutType = "single_face" | "blur_fit" | "stack_2" | "stack_n" | "facecam_stack";
export type FxType = "shake" | "punch_zoom";
export type CaptionAnim =
  | "swipe_up"
  | "swipe_down"
  | "swipe_left"
  | "swipe_right"
  | "bounce_scale"
  | "blur_scale"
  | "pop";
export type HeroAnim =
  | "slam_scale"
  | "swipe_up"
  | "swipe_down"
  | "swipe_left"
  | "swipe_right"
  | "bounce_scale"
  | "blur_scale";

export interface EditKeyframe {
  /** Seconds, clip-relative. */
  t: number;
  /** Normalised [0,1] source-frame coordinates. */
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface EditCrop {
  track_id: number;
  keyframes: EditKeyframe[];
}

export interface EditLayoutSegment {
  t0: number;
  t1: number;
  type: LayoutType;
  crops: EditCrop[];
  /** Additive: facecam_stack scene placement (Agent 1). Default top. */
  scene?: { panel: "fit"; position: "top" | "bottom"; height_frac?: number };
}

export interface EditWord {
  w: string;
  t0: number;
  t1: number;
}

export interface EditCaption {
  t0: number;
  t1: number;
  words: EditWord[];
  emphasis: number[];
  anim: CaptionAnim;
  style?: string;
  y_pct?: number;
  pill_bg?: boolean;
}

export interface EditMatteQC {
  accepted: boolean;
  reason: string;
  mean_iou?: number;
  min_iou?: number;
  mean_area_ratio?: number;
  edge_touch_ratio?: number;
  side_top_edge_ratio?: number;
  face_coverage?: number;
  mask_to_face_ratio?: number;
  model?: string;
  sampled_frames: number;
  processing_seconds: number;
}

export interface EditMatteRange {
  t0: number;
  t1: number;
  enabled: boolean;
  matte_path?: string;
  cutout_path?: string;
  proxy_path?: string;
  content_hash?: string;
  qc: EditMatteQC;
}

export interface EditHeroText {
  t0: number;
  t1: number;
  word: string;
  anim: HeroAnim;
  color_idx: number;
  enabled: boolean;
  x_pct: number;
  y_pct: number;
  width_pct: number;
  occlusion?: number;
}

export interface EditFx {
  t: number;
  type: FxType;
  intensity: number;
  dur: number;
  seed: number;
}

export interface EditSfx {
  t: number;
  id: string;
  lufs: number;
}

export interface EditSource {
  path: string;
  sha256: string;
  proxy_path?: string;
}

export interface EditMeta {
  schema_version?: string;
  hashes?: Record<string, string>;
  niche?: string;
  style_reason?: string;
  style_overrides?: EditStyleOverrides;
  baked_layers?: EditLayer[] | Partial<Record<EditLayer, boolean>>;
  [key: string]: unknown;
}

export interface EditDocument {
  clip_id: string;
  fps: number;
  size: [number, number];
  duration: number;
  style?: EditStyleId;
  source?: EditSource;
  layout_segments: EditLayoutSegment[];
  captions: EditCaption[];
  matte_ranges: EditMatteRange[];
  hero_text: EditHeroText[];
  fx: EditFx[];
  sfx: EditSfx[];
  /** Additive, non-render diagnostics from the layout engine. */
  layout_diagnostics?: Record<string, unknown>;
  meta?: EditMeta;
}

export type EditLayer = "layout" | "captions" | "hero" | "fx" | "sfx";

export const LAYOUT_TYPES: LayoutType[] = ["single_face", "blur_fit", "stack_2", "stack_n", "facecam_stack"];
export const CAPTION_ANIMS: CaptionAnim[] = [
  "swipe_up",
  "swipe_down",
  "swipe_left",
  "swipe_right",
  "bounce_scale",
  "blur_scale",
  "pop",
];
export const HERO_ANIMS: HeroAnim[] = [
  "slam_scale",
  "swipe_up",
  "swipe_down",
  "swipe_left",
  "swipe_right",
  "bounce_scale",
  "blur_scale",
];

/** Stage names the backend may emit (docs/AGENTIC_EDIT.md §4). */
export const STAGE_NAMES = [
  "clip_selected",
  "transcribed",
  "layout_ready",
  "captions_ready",
  "matte_started",
  "hero_text_ready",
  "matte_ready",
  "fx_ready",
  "preview_ready",
  "render_done",
] as const;

export type StageName = (typeof STAGE_NAMES)[number];

export function isStageName(value: unknown): value is StageName {
  return typeof value === "string" && (STAGE_NAMES as readonly string[]).includes(value);
}

/** Which preview layers a stage unlocks. Everything else is untouched. */
export function layersForStage(stage: StageName): EditLayer[] {
  switch (stage) {
    case "layout_ready":
      return ["layout"];
    case "captions_ready":
      return ["captions"];
    case "hero_text_ready":
    case "matte_ready":
      return ["hero"];
    case "fx_ready":
      return ["fx", "sfx"];
    case "preview_ready":
    case "render_done":
      return ["layout", "captions", "hero", "fx", "sfx"];
    default:
      return [];
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function num(value: unknown, fallback: number): number {
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function bool(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function round(value: number, places = 4): number {
  const factor = 10 ** places;
  return Math.round(value * factor) / factor;
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function normalizeHex(value: unknown, fallback: string): string {
  return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value) ? value : fallback;
}

export function normalizeKeyframe(raw: unknown, warnings: string[]): EditKeyframe | null {
  if (!isRecord(raw)) return null;
  const t = num(raw.t, NaN);
  const x = num(raw.x, NaN);
  const y = num(raw.y, NaN);
  const w = num(raw.w, NaN);
  const h = num(raw.h, NaN);
  if (![t, x, y, w, h].every(Number.isFinite)) {
    warnings.push("layout: dropped a crop keyframe with non-numeric coordinates");
    return null;
  }
  const nx = clamp(x, 0, 1);
  const ny = clamp(y, 0, 1);
  let nw = clamp(w, 0, 1);
  let nh = clamp(h, 0, 1);
  if (nw <= 0 || nh <= 0) {
    warnings.push("layout: a crop keyframe had zero width/height; using a 2% minimum");
    nw = Math.max(nw, 0.02);
    nh = Math.max(nh, 0.02);
  }
  if (nx + nw > 1) nw = Math.max(0.02, 1 - nx);
  if (ny + nh > 1) nh = Math.max(0.02, 1 - ny);
  return { t: Math.max(0, round(t)), x: round(nx), y: round(ny), w: round(nw), h: round(nh) };
}

export function normalizeCrop(raw: unknown, warnings: string[]): EditCrop | null {
  if (!isRecord(raw)) return null;
  const keyframes = Array.isArray(raw.keyframes)
    ? raw.keyframes
        .map((keyframe) => normalizeKeyframe(keyframe, warnings))
        .filter((keyframe): keyframe is EditKeyframe => keyframe !== null)
        .sort((a, b) => a.t - b.t)
    : [];
  if (keyframes.length === 0) {
    warnings.push("layout: dropped a crop track with no valid keyframes");
    return null;
  }
  return { track_id: Math.max(1, Math.round(num(raw.track_id, 1))), keyframes };
}

export function normalizeSegment(raw: unknown, warnings: string[]): EditLayoutSegment | null {
  if (!isRecord(raw)) return null;
  const t0 = Math.max(0, num(raw.t0, NaN));
  const t1 = Math.max(0, num(raw.t1, NaN));
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) {
    warnings.push("layout: dropped a segment with a non-positive time range");
    return null;
  }
  const type = LAYOUT_TYPES.includes(raw.type as LayoutType) ? (raw.type as LayoutType) : "blur_fit";
  if (raw.type !== type) warnings.push(`layout: unknown layout type '${String(raw.type)}'; using blur_fit`);
  const crops = Array.isArray(raw.crops)
    ? raw.crops.map((crop) => normalizeCrop(crop, warnings)).filter((crop): crop is EditCrop => crop !== null)
    : [];
  const scene = isRecord(raw.scene)
    ? {
        panel: "fit" as const,
        position: raw.scene.position === "bottom" ? ("bottom" as const) : ("top" as const),
        ...(typeof raw.scene.height_frac === "number" && raw.scene.height_frac > 0 && raw.scene.height_frac < 1
          ? { height_frac: raw.scene.height_frac } : {}),
      }
    : undefined;
  return { t0: round(t0), t1: round(t1), type, crops, ...(scene ? { scene } : {}) };
}

export function normalizeWord(raw: unknown): EditWord | null {
  if (!isRecord(raw)) return null;
  const w = asString(raw.w).trim();
  const t0 = Math.max(0, num(raw.t0, NaN));
  const t1 = Math.max(0, num(raw.t1, NaN));
  if (!w || !Number.isFinite(t0) || !Number.isFinite(t1)) return null;
  return { w, t0: round(t0), t1: round(Math.max(t0 + 0.02, t1)) };
}

export function normalizeCaption(raw: unknown, warnings: string[]): EditCaption | null {
  if (!isRecord(raw)) return null;
  const t0 = Math.max(0, num(raw.t0, NaN));
  const t1 = Math.max(0, num(raw.t1, NaN));
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) {
    warnings.push("captions: dropped a group with a non-positive time range");
    return null;
  }
  const words = Array.isArray(raw.words)
    ? raw.words.map(normalizeWord).filter((word): word is EditWord => word !== null)
    : [];
  const emphasis = Array.isArray(raw.emphasis)
    ? [...new Set(raw.emphasis.map((index) => Math.round(num(index, -1))).filter((index) => index >= 0 && index < words.length))].sort(
        (a, b) => a - b,
      )
    : [];
  const anim = CAPTION_ANIMS.includes(raw.anim as CaptionAnim) ? (raw.anim as CaptionAnim) : "pop";
  const style = asString(raw.style).trim();
  const yPct = num(raw.y_pct, NaN);
  const pillBg = typeof raw.pill_bg === "boolean" ? raw.pill_bg : undefined;
  return {
    t0: round(t0),
    t1: round(t1),
    words,
    emphasis,
    anim,
    ...(style ? { style } : {}),
    ...(Number.isFinite(yPct) ? { y_pct: clamp(round(yPct, 2), 5, 95) } : {}),
    ...(pillBg !== undefined ? { pill_bg: pillBg } : {}),
  };
}

export function normalizeMatteRange(raw: unknown, warnings: string[]): EditMatteRange | null {
  if (!isRecord(raw)) return null;
  const t0 = Math.max(0, num(raw.t0, NaN));
  const t1 = Math.max(0, num(raw.t1, NaN));
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) {
    warnings.push("matte: dropped a range with a non-positive time span");
    return null;
  }
  const qcRaw = isRecord(raw.qc) ? raw.qc : {};
  const optionalMetric = (value: unknown): number | undefined => {
    const parsed = num(value, NaN);
    return Number.isFinite(parsed) ? round(clamp(parsed, 0, 1)) : undefined;
  };
  const maskToFace = num(qcRaw.mask_to_face_ratio, NaN);
  const modelName = asString(qcRaw.model).trim() || undefined;
  const qc: EditMatteQC = {
    accepted: bool(qcRaw.accepted, false),
    reason: asString(qcRaw.reason, "not_processed") || "not_processed",
    sampled_frames: Math.max(0, Math.round(num(qcRaw.sampled_frames, 0))),
    processing_seconds: Math.max(0, round(num(qcRaw.processing_seconds, 0))),
    ...(optionalMetric(qcRaw.mean_iou) !== undefined ? { mean_iou: optionalMetric(qcRaw.mean_iou) } : {}),
    ...(optionalMetric(qcRaw.min_iou) !== undefined ? { min_iou: optionalMetric(qcRaw.min_iou) } : {}),
    ...(optionalMetric(qcRaw.mean_area_ratio) !== undefined ? { mean_area_ratio: optionalMetric(qcRaw.mean_area_ratio) } : {}),
    ...(optionalMetric(qcRaw.edge_touch_ratio) !== undefined ? { edge_touch_ratio: optionalMetric(qcRaw.edge_touch_ratio) } : {}),
    ...(optionalMetric(qcRaw.side_top_edge_ratio) !== undefined ? { side_top_edge_ratio: optionalMetric(qcRaw.side_top_edge_ratio) } : {}),
    ...(optionalMetric(qcRaw.face_coverage) !== undefined ? { face_coverage: optionalMetric(qcRaw.face_coverage) } : {}),
    ...(Number.isFinite(maskToFace) && maskToFace >= 0 ? { mask_to_face_ratio: round(maskToFace) } : {}),
    ...(modelName ? { model: modelName } : {}),
  };
  const path = (key: string) => asString(raw[key]).trim() || undefined;
  const enabled = bool(raw.enabled, true) && qc.accepted && Boolean(path("cutout_path"));
  if (bool(raw.enabled, true) && !enabled) warnings.push(`matte: range at ${t0.toFixed(2)}s failed closed`);
  return {
    t0: round(t0),
    t1: round(t1),
    enabled,
    ...(path("matte_path") ? { matte_path: path("matte_path") } : {}),
    ...(path("cutout_path") ? { cutout_path: path("cutout_path") } : {}),
    ...(path("proxy_path") ? { proxy_path: path("proxy_path") } : {}),
    ...(path("content_hash") ? { content_hash: path("content_hash") } : {}),
    qc,
  };
}

export function normalizeHeroText(raw: unknown, warnings: string[]): EditHeroText | null {
  if (!isRecord(raw)) return null;
  const t0 = Math.max(0, num(raw.t0, NaN));
  const t1 = Math.max(0, num(raw.t1, NaN));
  const word = asString(raw.word).trim();
  if (!word || word.split(/\s+/).length > 2 || !Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) {
    warnings.push("hero: dropped invalid text or timing");
    return null;
  }
  const anim = HERO_ANIMS.includes(raw.anim as HeroAnim) ? (raw.anim as HeroAnim) : "slam_scale";
  const occlusion = num(raw.occlusion, NaN);
  return {
    t0: round(t0),
    t1: round(t1),
    word,
    anim,
    color_idx: Math.max(0, Math.round(num(raw.color_idx, 0))),
    enabled: bool(raw.enabled, true),
    x_pct: clamp(num(raw.x_pct, 50), 5, 95),
    y_pct: clamp(num(raw.y_pct, 35), 10, 62),
    width_pct: clamp(num(raw.width_pct, 90), 40, 95),
    ...(Number.isFinite(occlusion) ? { occlusion: round(clamp(occlusion, 0, 1)) } : {}),
  };
}

export function normalizeFx(raw: unknown, warnings: string[]): EditFx | null {
  if (!isRecord(raw)) return null;
  const type = raw.type === "shake" || raw.type === "punch_zoom" ? raw.type : null;
  if (!type) {
    warnings.push(`fx: dropped unknown effect '${String(raw.type)}'`);
    return null;
  }
  const t = Math.max(0, num(raw.t, 0));
  const intensity = clamp(num(raw.intensity, 0.5), 0, 1);
  const dur = Math.max(0.08, num(raw.dur, 0.3));
  let seed = Math.round(num(raw.seed, 0));
  if (type === "shake" && seed === 0) {
    warnings.push("fx: shake seed 0 is invalid; using seed 1");
    seed = 1;
  }
  return { t: round(t), type, intensity: round(intensity), dur: round(dur), seed };
}

export function normalizeSfx(raw: unknown, warnings: string[]): EditSfx | null {
  if (!isRecord(raw)) return null;
  const id = asString(raw.id).trim();
  if (!id) {
    warnings.push("sfx: dropped a cue with no asset id");
    return null;
  }
  const t = Math.max(0, num(raw.t, 0));
  return { t: round(t), id, lufs: round(num(raw.lufs, -16), 2) };
}

export interface ReadEditResult {
  doc: EditDocument;
  warnings: string[];
  errors: string[];
}

/**
 * Coerce an arbitrary server payload into a safe preview document.
 * This is deliberately forgiving: a malformed layer must not break the whole
 * preview. Agent 3's Pydantic validator remains the render gate.
 */
export function readEditDocument(raw: unknown, fallbackClipId = "clip"): ReadEditResult {
  const warnings: string[] = [];
  const errors: string[] = [];
  const input = isRecord(raw) ? raw : {};
  if (!isRecord(raw)) errors.push("edit.json: expected a JSON object");

  const segments = Array.isArray(input.layout_segments)
    ? input.layout_segments
        .map((segment) => normalizeSegment(segment, warnings))
        .filter((segment): segment is EditLayoutSegment => segment !== null)
        .sort((a, b) => a.t0 - b.t0)
    : [];

  // Keep only non-overlapping segments, in time order. The contract forbids
  // overlap; a bad layer should degrade to a gap, not a visual fight.
  const ordered: EditLayoutSegment[] = [];
  for (const segment of segments) {
    const previous = ordered[ordered.length - 1];
    if (previous && segment.t0 < previous.t1 - 0.001) {
      warnings.push(`layout: trimmed overlapping segment at ${segment.t0.toFixed(2)}s`);
      segment.t0 = previous.t1;
    }
    if (segment.t1 > segment.t0 + 0.001) ordered.push(segment);
  }

  const captions = Array.isArray(input.captions)
    ? input.captions
        .map((caption) => normalizeCaption(caption, warnings))
        .filter((caption): caption is EditCaption => caption !== null)
        .sort((a, b) => a.t0 - b.t0)
    : [];

  const matteRanges = Array.isArray(input.matte_ranges)
    ? input.matte_ranges
        .map((range) => normalizeMatteRange(range, warnings))
        .filter((range): range is EditMatteRange => range !== null)
        .sort((a, b) => a.t0 - b.t0)
    : [];

  const heroText = Array.isArray(input.hero_text)
    ? input.hero_text
        .map((hero) => normalizeHeroText(hero, warnings))
        .filter((hero): hero is EditHeroText => hero !== null)
        .sort((a, b) => a.t0 - b.t0)
    : [];

  const fx = Array.isArray(input.fx)
    ? input.fx
        .map((effect) => normalizeFx(effect, warnings))
        .filter((effect): effect is EditFx => effect !== null)
        .sort((a, b) => a.t - b.t)
    : [];

  const sfx = Array.isArray(input.sfx)
    ? input.sfx
        .map((cue) => normalizeSfx(cue, warnings))
        .filter((cue): cue is EditSfx => cue !== null)
        .sort((a, b) => a.t - b.t)
    : [];

  const durationCandidates = [
    num(input.duration, 0),
    ordered.length ? ordered[ordered.length - 1].t1 : 0,
    captions.length ? captions[captions.length - 1].t1 : 0,
    matteRanges.length ? matteRanges[matteRanges.length - 1].t1 : 0,
    heroText.length ? heroText[heroText.length - 1].t1 : 0,
    fx.length ? Math.max(...fx.map((effect) => effect.t + effect.dur)) : 0,
    sfx.length ? Math.max(...sfx.map((cue) => cue.t)) : 0,
  ];
  const duration = Math.max(0, ...durationCandidates);

  const size = Array.isArray(input.size) && input.size.length >= 2
    ? [Math.round(num(input.size[0], EDIT_CANVAS[0])), Math.round(num(input.size[1], EDIT_CANVAS[1]))] as [number, number]
    : EDIT_CANVAS;

  const source = isRecord(input.source)
    ? {
        path: asString(input.source.path),
        sha256: asString(input.source.sha256),
        ...(asString(input.source.proxy_path) ? { proxy_path: asString(input.source.proxy_path) } : {}),
      }
    : undefined;

  const rawStyle = asString(input.style).trim();
  const style = (EDIT_STYLE_IDS as readonly string[]).includes(rawStyle)
    ? (rawStyle as EditStyleId)
    : undefined;
  const meta = isRecord(input.meta) ? ({ ...input.meta } as EditMeta) : undefined;
  const layoutDiagnostics = isRecord(input.layout_diagnostics)
    ? { ...input.layout_diagnostics }
    : undefined;

  return {
    doc: {
      clip_id: asString(input.clip_id, fallbackClipId) || fallbackClipId,
      fps: Math.max(1, Math.round(num(input.fps, 30))),
      size,
      duration: round(duration),
      ...(style ? { style } : {}),
      ...(source ? { source } : {}),
      layout_segments: ordered,
      captions,
      matte_ranges: matteRanges,
      hero_text: heroText,
      fx,
      sfx,
      ...(layoutDiagnostics ? { layout_diagnostics: layoutDiagnostics } : {}),
      ...(meta ? { meta } : {}),
    },
    warnings,
    errors,
  };
}

export interface DraftOptions {
  sourceUrl?: string | null;
  style?: string;
}

function relativeWords(clip: Clip, duration: number) {
  const supplied = clip.caption_words || [];
  const absolute = clip.start > 0.5 && supplied.some((word) => word.start > duration + 0.5);
  return supplied
    .map((word, index) => {
      const text = String(word.w || word.word || "").trim();
      const offset = absolute ? clip.start : 0;
      const t0 = Math.max(0, Number(word.start) - offset);
      const t1 = Math.min(duration, Math.max(Number(word.start) + 0.06, Number(word.end)) - offset);
      return { w: text, t0, t1, emph: Number(word.emph || 0), index };
    })
    .filter((word) => word.w && word.t1 > word.t0)
    .sort((a, b) => a.t0 - b.t0);
}

function groupCaptionWords(
  words: Array<{ w: string; t0: number; t1: number; emph: number }>,
): EditCaption[] {
  const groups: EditCaption[] = [];
  let current: typeof words = [];
  const flush = () => {
    if (current.length === 0) return;
    const t0 = current[0].t0;
    const t1 = Math.max(current[current.length - 1].t1, t0 + 0.25);
    const emphasis = current
      .map((word, index) => (word.emph > 0 ? index : -1))
      .filter((index) => index >= 0);
    if (emphasis.length === 0) {
      const money = current.findIndex((word) => /[$€£₹%]|\d/.test(word.w));
      const longest = current.reduce(
        (best, word, index) => (word.w.length > current[best].w.length ? index : best),
        0,
      );
      emphasis.push(money >= 0 ? money : longest);
    }
    groups.push({
      t0,
      t1: Math.min(t1, current[current.length - 1].t1 + 0.1),
      words: current.map(({ w, t0: start, t1: end }) => ({ w, t0: start, t1: end })),
      emphasis,
      anim: "pop",
    });
    current = [];
  };
  for (const word of words) {
    if (current.length >= 3) flush();
    if (current.length > 0) {
      const chars = current.reduce((sum, item) => sum + item.w.length + 1, 0) + word.w.length;
      const gap = word.t0 - current[current.length - 1].t1;
      if (chars > 18 || gap > 0.6) flush();
    }
    current.push(word);
  }
  flush();
  return groups;
}

/**
 * Build a provisional document from clip metadata when the backend has no edit
 * document yet. It is explicitly a draft: layout is blur_fit (safe, never cuts
 * a face) and no fx/sfx are invented.
 */
export function buildDraftEditDocument(clip: Clip, options: DraftOptions = {}): EditDocument {
  const duration = Math.max(
    0.5,
    Number(clip.duration_s) || Number(clip.end) - Number(clip.start) || 30,
  );
  const words = relativeWords(clip, duration);
  const captions = groupCaptionWords(words);
  const sourceUrl = options.sourceUrl || clip.download_url || clip.file_path || undefined;

  return {
    clip_id: clip.clip_id,
    fps: 30,
    size: EDIT_CANVAS,
    duration: round(duration),
    source: {
      path: clip.file_path || "",
      sha256: "",
      ...(sourceUrl ? { proxy_path: sourceUrl } : {}),
    },
    layout_segments: [
      {
        t0: 0,
        t1: round(duration),
        type: "blur_fit",
        crops: [
          {
            track_id: 1,
            keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }],
          },
        ],
      },
    ],
    captions,
    matte_ranges: [],
    hero_text: [],
    fx: [],
    sfx: [],
    meta: { schema_version: EDIT_SCHEMA_VERSION, hashes: {} },
  };
}

const CONTRACT_KEYS = [
  "clip_id",
  "fps",
  "size",
  "duration",
  "style",
  "source",
  "layout_segments",
  "captions",
  "matte_ranges",
  "hero_text",
  "fx",
  "sfx",
  "meta",
] as const;

/**
 * Apply a partial edit payload for one finished stage. A stage may send only
 * its own layer (preferred) or a full document; both are accepted.
 */
export function applyEditPatch(
  base: EditDocument,
  payload: unknown,
  stage?: StageName,
): EditDocument {
  const raw = isRecord(payload) && isRecord(payload.edit) ? payload.edit : payload;
  if (!isRecord(raw)) return base;
  const allowed = stage ? new Set<string>(layersForStage(stage)) : null;
  const merged: Record<string, unknown> = { ...base };
  for (const key of Object.keys(raw)) {
    if (!(CONTRACT_KEYS as readonly string[]).includes(key)) continue;
    if (allowed && key !== "layout_segments" && key !== "captions" && key !== "matte_ranges" && key !== "hero_text" && key !== "fx" && key !== "sfx") {
      // Structural fields always flow through; layer fields only when unlocked.
      if (key !== "meta" && key !== "duration" && key !== "style") continue;
    }
    const layerKey = key === "layout_segments" ? "layout" : key === "captions" ? "captions" : key === "matte_ranges" || key === "hero_text" ? "hero" : key === "fx" || key === "sfx" ? "fx" : null;
    if (allowed && layerKey && !allowed.has(layerKey)) continue;
    merged[key] = raw[key];
  }
  return readEditDocument(merged, base.clip_id).doc;
}

/**
 * Validate the preview-critical invariants. This is intentionally a small
 * mirror of Agent 3's validator, used for badges and diagnostics.
 */
export function validateEditDocument(doc: EditDocument): string[] {
  const errors: string[] = [];
  const duration = doc.duration;
  if (doc.size[0] !== 1080 || doc.size[1] !== 1920) {
    errors.push(`size: expected [1080,1920], got [${doc.size.join(",")}]`);
  }
  if (doc.layout_segments.length === 0) errors.push("layout_segments: empty");
  let cursor = 0;
  doc.layout_segments.forEach((segment, index) => {
    if (segment.t0 < cursor - 0.001) errors.push(`layout_segments[${index}]: overlaps the previous segment`);
    if (segment.t0 > cursor + 0.001) errors.push(`layout_segments[${index}]: gap from ${cursor.toFixed(2)}s`);
    if (segment.t1 > duration + 0.001) errors.push(`layout_segments[${index}]: ends past duration`);
    segment.crops.forEach((crop, cropIndex) => {
      crop.keyframes.forEach((keyframe, keyframeIndex) => {
        if (keyframe.w <= 0 || keyframe.h <= 0) {
          errors.push(
            `layout_segments[${index}].crops[${cropIndex}].keyframes[${keyframeIndex}]: w/h must be > 0`,
          );
        }
        if (keyframe.x + keyframe.w > 1.001 || keyframe.y + keyframe.h > 1.001) {
          errors.push(
            `layout_segments[${index}].crops[${cropIndex}].keyframes[${keyframeIndex}]: crop leaves the frame`,
          );
        }
      });
    });
    cursor = segment.t1;
  });
  if (duration > 0 && Math.abs(cursor - duration) > 0.05) {
    errors.push(`layout_segments: coverage ends at ${cursor.toFixed(2)}s, duration is ${duration.toFixed(2)}s`);
  }
  let captionCursor = -1;
  doc.captions.forEach((caption, index) => {
    if (caption.t0 < captionCursor) errors.push(`captions[${index}]: overlaps the previous group`);
    if (caption.t1 - caption.t0 < 0.25) errors.push(`captions[${index}]: display time below 0.25s`);
    caption.emphasis.forEach((wordIndex) => {
      if (wordIndex >= caption.words.length) errors.push(`captions[${index}].emphasis: invalid word index ${wordIndex}`);
    });
    captionCursor = caption.t1;
  });
  doc.fx.forEach((effect, index) => {
    if (effect.dur < 0.08) errors.push(`fx[${index}]: dur below 0.08s`);
    if (effect.type === "shake" && effect.seed === 0) errors.push(`fx[${index}]: shake seed must be non-zero`);
  });
  doc.hero_text.forEach((hero, index) => {
    if (hero.word.split(/\s+/).length > 2) errors.push(`hero_text[${index}]: more than two words`);
    if (hero.t1 > duration + 0.001) errors.push(`hero_text[${index}]: ends past duration`);
    if (hero.enabled && hero.occlusion !== undefined && hero.occlusion > 0.4) {
      errors.push(`hero_text[${index}]: occlusion exceeds 40%`);
    }
  });
  return errors;
}

/** Layer availability derived only from document content, never from guesses. */
export function documentLayers(doc: EditDocument): EditLayer[] {
  const layers: EditLayer[] = [];
  if (doc.layout_segments.length > 0) layers.push("layout");
  if (doc.captions.length > 0) layers.push("captions");
  if (doc.hero_text.length > 0 || doc.matte_ranges.length > 0) layers.push("hero");
  if (doc.fx.length > 0) layers.push("fx");
  if (doc.sfx.length > 0) layers.push("sfx");
  return layers;
}

export function formatEditTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00.0";
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes}:${rest.toFixed(1).padStart(4, "0")}`;
}

export function normalizeCaptionHex(value: unknown, fallback: string): string {
  return normalizeHex(value, fallback);
}

/** Small helper so tests can assert defaults without importing the UI. */
export function defaultLayerVisibility(): Record<EditLayer, boolean> {
  return { layout: true, captions: true, hero: true, fx: true, sfx: true };
}

export function layerEnabled(visibility: Record<EditLayer, boolean>, layer: EditLayer): boolean {
  return bool(visibility[layer], true);
}
