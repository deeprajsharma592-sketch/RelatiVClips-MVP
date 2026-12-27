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

export interface EditStyleOverrides {
  style?: PrimaryStyleId | string;
  grade?: EditGradeOverrides;
  broll_cutaways?: BrollCutaway[];
  /** Catalog graphic cues produced by the word-anchored direction pass. */
  graphics?: EditGraphicCue[];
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
  /** Browser players may preview muted first unless user unmutes. */
  muted?: boolean;
};
