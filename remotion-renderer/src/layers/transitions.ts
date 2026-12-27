import type {
  EasingName,
  EditDocumentV2Input,
  ResolvedTransitionFrame,
  Transition,
  TransitionSideState,
  TransitionType,
} from "./types";

const EPS = 1e-6;
const DEFAULT_MAX_BLUR_PX = 24;

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

function clampSigned1(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(-1, value));
}

function neutralSide(opacity = 1): TransitionSideState {
  return {
    opacity: clamp01(opacity),
    offsetX: 0,
    offsetY: 0,
    clipReveal: clamp01(opacity),
    blurNorm: 0,
    blurPx: 0,
  };
}

/**
 * Evaluate a supported V2 easing curve on u in [0, 1].
 * Guaranteed smooth at both edges for `ease_in_out` and exact (0.5) at u = 0.5
 * for `linear` and `ease_in_out`.
 */
export function applyTransitionEasing(u: number, easing: EasingName = "ease_in_out"): number {
  const x = clamp01(u);
  switch (easing) {
    case "linear":
      return x;
    case "ease_in":
      return clamp01(x * x * x);
    case "ease_out":
      return clamp01(1 - Math.pow(1 - x, 3));
    case "hold":
      return x >= 0.5 - EPS ? 1 : 0;
    case "ease_in_out":
    default:
      // Cubic hermite smoothstep: f(0)=0, f'(0)=0, f(0.5)=0.5, f(1)=1, f'(1)=0.
      return clamp01(x * x * (3 - 2 * x));
  }
}

