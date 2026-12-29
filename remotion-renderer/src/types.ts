export type PrimaryStyleId = "p1" | "p2" | "p3";
export type LegacyStyleId = "hormozi" | "clean" | "karaoke" | "text-behind";
export type EditStyleId = PrimaryStyleId | LegacyStyleId;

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

export type LibraryCue = {
  id: string;
  start: number;
  end: number;
  text: string;
  color: string;
  sound: string;
};

export interface EditStyleOverrides {
  creative?: {
    font?: string;
    texture?: string;
    sound?: string;
    color?: string;
  };
  library_cues?: LibraryCue[];
  th1?: import("./th1-math").TH1Plan;
  th2?: import("./TH2Composition").TH2Plan;
  th3?: import("./TH3Composition").TH3Plan;
  faceless?: import("./FacelessComposition").FacelessPlan;
  faceless_mode?: string;
  faceless_language?: string;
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
  [key: string]: unknown;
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
}

export type LayerVisibility = {
  layout: boolean;
  captions: boolean;
  hero: boolean;
  fx: boolean;
  sfx: boolean;
};

export type RelatiVEditProps = {
  doc: EditDocumentInput;
  sourceSrc: string;
  posterSrc?: string;
  styleId?: string;
  layers?: Partial<LayerVisibility>;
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
};
