/**
 * Pure video-mode helpers for Motion Templates v4 (Nightfall).
 *
 * No React/Remotion imports so unit tests can bundle this module directly.
 */

export type VideoMode = "full" | "inset" | "hidden" | "behind_head";

export const VIDEO_MODE_TRANSITION_MS = 220;

export interface VideoModeCueLike {
  template?: string;
  variant?: string;
  anchor?: string;
  placement?: string;
  video_mode?: unknown;
  t0: number;
  t1: number;
  [key: string]: unknown;
}

const HIDDEN_TEMPLATES = new Set([
  "comparison_fullscreen",
  "quote_tagline",
  "end_card_cta",
  "fullscreen_scene",
  "chapter_card",
  "scene_transition",
]);

const INSET_TEMPLATES = new Set([
  "big_number",
  "list_reveal",
  "callout_annotation",
  "identity_plate",
  "progress_rail",
  "brand_sting",
]);

export function normalizeVideoMode(raw: unknown): VideoMode | null {
  const value = String(raw ?? "")
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_");
  if (value === "full" || value === "inset" || value === "hidden" || value === "behind_head") {
    return value;
  }
  return null;
}

/** True for the opening hook cue (full-screen Nightfall hero) or explicit hero anchors. */
export function isOpeningHookCue(cue: VideoModeCueLike): boolean {
  if (String(cue.template || "") !== "hook_flash") return false;
  const t0 = Number(cue.t0);
  const anchor = String(cue.anchor || "").toLowerCase();
  const variant = String(cue.variant || "").toLowerCase();
  if (anchor === "fullscreen" || anchor === "hero" || anchor === "center" || anchor === "screen") {
    return true;
  }
  if (variant === "fullscreen" || variant === "hero") return true;
  return Number.isFinite(t0) && t0 <= 0.5;
}

/**
 * Derives a sensible video mode when `cue.video_mode` is missing.
 * Fullscreen templates are opaque scenes (`hidden`), overlay templates are
 * compact top-zone cards over an inset video (`inset`).
 */
export function deriveVideoMode(cue: VideoModeCueLike): VideoMode {
  const template = String(cue.template || "");
  if (template === "hook_flash") return isOpeningHookCue(cue) ? "hidden" : "inset";
  if (HIDDEN_TEMPLATES.has(template)) return "hidden";
  if (template === "behind_head") {
    return String(cue.placement || "") === "behind_head" ? "behind_head" : "hidden";
  }
  if (INSET_TEMPLATES.has(template)) return "inset";
  return "full";
}

export function cueVideoMode(cue: VideoModeCueLike): VideoMode {
  return normalizeVideoMode(cue.video_mode) || deriveVideoMode(cue);
}

export interface VideoModeEnvelope {
  /** 0..1 opaque Nightfall cover amount (hidden scenes). */
  cover: number;
  /** 0..1 inset video-card amount. */
  inset: number;
}

function smoothStep(p: number): number {
  const x = Math.min(1, Math.max(0, p));
  return x * x * (3 - 2 * x);
}

function cueWindowWeight(cue: VideoModeCueLike, t: number, transitionS: number): number {
  const t0 = Number(cue.t0);
  const t1 = Number(cue.t1);
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) return 0;
  if (t < t0 - 0.000001 || t >= t1 + 0.000001) return 0;
  const duration = t1 - t0;
  const d = Math.min(transitionS, duration / 2);
  if (d <= 0.0001) return 1;
  const enter = smoothStep((t - t0) / d);
  const exit = smoothStep((t1 - t) / d);
  return Math.min(enter, exit);
}

/**
 * Mode envelope at time `t`: `hidden` cues drive `cover`; `inset` cues drive
 * `inset`. Each cue ramps in/out over ~220ms (or half its duration if shorter)
 * so mode changes cross-fade smoothly instead of snapping.
 */
export function modeEnvelopeAt(
  cues: readonly VideoModeCueLike[],
  t: number,
  transitionMs = VIDEO_MODE_TRANSITION_MS,
): VideoModeEnvelope {
  const transitionS = Math.max(0, transitionMs) / 1000;
  let cover = 0;
  let inset = 0;
  for (const cue of cues || []) {
    if (!cue || typeof cue !== "object") continue;
    if (String(cue.template || "") === "caption_kinetic") continue;
    const mode = cueVideoMode(cue);
    if (mode === "hidden") {
      cover = Math.max(cover, cueWindowWeight(cue, t, transitionS));
    } else if (mode === "inset") {
      inset = Math.max(inset, cueWindowWeight(cue, t, transitionS));
    }
  }
  return {
    cover: Math.min(1, Math.max(0, cover)),
    inset: Math.min(1, Math.max(0, inset)),
  };
}

export interface VideoInsetTokens {
  scale: number;
  center_y_pct: number;
  radius: number;
}

export interface VideoStageGeometry {
  /** Effective quiz scale multiplied onto the master stage. */
  scale: number;
  /** Vertical translation in output pixels (centers the scaled stage). */
  offsetY: number;
  /** Border radius in stage-local pixels (visually `radius` at full inset). */
  radiusPx: number;
  /** Hairline border thickness in stage-local pixels (visually ~1px). */
  borderPx: number;
  /** Stage opacity; hidden cover fades the stage out. */
  opacity: number;
  /** True when the stage should be fully hidden (cover reached 1). */
  hidden: boolean;
}

/**
 * Computes the master stage transform for the inset mode. Scaling happens on
 * the stage container itself so existing crop panels/keyframes stay untouched.
 */
export function videoStageGeometry(
  envelope: VideoModeEnvelope,
  insetTokens: VideoInsetTokens,
  frameWidth: number,
  frameHeight: number,
): VideoStageGeometry {
  const insetAmt = Math.min(1, Math.max(0, envelope.inset));
  const cover = Math.min(1, Math.max(0, envelope.cover));
  const targetScale = Math.min(1, Math.max(0.2, insetTokens.scale));
  const scale = 1 - insetAmt * (1 - targetScale);
  const safeScale = Math.max(0.05, scale);
  const centerY = (frameHeight * insetTokens.center_y_pct) / 100;
  const offsetY = insetAmt * (centerY - frameHeight / 2);
  const radiusPx = (insetTokens.radius * insetAmt) / safeScale;
  const borderPx = insetAmt / safeScale;
  const opacity = Math.max(0, 1 - cover);
  return {
    scale,
    offsetY,
    radiusPx,
    borderPx,
    opacity,
    hidden: cover >= 0.999,
  };
}
