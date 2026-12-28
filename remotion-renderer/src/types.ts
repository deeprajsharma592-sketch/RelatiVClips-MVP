export type PrimaryStyleId = "p1" | "p2" | "p3";
export type LegacyStyleId = "hormozi" | "clean" | "karaoke" | "text-behind";
export type EditStyleId = PrimaryStyleId | LegacyStyleId;

export type EditLookId = "original" | "quiet" | "illustrated";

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
  t: number;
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
  scene?: {
    panel?: "fit";
    position?: "top" | "bottom";
    height_frac?: number;
  };
}

export interface EditWord {
  w: string;
  t0: number;
  t1: number;
  id?: string;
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
  reason?: string;
  face_count?: number;
  hand_occlusion?: boolean;
}

export interface EditMatteRange {
  t0: number;
  t1: number;
  enabled: boolean;
  matte_path?: string;
  cutout_path?: string;
  proxy_path?: string;
  content_hash?: string;
  qc?: EditMatteQC;
}

export interface EditHeroText {
  t0: number;
  t1: number;
  word: string;
  anim: HeroAnim;
  color_idx?: number;
  enabled?: boolean;
  x_pct?: number;
  y_pct?: number;
  width_pct?: number;
  occlusion?: number;
}

export interface EditFx {
  t: number;
  type: FxType;
  intensity: number;
  dur: number;
  seed?: number;
}

export interface EditSfx {
  t: number;
  id: string;
  lufs?: number;
}

export interface EditGradeOverrides {
  brightness?: number;
  contrast?: number;
  saturate?: number;
  css_brightness?: number;
  css_contrast?: number;
  css_saturate?: number;
}

