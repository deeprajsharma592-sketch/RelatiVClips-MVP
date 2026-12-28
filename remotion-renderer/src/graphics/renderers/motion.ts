import type {
  FontRole,
  MotionEasing,
  MotionInName,
  MotionOutName,
  MotionSpec,
} from "../types";

export const FONT_STACKS: Record<FontRole, string> = {
  display:
    '"Geist", "Inter", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, -apple-system, sans-serif',
  ui: '"Inter", "Geist", "Noto Sans Devanagari", "Kohinoor Devanagari", system-ui, -apple-system, sans-serif',
  numeric:
    '"Geist", "Inter", "Noto Sans Devanagari", system-ui, -apple-system, sans-serif',
};

export interface GraphicMotionTransform {
  opacity: number;
  x: number;
  y: number;
  scale: number;
  blurPx: number;
  clipPath?: string;
  revealFraction: number;
}

export function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function applyEasing(p: number, easing: MotionEasing): number {
  const t = clamp01(p);
  switch (easing) {
    case "linear":
      return t;
    case "ease_in":
      return t * t * t;
    case "ease_out":
      return 1 - Math.pow(1 - t, 3);
    case "ease_in_out":
      return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    case "hold":
    default:
      return t >= 1 ? 1 : 0;
  }
}

export function evaluateMotionIn(
  anim: MotionInName,
  progress: number,
  easing: MotionEasing,
  lowMotion = false,
): GraphicMotionTransform {
  const p = clamp01(progress);
  const eased = applyEasing(p, easing);

  if (lowMotion) {
    return {
      opacity: eased,
      x: 0,
      y: 0,
      scale: 1,
      blurPx: 0,
      revealFraction: p >= 0 ? 1 : 0,
    };
  }

  switch (anim) {
    case "fade_in":
      return { opacity: eased, x: 0, y: 0, scale: 1, blurPx: 0, revealFraction: 1 };
    case "swipe_up":
      return { opacity: eased, x: 0, y: 36 * (1 - eased), scale: 1, blurPx: 0, revealFraction: 1 };
    case "swipe_down":
      return { opacity: eased, x: 0, y: -36 * (1 - eased), scale: 1, blurPx: 0, revealFraction: 1 };
    case "swipe_left":
      return { opacity: eased, x: 40 * (1 - eased), y: 0, scale: 1, blurPx: 0, revealFraction: 1 };
    case "swipe_right":
      return { opacity: eased, x: -40 * (1 - eased), y: 0, scale: 1, blurPx: 0, revealFraction: 1 };
    case "pop": {
      const c1 = 1.7;
      const overshoot = 1 + (c1 + 1) * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
      return { opacity: eased, x: 0, y: 0, scale: 0.86 + 0.14 * overshoot, blurPx: 0, revealFraction: 1 };
    }
    case "bounce_scale": {
      const c1 = 2.0;
      const overshoot = 1 + (c1 + 1) * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
      return { opacity: eased, x: 0, y: 0, scale: 0.78 + 0.22 * overshoot, blurPx: 0, revealFraction: 1 };
    }
    case "blur_scale":
      return { opacity: eased, x: 0, y: 0, scale: 0.92 + 0.08 * eased, blurPx: 8 * (1 - eased), revealFraction: 1 };
    case "slam_scale":
      return { opacity: eased, x: 0, y: 0, scale: 1.24 - 0.24 * eased, blurPx: 6 * (1 - eased), revealFraction: 1 };
    case "count_up":
      return { opacity: Math.min(1, eased * 1.4), x: 0, y: 14 * (1 - eased), scale: 1, blurPx: 0, revealFraction: eased };
    case "type_on":
      return { opacity: Math.min(1, eased * 1.5), x: 0, y: 10 * (1 - eased), scale: 1, blurPx: 0, revealFraction: eased };
    case "wipe_reveal": {
      const rightInset = ((1 - eased) * 100).toFixed(2);
      return {
        opacity: 1,
        x: 0,
        y: 0,
        scale: 1,
        blurPx: 0,
        clipPath: `inset(0% ${rightInset}% 0% 0%)`,
        revealFraction: eased,
      };
    }
  }
}

export function evaluateMotionOut(
  anim: MotionOutName,
  remainingProgress: number,
  easing: MotionEasing,
  lowMotion = false,
): Partial<GraphicMotionTransform> {
  // remainingProgress: 1 at start of exit -> 0 at final frame
  const r = clamp01(remainingProgress);
  const eased = applyEasing(r, easing);

  if (anim === "hold") {
    return { opacity: 1 };
  }
  if (lowMotion) {
    return { opacity: eased };
  }

  switch (anim) {
    case "fade_out":
      return { opacity: eased };
    case "blur_out":
      return { opacity: eased, blurPx: 6 * (1 - eased) };
    case "swipe_up":
      return { opacity: eased, y: -28 * (1 - eased) };
    case "swipe_down":
      return { opacity: eased, y: 28 * (1 - eased) };
    case "swipe_left":
      return { opacity: eased, x: -32 * (1 - eased) };
    case "swipe_right":
      return { opacity: eased, x: 32 * (1 - eased) };
    case "scale_out":
      return { opacity: eased, scale: 0.92 + 0.08 * eased };
    case "wipe_out": {
      const leftInset = ((1 - eased) * 100).toFixed(2);
      return { opacity: 1, clipPath: `inset(0% 0% 0% ${leftInset}%)` };
    }
  }
}

