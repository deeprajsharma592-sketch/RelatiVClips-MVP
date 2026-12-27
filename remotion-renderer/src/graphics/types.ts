/**
 * Motion system — local types for the closed graphics catalog.
 *
 * A graphic is *data*, never generated code. The model may choose an id from
 * `CATALOG` (see `catalog.ts`) and fill its declared text slots; it may never
 * author copy limits, geometry, placement or motion. That keeps every frame a
 * designer reviewed instead of a fresh invention per render.
 *
 * Geometry conventions (shared with the V2 scene graph):
 * - every rectangle is normalised to the product canvas, origin top-left, so
 *   `{ x: 0.1, y: 0.2, w: 0.8, h: 0.1 }` means "10% in from the left".
 * - `Transform2D` in `schemas/edit.py` uses the same `x/y/w/h` naming, so a
 *   resolved placement can be written straight onto a scene node.
 * - percentages (`maxWidthPct`, `heightPct`, `edgeInsetPct`,
 *   `faceClearancePct`) are 0..100, never fractions.
 */

/** Closed set of things a creator's beat can ask a graphic to do. */
export type GraphicIntent =
  | "hook"
  | "stat"
  | "quote"
  | "list"
  | "chapter"
  | "callout"
  | "lower_third"
  | "name_tag"
  | "progress"
  | "logo_sting"
  | "transition"
  | "end_card";

/** How long a graphic wants to be on screen; each class owns a duration envelope. */
export type DurationClass = "flash" | "beat" | "short" | "medium" | "sustained";

/** Vertical band a graphic docks to. Tried in order: `anchor`, then `alternates`. */
export type Anchor = "top" | "center" | "bottom";

/** Horizontal alignment of the graphic inside the safe area. */
export type HAlign = "left" | "center" | "right";

/** What kind of payload a slot holds. `asset` slots reference a brand asset, not text. */
export type SlotKind = "text" | "numeric" | "asset";

/** The drawn surface behind the copy. */
export type SurfaceKind = "none" | "panel" | "pill" | "bar" | "band";

/** Brand palette roles. Raw hex lives in `GRAPHIC_BRAND` (catalog.ts), never in a spec. */
export type ToneToken = "ink" | "paper" | "paper_alt" | "accent";

/** Which type ramp a graphic draws from. */
export type FontRole = "display" | "ui" | "numeric";

/** Closed set of entrances. */
export type MotionInName =
  | "fade_in"
  | "swipe_up"
  | "swipe_down"
  | "swipe_left"
  | "swipe_right"
  | "pop"
  | "bounce_scale"
  | "blur_scale"
  | "slam_scale"
  | "count_up"
  | "type_on"
  | "wipe_reveal";

/** Closed set of exits. `hold` is a legal exit: the graphic cuts away with the shot. */
export type MotionOutName =
  | "fade_out"
  | "blur_out"
  | "swipe_up"
  | "swipe_down"
  | "swipe_left"
  | "swipe_right"
  | "scale_out"
  | "wipe_out"
  | "hold";

/** Easing names are the same closed set `schemas/edit.py` accepts. */
export type MotionEasing = "linear" | "ease_in" | "ease_out" | "ease_in_out" | "hold";

/** What one stagger step advances over. */
export type StaggerPer = "none" | "line" | "item" | "char";

export interface CanvasRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface DurationRange {
  minSec: number;
  maxSec: number;
}

/** One filled-in text field. `maxChars` is the hard cap the picker enforces. */
export interface TextSlot {
  id: string;
  kind: SlotKind;
  /** Required slots must be filled or the graphic cannot be chosen. */
  required: boolean;
  /** Code-point cap (not bytes, not UTF-16 units). */
  maxChars: number;
  /** Line budget at this graphic's width; 1 for single-line slots. */
  maxLines: number;
  /** Example copy for pickers and docs; never rendered as a default. */
  placeholder: string;
}

/** Repeatable slot family, e.g. list bullets. `min`/`max` bound the instance count. */
export interface ItemsSpec {
  min: number;
  max: number;
  /** Slot ids are `${slotIdPrefix}_1..${slotIdPrefix}_n`. */
  slotIdPrefix: string;
  maxChars: number;
}

/** Where a graphic is allowed to sit. The mouth-box rule is not negotiable. */
export interface PlacementConstraints {
  anchor: Anchor;
  /** Ordered fallbacks when the primary band is blocked by the face or safe area. */
  alternates: readonly Anchor[];
  align: HAlign;
  /** Nominal collision height for this graphic, percent of safe-area height. */
  heightPct: number;
  /** Widest the graphic may be drawn, percent of safe-area width. */
  maxWidthPct: number;
  /** Gap from the anchored safe-area edge, percent of safe-area height. */
  edgeInsetPct: number;
  /** Extra clearance kept around the mouth box, percent of canvas height. */
  faceClearancePct: number;
  /** Literal `true`: a placement overlapping the mouth box is always invalid. */
  avoidMouthBox: true;
  /** Literal `true`: a placement may never leave the platform safe area. */
  respectSafeArea: true;
}

