import type { EditDocumentInput, EditLayoutSegment } from "../types";

export type EasingName = "linear" | "ease_in" | "ease_out" | "ease_in_out" | "hold";
export type SceneNodeKind = "video" | "image" | "text" | "shape" | "group";
export type TrackKind = "video" | "overlay" | "text" | "audio";
export type TransitionType =
  | "cut"
  | "cross_dissolve"
  | "fade_to_black"
  | "wipe_left"
  | "wipe_right"
  | "slide_up"
  | "slide_down"
  | "blur_dissolve";
export type AudioCueKind = "sfx" | "music" | "voiceover";

export interface Transform2D {
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  rotation?: number;
  opacity?: number;
  z?: number;
}

export interface ResolvedTransform2D {
  x: number;
  y: number;
  w: number;
  h: number;
  rotation: number;
  opacity: number;
  z: number;
}

export interface SceneNode {
  id: string;
  kind: SceneNodeKind;
  t0: number;
  t1: number;
  src?: string | null;
  text?: string | null;
  transform?: Transform2D;
  children?: SceneNode[];
}

export interface TrackClip {
  id: string;
  t0: number;
  t1: number;
  node_ids?: string[];
}

/**
 * Semantic compositor bands per Charter §3.2 #2.
 * Explicit `track.band` takes precedence over `(track.kind, node.kind)` inference.
 */
export type LayerBand =
  | "background"
  | "graphics"
  | "person"
  | "text"
  | "overlay"
  | "captions";

export interface Track {
  id: string;
  kind: TrackKind;
  band?: LayerBand;
  name?: string | null;
  hidden?: boolean;
  muted?: boolean;
  clips?: TrackClip[];
}

export interface Transition {
  type: TransitionType;
  t: number;
  dur?: number;
  easing?: EasingName;
  before_id?: string | null;
  after_id?: string | null;
}

export interface AudioCue {
  id: string;
  kind: AudioCueKind;
  t0: number;
  dur: number;
  src?: string | null;
  lufs?: number;
  fade_in?: number;
  fade_out?: number;
  loop?: boolean;
}

/** V2-capable edit document accepted by the layer compositor. */
export interface EditDocumentV2Input extends Omit<EditDocumentInput, "layout_segments"> {
  layout_segments?: EditLayoutSegment[];
  tracks?: Track[];
  scene?: SceneNode[];
  transitions?: Transition[];
  audio_cues?: AudioCue[];
}

/** Mandated draw-order bands from bottom (0) to top (5). */
export const LAYER_BAND_ORDER: readonly LayerBand[] = [
  "background",
  "graphics",
  "person",
  "text",
  "overlay",
  "captions",
] as const;

export const LAYER_BAND_RANK: Readonly<Record<LayerBand, number>> = {
  background: 0,
  graphics: 1,
  person: 2,
  text: 3,
  overlay: 4,
  captions: 5,
};

export interface ResolvedLayerChild {
  nodeId: string;
  kind: SceneNodeKind;
  t0: number;
  t1: number;
  src?: string | null;
  text?: string | null;
  transform: ResolvedTransform2D;
  children: ResolvedLayerChild[];
}

export interface ResolvedLayer {
  /** Deterministic composite identifier for React keys and diagnostics. */
  id: string;
  band: LayerBand;
  bandRank: number;
  trackId: string;
  trackKind: Exclude<TrackKind, "audio">;
  trackIndex: number;
  clipId: string;
  clipIndex: number;
  nodeId: string;
  nodeKind: SceneNodeKind;
  nodeIndex: number;
  t0: number;
  t1: number;
  src?: string | null;
  text?: string | null;
  transform: ResolvedTransform2D;
  children: ResolvedLayerChild[];
}

export interface BuildLayerStackOptions {
  /** Optional evaluation time in seconds; when provided, excludes layers inactive at t. */
  t?: number;
  /** Optional evaluation frame; converted with fps (or doc.fps) when t is omitted. */
  frame?: number;
  fps?: number;
}

export interface TransitionSideState {
  /** Opacity multiplier in [0, 1]. */
  opacity: number;
  /** Normalized horizontal stage offset in [-1, 1] (fraction of canvas width). */
  offsetX: number;
  /** Normalized vertical stage offset in [-1, 1] (fraction of canvas height). */
  offsetY: number;
  /** Wipe visibility fraction in [0, 1]. */
  clipReveal: number;
  /** CSS clip-path string for wipe transitions, or undefined when unclipped. */
  clipPath?: string;
  /** Normalized blur intensity in [0, 1]. */
  blurNorm: number;
  /** Blur radius in stage pixels (>= 0). */
  blurPx: number;
}

export interface ResolvedTransitionFrame {
  active: boolean;
  transition: Transition | null;
  type: TransitionType | null;
  /** Eased transition progress in [0, 1]. */
  progress: number;
  /** Boundary time in seconds (0 when inactive). */
  t: number;
  /** Query time in seconds (frame / fps). */
  time: number;
  beforeId: string | null;
  afterId: string | null;
  outgoing: TransitionSideState;
  incoming: TransitionSideState;
  /** Blackout overlay opacity in [0, 1] (used by fade_to_black). */
  blackoutOpacity: number;
}