function buildSideStates(
  type: TransitionType,
  p: number,
  maxBlurPx = DEFAULT_MAX_BLUR_PX,
): {
  outgoing: TransitionSideState;
  incoming: TransitionSideState;
  blackoutOpacity: number;
} {
  const progress = clamp01(p);
  const safeMaxBlur = Number.isFinite(maxBlurPx) && maxBlurPx >= 0 ? maxBlurPx : DEFAULT_MAX_BLUR_PX;

  switch (type) {
    case "cut": {
      const switched = progress >= 0.5 - EPS;
      return {
        outgoing: neutralSide(switched ? 0 : 1),
        incoming: neutralSide(switched ? 1 : 0),
        blackoutOpacity: 0,
      };
    }

    case "cross_dissolve":
      return {
        outgoing: {
          opacity: clamp01(1 - progress),
          offsetX: 0,
          offsetY: 0,
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        incoming: {
          opacity: progress,
          offsetX: 0,
          offsetY: 0,
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        blackoutOpacity: 0,
      };

    case "fade_to_black": {
      if (progress <= 0.5) {
        const outOpacity = clamp01(1 - progress * 2);
        const blackoutOpacity = clamp01(progress * 2);
        return {
          outgoing: neutralSide(outOpacity),
          incoming: neutralSide(0),
          blackoutOpacity,
        };
      }
      const inOpacity = clamp01((progress - 0.5) * 2);
      const blackoutOpacity = clamp01(1 - (progress - 0.5) * 2);
      return {
        outgoing: neutralSide(0),
        incoming: neutralSide(inOpacity),
        blackoutOpacity,
      };
    }

    case "wipe_left": {
      const incomingReveal = progress;
      const outgoingReveal = clamp01(1 - progress);
      const insetLeftPct = ((1 - incomingReveal) * 100).toFixed(3);
      const outRightPct = (incomingReveal * 100).toFixed(3);
      return {
        outgoing: {
          opacity: outgoingReveal > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: 0,
          clipReveal: outgoingReveal,
          clipPath: `inset(0 ${outRightPct}% 0 0)`,
          blurNorm: 0,
          blurPx: 0,
        },
        incoming: {
          opacity: incomingReveal > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: 0,
          clipReveal: incomingReveal,
          clipPath: `inset(0 0 0 ${insetLeftPct}%)`,
          blurNorm: 0,
          blurPx: 0,
        },
        blackoutOpacity: 0,
      };
    }

    case "wipe_right": {
      const incomingReveal = progress;
      const outgoingReveal = clamp01(1 - progress);
      const insetRightPct = ((1 - incomingReveal) * 100).toFixed(3);
      const outLeftPct = (incomingReveal * 100).toFixed(3);
      return {
        outgoing: {
          opacity: outgoingReveal > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: 0,
          clipReveal: outgoingReveal,
          clipPath: `inset(0 0 0 ${outLeftPct}%)`,
          blurNorm: 0,
          blurPx: 0,
        },
        incoming: {
          opacity: incomingReveal > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: 0,
          clipReveal: incomingReveal,
          clipPath: `inset(0 ${insetRightPct}% 0 0)`,
          blurNorm: 0,
          blurPx: 0,
        },
        blackoutOpacity: 0,
      };
    }

    case "slide_up":
      return {
        outgoing: {
          opacity: progress < 1 ? 1 : 0,
          offsetX: 0,
          offsetY: clampSigned1(-progress),
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        incoming: {
          opacity: progress > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: clampSigned1(1 - progress),
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        blackoutOpacity: 0,
      };

    case "slide_down":
      return {
        outgoing: {
          opacity: progress < 1 ? 1 : 0,
          offsetX: 0,
          offsetY: clampSigned1(progress),
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        incoming: {
          opacity: progress > 0 ? 1 : 0,
          offsetX: 0,
          offsetY: clampSigned1(-(1 - progress)),
          clipReveal: 1,
          blurNorm: 0,
          blurPx: 0,
        },
        blackoutOpacity: 0,
      };

    case "blur_dissolve": {
      const blurNorm =
        progress <= EPS || progress >= 1 - EPS ? 0 : clamp01(Math.sin(Math.PI * progress));
      const blurPx = Math.round(blurNorm * safeMaxBlur * 1000) / 1000;
      return {
        outgoing: {
          opacity: clamp01(1 - progress),
          offsetX: 0,
          offsetY: 0,
          clipReveal: 1,
          blurNorm,
          blurPx,
        },
        incoming: {
          opacity: progress,
          offsetX: 0,
          offsetY: 0,
          clipReveal: 1,
          blurNorm,
          blurPx,
        },
        blackoutOpacity: 0,
      };
    }
  }
}

/**
 * Evaluate a single transition at an arbitrary timeline timestamp `time` (seconds).
 * Handles `dur = 0` without division by zero or NaN.
 */
export function evaluateTransitionAtTime(
  transition: Transition,
  time: number,
  maxBlurPx = DEFAULT_MAX_BLUR_PX,
): ResolvedTransitionFrame {
  const safeTime = Number.isFinite(time) ? time : 0;
  const t = Number.isFinite(transition.t) ? transition.t : 0;
  const dur =
    typeof transition.dur === "number" && Number.isFinite(transition.dur) && transition.dur > 0
      ? transition.dur
      : 0;
  const easing: EasingName = transition.easing ?? "ease_in_out";

  let progress: number;
  if (dur <= 0 || transition.type === "cut") {
    progress = safeTime >= t - EPS ? 1 : 0;
  } else {
    const start = t - dur / 2;
    const rawU = clamp01((safeTime - start) / dur);
    progress = applyTransitionEasing(rawU, easing);
  }

  const sides = buildSideStates(transition.type, progress, maxBlurPx);

  return {
    active:
      dur <= 0
        ? Math.abs(safeTime - t) <= EPS
        : safeTime >= t - dur / 2 - EPS && safeTime <= t + dur / 2 + EPS,
    transition,
    type: transition.type,
    progress,
    t,
    time: safeTime,
    beforeId: transition.before_id ?? null,
    afterId: transition.after_id ?? null,
    outgoing: sides.outgoing,
    incoming: sides.incoming,
    blackoutOpacity: sides.blackoutOpacity,
  };
}

/**
 * Resolve the active V2 transition at `(frame, fps)` from `doc.transitions`.
 * Returns a bounded, deterministic, NaN-free transition frame descriptor.
 */
export function resolveTransition(
  doc: EditDocumentV2Input,
  frame: number,
  fps?: number,
): ResolvedTransitionFrame {
  const docFps = typeof doc?.fps === "number" && Number.isFinite(doc.fps) && doc.fps > 0 ? doc.fps : 30;
  const safeFps = typeof fps === "number" && Number.isFinite(fps) && fps > 0 ? fps : docFps;
  const safeFrame = typeof frame === "number" && Number.isFinite(frame) ? frame : 0;
  const time = safeFrame / safeFps;

  const transitions = doc?.transitions;
  if (Array.isArray(transitions) && transitions.length > 0) {
    const frameHalf = 0.5 / safeFps;
    for (const transition of transitions) {
      if (!transition || typeof transition.t !== "number" || !Number.isFinite(transition.t)) {
        continue;
      }
      const dur =
        typeof transition.dur === "number" && Number.isFinite(transition.dur) && transition.dur > 0
          ? transition.dur
          : 0;
      const inWindow =
        dur <= 0
          ? Math.abs(time - transition.t) <= frameHalf + EPS
          : time >= transition.t - dur / 2 - EPS && time <= transition.t + dur / 2 + EPS;
      if (inWindow) {
        return evaluateTransitionAtTime(transition, time);
      }
    }
  }

  return {
    active: false,
    transition: null,
    type: null,
    progress: 0,
    t: 0,
    time,
    beforeId: null,
    afterId: null,
    outgoing: neutralSide(1),
    incoming: neutralSide(1),
    blackoutOpacity: 0,
  };
}