export interface MotionStepIn {
  anim: MotionInName;
  durationMs: number;
  easing: MotionEasing;
}

export interface MotionStepOut {
  anim: MotionOutName;
  durationMs: number;
  easing: MotionEasing;
}

export interface MotionSpec {
  in: MotionStepIn;
  out: MotionStepOut;
  /** Delay between successive stagger units; 0 when `staggerPer` is `none`. */
  staggerMs: number;
  staggerPer: StaggerPer;
  /** Ceiling for the whole entrance including stagger, so a beat cannot outrun itself. */
  maxInMs: number;
}

export interface GraphicStyle {
  surface: SurfaceKind;
  tone: ToneToken;
  /** Copy colour role when it differs from `tone` (e.g. paper text on an ink panel). */
  textTone: ToneToken;
  fontRole: FontRole;
  fontWeight: 400 | 500 | 600 | 700 | 800;
  /** Letter spacing in em. */
  trackingEm: number;
  lineHeight: number;
  align: HAlign;
  /** Draws the accent rule/bar detail this graphic is known for. */
  accentRule: boolean;
  /** Corner radius at the 1080x1920 reference canvas. */
  cornerRadiusPx: number;
}

/** Treatment intensity for explanatory primitives: quiet or expressive. */
export type GraphicTreatmentName = "quiet" | "expressive";

export interface GraphicTreatmentSpec {
  /** Treatment-specific motion envelope; never wider than the spec itself. */
  motion: MotionSpec;
  /** Visual emphasis 0..1 (accent rule, scale, arrows, highlights). */
  emphasis: number;
  /** Whether secondary detail copy is drawn in this treatment. */
  showDetail: boolean;
  /** Optional note carried into renderer/prompt provenance. */
  note?: string;
}

/** One entry of the closed catalog. */
export interface GraphicSpec {
  /** Stable id; also the `SceneNode.id` of the graphic's root node. */
  id: string;
  /** Human label for pickers, logs and the correction ledger. */
  label: string;
  intent: GraphicIntent;
  /**
   * Related intents this graphic may also serve. Optional and additive: it
   * widens the candidate set so the seeded tiebreak has something to choose
   * between, it never replaces `intent`.
   */
  alsoIntents?: readonly GraphicIntent[];
  durationClass: DurationClass;
  /** Allowed on-screen range; must sit inside the `durationClass` envelope. */
  durationSec: DurationRange;
  slots: readonly TextSlot[];
  /** Present only for graphics that repeat a slot family. */
  items?: ItemsSpec;
  placement: PlacementConstraints;
  style: GraphicStyle;
  motion: MotionSpec;
  /** Quiet and expressive treatments for primitives that explain an idea. */
  treatments?: Partial<Record<GraphicTreatmentName, GraphicTreatmentSpec>>;
  /** Designer note carried in the snapshot for docs and QA. */
  note?: string;
}

/** Why a placement was rejected. */
export type PlacementReason =
  | "degenerate_safe_area"
  | "outside_safe_area"
  | "overlaps_mouth_box";

export interface PlacementAttempt {
  anchor: Anchor;
  ok: boolean;
  reason: PlacementReason | null;
  box: CanvasRect;
}

export interface PlacementVerdict {
  ok: boolean;
  /** `null` when `ok`; otherwise the primary anchor's reason. */
  reason: PlacementReason | null;
  /** The anchor that actually won (may be a fallback), `null` when nothing fit. */
  anchor: Anchor | null;
  /** The winning box, `null` when nothing fit. */
  box: CanvasRect | null;
  /** Mouth box the verdict was tested against, `null` when no face was tracked. */
  mouthBox: CanvasRect | null;
  /** Every anchor tried, in order, for debugging and for the correction ledger. */
  attempts: readonly PlacementAttempt[];
}

/**
 * What the caller knows about the shot. Everything is optional except the safe
 * area: a picker with no face box still has to respect the platform safe area.
 */
export interface GraphicContext {
  safeArea: CanvasRect;
  /** Tracked face in canvas space; `null`/omitted means no face (no mouth gate). */
  faceBox?: CanvasRect | null;
  /**
   * Explicit mouth box from the matte/landmark detector. Omitted derives it from
   * `faceBox` via `mouthBoxForFace`; `null` states "no mouth in frame".
   */
  mouthBox?: CanvasRect | null;
  /** How long the beat lasts. Candidates whose range does not contain it are skipped. */
  durationSec?: number;
  /**
   * Copy offered for the spec's slots, positionally: `text[0]` fills `slots[0]`
   * (or the first item slot for repeating graphics). Over-long or missing
   * required copy disqualifies the candidate; nothing is silently truncated.
   */
  text?: readonly string[];
  /** Restrict the candidate set to these ids. */
  allowIds?: readonly string[];
  /** Remove these ids from the candidate set. */
  excludeIds?: readonly string[];
}

export interface GraphicPick {
  spec: GraphicSpec | null;
  /** Every candidate that lost, with the reason — the raw row for the ledger. */
  rejected: readonly { id: string; reason: string }[];
}