export interface BrollCutaway {
  id?: string;
  src: string;
  t0: number;
  t1: number;
  label?: string;
  mode?: "fullscreen" | "pip";
  muted?: boolean;
  /** Optional normalized [x, y, w, h] screen region to frame cleanly without covering. */
  proof_region?: NormalizedRectTuple;
  /** Optional explicit fade duration in ms; defaults to 0 (hard cut per fixture contract). */
  fade_ms?: number;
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
  kind?: string;
  intent?: string;
  t0: number;
  t1: number;
  anchor?: string;
  box: EditGraphicRect;
  slots: Record<string, string>;
  reveals?: EditGraphicReveal[];
  motion?: EditGraphicMotion;
  treatment?: "quiet" | "expressive" | string;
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

/** Resolved token snapshot (`relativ-motion-v2`) stored on the document. */
export interface EditMotionFonts {
  display?: string;
  text?: string;
  numeric?: string;
  display_file?: string;
  text_file?: string;
  numeric_file?: string;
  [key: string]: unknown;
}

export interface EditMotionColors {
  ink?: string;
  paper?: string;
  accent?: string;
  muted?: string;
  surface?: string;
  on_accent?: string;
  accent2?: string;
  line?: string;
  [key: string]: unknown;
}

export interface EditMotionType {
  hero?: number;
  display?: number;
  headline?: number;
  title?: number;
  body?: number;
  caption?: number;
  label?: number;
  overline?: number;
  [key: string]: unknown;
}

export interface EditMotionLayout {
  width?: number;
  height?: number;
  margin_x?: number;
  safe_top?: number;
  safe_bottom?: number;
  caption_center_y_pct?: number;
  top_lane_y_pct?: number;
  max_line_chars?: number;
  video_inset?: EditMotionVideoInset;
  [key: string]: unknown;
}

export interface EditMotionVideoInset {
  scale?: number;
  center_y_pct?: number;
  radius?: number;
  border?: string;
  [key: string]: unknown;
}

export interface EditMotionEasing {
  outExpo?: number[];
  outQuint?: number[];
  inOutCubic?: number[];
  inCubic?: number[];
  [key: string]: unknown;
}

export interface EditMotionMotionTokens {
  easing?: EditMotionEasing;
  fast_ms?: number;
  base_ms?: number;
  slow_ms?: number;
  stagger_ms?: number;
  settle_s?: number;
  exit_ms?: number;
  [key: string]: unknown;
}

export interface EditMotionGradeTokens {
  brightness?: number;
  contrast?: number;
  saturate?: number;
  vignette?: number;
  grain?: number;
  [key: string]: unknown;
}

export interface EditMotionOpeningTokens {
  flash?: boolean;
  flash_ms?: number;
  zoom_from?: number;
  zoom_ms?: number;
  [key: string]: unknown;
}

export interface EditMotionAudioTokens {
  target_lufs?: number;
  true_peak_db?: number;
  sfx_palette?: string[];
  [key: string]: unknown;
}

export interface EditMotionDesign {
  version?: string;
  template?: string;
  variant?: string;
  /** Backend snapshot nests resolved tokens here; top-level fields also accepted. */
  tokens?: Record<string, unknown>;
  /** True for audio-led / B-roll-only / faceless edits (paper canvas base). */
  faceless?: boolean;
  canvas?: string;
  fonts?: EditMotionFonts;
  colors?: EditMotionColors;
  type?: EditMotionType;
  layout?: EditMotionLayout;
  motion?: EditMotionMotionTokens;
  grade?: EditMotionGradeTokens;
  opening?: EditMotionOpeningTokens;
  audio?: EditMotionAudioTokens;
  caption?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface EditMotionItem {
  slot?: string;
  label?: string;
  t?: number;
  emphasis?: boolean;
  [key: string]: unknown;
}

/** A cue resolved by `backend/pipeline/design_system.py` for the v2 templates. */
export interface EditMotionCue {
  id?: string;
  template?: string;
  variant?: string;
  t0: number;
  t1: number;
  anchor?: string;
  /** `overlay`, `fullscreen`, or `behind_head` (matte-gated stage layer). */
  placement?: string;
  /** v4 video treatment for this cue: `full`, `inset`, `hidden` or `behind_head`. */
  video_mode?: string;
  slots?: Record<string, unknown>;
  items?: EditMotionItem[];
  reveals?: EditGraphicReveal[];
  emphasis_word_ids?: string[];
  accent?: string;
  motion?: EditGraphicMotion;
  sfx?: EditSfx[];
  reason?: string;
  [key: string]: unknown;
}

export interface EditStyleOverrides {
  style?: PrimaryStyleId | string;
  grade?: EditGradeOverrides;
  broll_cutaways?: BrollCutaway[];
  /** Catalog graphic cues produced by the word-anchored direction pass. */
  graphics?: EditGraphicCue[];
  /** Resolved motion v2 design tokens snapshot. */
  motion_design?: EditMotionDesign;
  /** Resolved motion v2 cues (rendered by the Remotion template layer). */
  motion_cues?: EditMotionCue[];
  /** Optional picture cards (source-video stills / licensed asset cards). */
  motion_pictures?: Array<{ id?: string; path?: string; src?: string; label?: string; [key: string]: unknown }>;
  [key: string]: unknown;
}

export interface EditMeta {
  schema_version?: string;
  style_overrides?: EditStyleOverrides;
  baked_layers?: (keyof LayerVisibility | "broll" | string)[] | Record<string, boolean>;
  face_count?: number;
  hand_occlusion?: boolean;
  [key: string]: unknown;
}

export interface EditLookMeta {
  id: EditLookId;
  version: number;
  seed: number;
}

export interface EditSceneSpec {
  id: string;
  frames: [number, number];
  locked: boolean;
  label?: string;
  beat_type?: string | null;
}

export interface EditGraphicAnchor {
  word_id: string;
  text: string;
  source_seconds: number;
  frame: number;
}

export interface EditGraphicEvent {
  id: string;
  spec_id: string;
  kind: "overlay" | "backdrop";
  scene_id?: string;
  t0: number;
  t1: number;
  start_frame?: number;
  end_frame?: number;
  slots: Record<string, string>;
  anchors?: EditGraphicAnchor[];
  anchor_override?: "top" | "center" | "bottom";
  locked?: boolean;
  enabled?: boolean;
  /** Optional progress fill ratio (0..1) for gfx_progress_bar. */
  progress?: number;
  /** Optional presentation treatment within existing closed catalog specs. */
  variant?: "default" | "comparison" | "stepped";
  /** Lower number = higher priority; higher number drops first under quiet/minimal density. */
  density_priority?: number;
}

export type NormalizedRectTuple = [number, number, number, number];

export interface EditFaceTrackSample {
  track_id: number;
  t0: number;
  t1: number;
  face_box: NormalizedRectTuple;
  mouth_box?: NormalizedRectTuple;
}

export interface FallbackRecord {
  id: string;
  reason: string;
  frames: [number, number];
}

export interface EditDocumentInput {
  clip_id: string;
  fps?: number;
  size?: [number, number];
  duration: number;
  style?: EditStyleId | string;
  source?: {
    path?: string;
    sha256?: string;
    proxy_path?: string;
  };
  layout_segments: EditLayoutSegment[];
  captions?: EditCaption[];
  matte_ranges?: EditMatteRange[];
  hero_text?: EditHeroText[];
  fx?: EditFx[];
  sfx?: EditSfx[];
  meta?: EditMeta;
  /** Additive Edit Studio fields (preserved outside strict V1 schema when exporting). */
  graphics?: EditGraphicEvent[];
  scenes?: EditSceneSpec[];
  face_tracks?: EditFaceTrackSample[];
  look?: EditLookMeta;
}

export type LayerVisibility = {
  layout: boolean;
  captions: boolean;
  hero: boolean;
  fx: boolean;
  sfx: boolean;
};

export type StudioLayerVisibility = LayerVisibility & {
  graphics: boolean;
  backdrops: boolean;
  broll: boolean;
};

export interface StudioGuideOptions {
  safeZone?: boolean;
  mouthBox?: boolean;
}

export interface KeyframeMeasurement {
  frame: number;
  t: number;
  scene_id: string | null;
  active_overlays: Record<string, NormalizedRectTuple>;
  active_backdrops: string[];
  active_cutaway_id: string | null;
  caption_count: number;
}

export interface BackdropMeasurement {
  box: NormalizedRectTuple;
  copy_zones: Record<string, NormalizedRectTuple>;
  matte_covered: boolean;
  edge_contrast_min: number;
}

export interface MatteBoundaryMeasurement {
  t0: number;
  t1: number;
  enabled: boolean;
  accepted: boolean;
  covered_backdrop_ids: string[];
}

export interface MeasurementSidecar {
  schema_version: 1;
  document_hash: string;
  canvas: [number, number];
  fps: number;
  frame_count: number;
  safe_area: { x: number; y: number; w: number; h: number };
  overlay_boxes: Record<string, NormalizedRectTuple>;
  backdrop_boxes: Record<string, BackdropMeasurement>;
  face_boxes: Array<{
    track_id: number;
    t0: number;
    t1: number;
    face_box: NormalizedRectTuple;
    mouth_box?: NormalizedRectTuple;
  }>;
  matte_boundaries: MatteBoundaryMeasurement[];
  fallback_reasons: FallbackRecord[];
  keyframe_measurements: KeyframeMeasurement[];
}

export type RelatiVEditProps = {
  doc: EditDocumentInput;
  sourceSrc: string;
  posterSrc?: string;
  styleId?: string;
  layers?: Partial<LayerVisibility>;
  studioLayers?: Partial<StudioLayerVisibility>;
  /** Resolved map of sfx id -> http/static URL playable by Remotion <Audio>. */
  sfxUrls?: Record<string, string>;
  /** Resolved map of matte proxy_path/cutout_path/id -> playable alpha video URL. */
  matteUrls?: Record<string, string>;
  /** Resolved map of broll raw path/id -> playable video URL. */
  brollUrls?: Record<string, string>;
  /** Optional explicit cutaway list overriding doc.meta.style_overrides.broll_cutaways. */
  brollCutaways?: BrollCutaway[];
  /** Resolved map of picture-card id -> http/static URL for floating picture cards. */
  imageUrls?: Record<string, string>;
  /** Browser players may preview muted first unless user unmutes. */
  muted?: boolean;
  /** Independent SFX audio mute (does not mute A-roll speaker audio). */
  sfxMuted?: boolean;
  /** Independent SFX volume multiplier (0..1, default 1). */
  sfxVolume?: number;
  /** Optional brand accent hex override (e.g. #2546D8). */
  brandAccent?: string;
  /** Low-motion export mode (separate from UI prefers-reduced-motion). */
  lowMotion?: boolean;
  /** Preview-only overlays; ignored when env.isRendering is true. */
  showGuides?: StudioGuideOptions;
  /** Currently selected graphic ID for preview highlight ring. */
  selectedGraphicId?: string | null;
  /** Preview-only graphic selection callback (never affects export pixels). */
  onSelectGraphic?: (id: string) => void;
  /** Deterministic animation seed matching Look metadata. */
  seed?: number;
};