export function evaluateGraphicLifecycle(
  motion: MotionSpec,
  localMs: number,
  totalMs: number,
  lowMotion = false,
): GraphicMotionTransform {
  const safeTotal = Math.max(100, totalMs);
  const inDur = Math.min(motion.in.durationMs, safeTotal * 0.6);
  const outDur = motion.out.anim === "hold" ? 0 : Math.min(motion.out.durationMs, safeTotal * 0.35);

  const inT = evaluateMotionIn(
    motion.in.anim,
    inDur > 0 ? localMs / inDur : 1,
    motion.in.easing,
    lowMotion,
  );

  if (outDur > 0 && localMs > safeTotal - outDur) {
    const remaining = clamp01((safeTotal - localMs) / outDur);
    const outT = evaluateMotionOut(motion.out.anim, remaining, motion.out.easing, lowMotion);
    return {
      opacity: Math.min(inT.opacity, outT.opacity ?? 1),
      x: inT.x + (outT.x ?? 0),
      y: inT.y + (outT.y ?? 0),
      scale: inT.scale * (outT.scale ?? 1),
      blurPx: Math.max(inT.blurPx, outT.blurPx ?? 0),
      clipPath: outT.clipPath ?? inT.clipPath,
      revealFraction: inT.revealFraction,
    };
  }
  return inT;
}

export interface ParsedStatValue {
  prefix: string;
  target: number;
  decimals: number;
  useGrouping: boolean;
  suffix: string;
  raw: string;
}

/**
 * Parses a designer/transcript numeric string for deterministic count_up.
 * Never fabricates missing numbers: if no numeric token exists, returns null.
 */
export function parseStatValue(raw: string): ParsedStatValue | null {
  const text = String(raw || "").trim();
  const match = /^([^0-9+-]*)([+-]?[0-9][0-9,]*(?:\.[0-9]+)?)(.*)$/.exec(text);
  if (!match) return null;
  const [, prefix, numStr, suffix] = match;
  const cleanNum = numStr.replace(/,/g, "");
  const target = Number(cleanNum);
  if (!Number.isFinite(target)) return null;
  const dotIdx = cleanNum.indexOf(".");
  const decimals = dotIdx >= 0 ? cleanNum.length - dotIdx - 1 : 0;
  return {
    prefix,
    target,
    decimals,
    useGrouping: numStr.includes(","),
    suffix,
    raw: text,
  };
}

export function formatCountUpStat(raw: string, progress: number): string {
  const parsed = parseStatValue(raw);
  if (!parsed) return raw;
  const p = clamp01(progress);
  if (p >= 0.999) return parsed.raw;
  const current = parsed.target * p;
  const fixed = current.toFixed(parsed.decimals);
  const formatted = parsed.useGrouping
    ? Number(fixed).toLocaleString("en-US", {
        minimumFractionDigits: parsed.decimals,
        maximumFractionDigits: parsed.decimals,
      })
    : fixed;
  return `${parsed.prefix}${formatted}${parsed.suffix}`;
}

export function revealedCharCount(text: string, progress: number): number {
  const chars = Array.from(text);
  const p = clamp01(progress);
  return Math.min(chars.length, Math.max(0, Math.round(chars.length * p)));
}

export function sliceCodePoints(text: string, count: number): string {
  return Array.from(text).slice(0, Math.max(0, count)).join("");
}

export function resolveListRevealStates(
  itemCount: number,
  frame: number,
  fps: number,
  startFrame: number,
  motion: MotionSpec,
  anchors?: ReadonlyArray<{ frame: number }>,
  lowMotion = false,
): Array<{ visible: boolean; active: boolean; opacity: number; x: number; y: number }> {
  const safeFps = Math.max(1, fps);
  const inDurMs = Math.min(motion.in.durationMs, 420);
  const states: Array<{
    visible: boolean;
    active: boolean;
    opacity: number;
    x: number;
    y: number;
    triggerFrame: number;
  }> = [];

  for (let i = 0; i < itemCount; i += 1) {
    const triggerFrame =
      anchors && anchors[i]
        ? anchors[i].frame
        : startFrame + Math.round(((motion.staggerMs * i) / 1000) * safeFps);
    if (frame < triggerFrame) {
      states.push({ visible: false, active: false, opacity: 0, x: 0, y: 0, triggerFrame });
      continue;
    }
    // Offset by +1 frame so the exact boundary frame (e.g. f60, f100, f150) is visibly entering.
    const localMs = ((frame - triggerFrame + 1) / safeFps) * 1000;
    const progress = inDurMs > 0 ? clamp01(localMs / inDurMs) : 1;
    const tr = evaluateMotionIn(motion.in.anim, progress, motion.in.easing, lowMotion);
    states.push({
      visible: true,
      active: false,
      opacity: tr.opacity,
      x: tr.x,
      y: tr.y,
      triggerFrame,
    });
  }

  let latestVisible = -1;
  for (let i = 0; i < states.length; i += 1) {
    if (states[i].visible) latestVisible = i;
  }
  if (latestVisible >= 0) {
    states[latestVisible].active = true;
  }

  return states.map(({ visible, active, opacity, x, y }) => ({
    visible,
    active,
    opacity,
    x,
    y,
  }));
}
