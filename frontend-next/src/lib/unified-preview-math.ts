/**
 * Exact browser-preview parity math matching `backend/pipeline/unified_edit/primitives.py`
 * and `backend/pipeline/unified_edit/compositor.py`.
 *
 * Every timing curve, number formatter, diagram step reveal, and scene boundary
 * transition (`cut` | `crossfade` | `dip_dark` | `dip_paper`) mirrors the Python
 * compositor so browser preview and final MP4 export agree frame-for-frame both
 * DURING and AFTER motion and transitions.
 */

import type { UnifiedScene } from "./unified-edit-api";

export interface UnifiedPaletteLike {
  primary: string;
  paper: string;
  ink: string;
  accent: string;
  dark: string;
  light_text: string;
  muted_text: string;
}

export const DEFAULT_UNIFIED_PALETTE: UnifiedPaletteLike = {
  primary: "#1B43D6",
  paper: "#F4F1EA",
  ink: "#141519",
  accent: "#2546D8",
  dark: "#0D0E12",
  light_text: "#F4F1EA",
  muted_text: "#8A857C",
};

export function clamp01(x: number): number {
  if (!Number.isFinite(x)) return 0;
  return Math.max(0, Math.min(1, x));
}

export function easeOutCubic(x: number): number {
  const t = clamp01(x);
  return 1 - (1 - t) ** 3;
}

export function resolvePaletteColor(
  value: unknown,
  fallback: string,
  palette?: Partial<UnifiedPaletteLike> | null,
): string {
  const p = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  if (typeof value !== "string" || !value.trim()) return fallback;
  const key = value.trim();
  if (key.startsWith("#") || key.startsWith("rgb")) return key;
  const lookup: Record<string, string> = {
    primary: p.primary,
    cobalt: p.primary,
    paper: p.paper,
    cream: p.paper,
    ink: p.ink,
    accent: p.accent,
    dark: p.dark,
    light_text: p.light_text,
    muted_text: p.muted_text,
  };
  return lookup[key.toLowerCase()] ?? fallback;
}

/**
 * Mirrors `surface_colors` in `backend/pipeline/unified_edit/surfaces.py`:
 *   - paper   -> (pal.paper, pal.ink, pal.primary)
 *   - dark    -> (pal.dark, pal.light_text, pal.accent)
 *   - primary -> (pal.primary, pal.light_text, pal.accent)
 */
export function resolveSurfaceColors(
  surfaceKey: string | undefined,
  palette?: Partial<UnifiedPaletteLike> | null,
): { bg: string; text: string; accent: string; muted: string } {
  const p = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const key = (surfaceKey ?? "primary").trim().toLowerCase();
  if (key === "paper") {
    return { bg: p.paper, text: p.ink, accent: p.primary, muted: p.muted_text };
  }
  if (key === "dark") {
    return { bg: p.dark, text: p.light_text, accent: p.accent, muted: p.muted_text };
  }
  return { bg: p.primary, text: p.light_text, accent: p.accent, muted: p.muted_text };
}

export interface CounterDisplayState {
  value: number;
  progress: number;
  prefix: string;
  suffix: string;
  formattedValue: string;
  text: string;
  settled: boolean;
}

/**
 * Mirrors `_draw_counter` in `backend/pipeline/unified_edit/primitives.py`:
 *   prog = ease_out_cubic(rel / max(0.25, dur * 0.72))
 *   val  = int(round(start_val + (end_val - start_val) * prog))
 *   text = f"{prefix}{val:,}{suffix}"
 */
export function computeCounterDisplay(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): CounterDisplayState {
  const rawStart = Number(params.start_value ?? 0);
  const rawEnd = Number(params.end_value ?? 100);
  const startVal = Number.isFinite(rawStart) ? rawStart : 0;
  const endVal = Number.isFinite(rawEnd) ? rawEnd : 100;
  const prefix =
    params.prefix !== undefined && params.prefix !== null
      ? String(params.prefix)
      : "";
  const suffix =
    params.suffix !== undefined && params.suffix !== null
      ? String(params.suffix)
      : "%";

  const safeDur = Math.max(0.001, Number.isFinite(dur) ? dur : 0.001);
  const safeRel = Math.max(0, Number.isFinite(rel) ? rel : 0);
  const rampDur = Math.max(0.25, safeDur * 0.72);
  const progress = easeOutCubic(safeRel / rampDur);
  const value = Math.round(startVal + (endVal - startVal) * progress);
  const formattedValue = value.toLocaleString("en-US");
  return {
    value,
    progress,
    prefix,
    suffix,
    formattedValue,
    text: `${prefix}${formattedValue}${suffix}`,
    settled: safeRel >= rampDur - 1e-6,
  };
}

export interface ConceptHeaderState {
  kicker: string;
  hero: string;
}

export function resolveConceptHeader(
  rel: number,
  params: Record<string, unknown>,
): ConceptHeaderState {
  let kicker = String(params.kicker ?? "");
  let hero = String(params.hero ?? "");
  const phases = Array.isArray(params.header_phases) ? params.header_phases : [];
  for (const ph of phases) {
    if (!ph || typeof ph !== "object") continue;
    const item = ph as Record<string, unknown>;
    const atRel = Number(item.at_rel ?? 0);
    if (rel >= (Number.isFinite(atRel) ? atRel : 0)) {
      if (item.kicker !== undefined) kicker = String(item.kicker);
      if (item.hero !== undefined) hero = String(item.hero);
    }
  }
  return { kicker, hero };
}

export interface ArcFlowNodeState {
  label: string;
  index: number;
  reached: boolean;
  x: number;
  y: number;
}

export interface ArcFlowState {
  progress: number;
  nodes: ArcFlowNodeState[];
  cursorX: number;
  cursorY: number;
  svgPath: string;
  activePolyline: string;
}

/**
 * Mirrors `_draw_arc_flow` in `backend/pipeline/unified_edit/primitives.py`.
 */
export function computeArcFlowState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): ArcFlowState {
  const rawNodes = Array.isArray(params.nodes) && params.nodes.length >= 2
    ? params.nodes.map((n) => String(n))
    : ["Idea", "Product", "Customer"];
  const nCount = rawNodes.length;
  const safeDur = Math.max(0.001, dur);
  const travelDelay = Number(params.travel_delay ?? 0.18);
  const travelDur = Number(
    params.travel_dur ?? Math.max(0.8, safeDur * 0.78),
  );
  const progress = clamp01(
    (rel - (Number.isFinite(travelDelay) ? travelDelay : 0.18)) /
      Math.max(0.1, Number.isFinite(travelDur) ? travelDur : 0.8),
  );

  // Match the compositor canvas, sample count and integer pixel positions.
  const xLeft = 1080 * 0.13;
  const xRight = 1080 * 0.87;
  const baseY = 1920 * Number(params.diagram_y_norm ?? 0.535);
  const archH = 1920 * Number(params.arc_height_norm ?? 0.055);
  const samples = 200;
  const pts: Array<[number, number]> = [];
  for (let i = 0; i < samples; i++) {
    const frac = i / (samples - 1);
    const x = xLeft + (xRight - xLeft) * frac;
    const y = baseY - archH * Math.sin(Math.PI * frac);
    pts.push([Math.floor(x), Math.floor(y)]);
  }
  const endIdx = Math.floor((samples - 1) * progress);
  const [cursorX, cursorY] = pts[endIdx];

  const nodes: ArcFlowNodeState[] = rawNodes.map((label, k) => {
    const frac = k / (nCount - 1);
    const idx = Math.round((samples - 1) * frac);
    const [x, y] = pts[idx];
    return {
      label,
      index: k,
      reached: idx <= endIdx,
      x,
      y,
    };
  });

  const toPoly = (slice: Array<[number, number]>) =>
    slice.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

  return {
    progress,
    nodes,
    cursorX,
    cursorY,
    svgPath: toPoly(pts),
    activePolyline: endIdx > 0 ? toPoly(pts.slice(0, endIdx + 1)) : "",
  };
}

export interface StepCardState {
  index: number;
  badge: string;
  label: string;
  visible: boolean;
  isLatest: boolean;
  slidePx: number;
}

/**
 * Mirrors `_draw_step_cards` in `backend/pipeline/unified_edit/primitives.py`.
 */
export function computeStepCardsState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): StepCardState[] {
  const nodes = Array.isArray(params.nodes) && params.nodes.length > 0
    ? params.nodes.map((n) => String(n))
    : ["Step 1", "Step 2", "Step 3"];
  const stepInterval = Math.max(0.25, (Math.max(0.1, dur) * 0.65) / nodes.length);
  const reveals = Array.isArray(params.reveal_sec) ? params.reveal_sec : [];
  return nodes.map((label, idx) => {
    const appearAt = reveals[idx] ?? idx * stepInterval;
    const visible = rel >= appearAt;
    const isLatest =
      idx === nodes.length - 1 || rel < (reveals[idx + 1] ?? (idx + 1) * stepInterval);
    const slidePx = visible
      ? Math.round(12 * (1 - easeOutCubic((rel - appearAt) * 5.5)))
      : 12;
    return {
      index: idx,
      badge: `0${idx + 1}`,
      label,
      visible,
      isLatest,
      slidePx,
    };
  });
}

export interface ComparisonCardState {
  side: "left" | "right";
  label: string;
  title: string;
  detail: string;
  highlight: boolean;
  visible: boolean;
  slidePx: number;
}

/**
 * Mirrors `_draw_comparison` in `backend/pipeline/unified_edit/primitives.py`.
 */
export function computeComparisonState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
): [ComparisonCardState, ComparisonCardState] {
  const leftRaw =
    params.left && typeof params.left === "object"
      ? (params.left as Record<string, unknown>)
      : { label: "WITHOUT", title: "Just a hobby", highlight: false };
  const rightRaw =
    params.right && typeof params.right === "object"
      ? (params.right as Record<string, unknown>)
      : { label: "WITH DISTRIBUTION", title: "Real business", highlight: true };

  const makeCard = (
    side: "left" | "right",
    raw: Record<string, unknown>,
    appearAt: number,
    defaultHi: boolean,
  ): ComparisonCardState => {
    const visible = rel >= appearAt;
    const slidePx = visible
      ? Math.round(14 * (1 - easeOutCubic((rel - appearAt) * 5.0)))
      : 14;
    return {
      side,
      label: String(raw.label ?? ""),
      title: String(raw.title ?? ""),
      detail: String(raw.detail ?? ""),
      highlight: Boolean(raw.highlight ?? defaultHi),
      visible,
      slidePx,
    };
  };

  const reveals = Array.isArray(params.reveal_sec) ? params.reveal_sec : [];
  return [
    makeCard("left", leftRaw, reveals[0] ?? 0.05, false),
    makeCard("right", rightRaw, reveals[1] ?? Math.min(0.55, Math.max(0.1, dur) * 0.32), true),
  ];
}

export type TransitionKind = "none" | "crossfade" | "dip_dark" | "dip_paper";

export interface SceneTransitionState {
  kind: TransitionKind;
  /** Scene layer rendered behind the incoming scene during crossfade or first half of dip */
  showOutgoing: boolean;
  /** Incoming scene opacity (0..1). For crossfade, ramps 0->1 with NO dark wash! */
  incomingOpacity: number;
  /** Dip color hex (only set for dip_dark / dip_paper; ALWAYS null for crossfade/cut) */
  dipColor: string | null;
  /** Dip wash opacity (0..1). Follows compositor V-curve peaking at phase=0.45. */
  dipOpacity: number;
}

/**
 * Mirrors scene boundary blending in `backend/pipeline/unified_edit/compositor.py`:
 *   - `cut`: instant switch (0ms dissolve, no wash)
 *   - `crossfade` (default when `transition_in` omitted): true alpha crossfade
 *     between outgoing scene and incoming scene (`Image.blend(prev, cur, alpha)`),
 *     with ZERO dark/paper wash!
 *   - `dip_dark` / `dip_paper`: `dip_dur = max(0.16, trans_sec * 1.6)`,
 *     phase < 0.45 fades outgoing -> dip color, phase >= 0.45 fades dip color -> incoming.
 */
export function computeSceneTransitionState(
  currentTime: number,
  activeScene: UnifiedScene | null,
  prevScene: UnifiedScene | null,
  transitionSec: number,
  palette?: Partial<UnifiedPaletteLike> | null,
): SceneTransitionState {
  const none: SceneTransitionState = {
    kind: "none",
    showOutgoing: false,
    incomingOpacity: 1,
    dipColor: null,
    dipOpacity: 0,
  };

  if (!activeScene || currentTime <= 0 || activeScene.start <= 0) {
    return none;
  }
  const style = String(activeScene.params?.transition_in ?? "crossfade")
    .trim()
    .toLowerCase();
  if (style === "cut") {
    return none;
  }

  const dtIn = currentTime - activeScene.start;
  if (dtIn < 0) return none;

  const p = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const safeTrans = Number.isFinite(transitionSec) ? Math.max(0, transitionSec) : 0.16;

  if (style === "dip_dark" || style === "dip_paper") {
    const dipDur = Math.max(0.16, safeTrans * 1.6);
    if (dtIn >= dipDur) return none;
    const phase = clamp01(dtIn / dipDur);
    const dipColor = style === "dip_paper" ? p.paper : p.dark;
    if (phase < 0.45) {
      return {
        kind: style,
        showOutgoing: Boolean(prevScene && prevScene.id !== activeScene.id),
        incomingOpacity: prevScene && prevScene.id !== activeScene.id ? 0 : 1,
        dipColor,
        dipOpacity: clamp01(phase / 0.45),
      };
    }
    return {
      kind: style,
      showOutgoing: false,
      incomingOpacity: 1,
      dipColor,
      dipOpacity: 1 - clamp01((phase - 0.45) / 0.55),
    };
  }

  // Default: crossfade
  if (
    safeTrans > 0 &&
    dtIn < safeTrans &&
    prevScene &&
    prevScene.id !== activeScene.id
  ) {
    return {
      kind: "crossfade",
      showOutgoing: true,
      incomingOpacity: clamp01(dtIn / safeTrans),
      dipColor: null,
      dipOpacity: 0,
    };
  }

  return none;
}

const NUMBER_WORDS: Record<string, number> = {
  zero: 0,
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  twenty: 20,
  thirty: 30,
  forty: 40,
  fifty: 50,
  sixty: 60,
  seventy: 70,
  eighty: 80,
  ninety: 90,
  hundred: 100,
  thousand: 1000,
};

/**
 * Extracts numeric values mentioned in a transcript (digits like "75", "1,000", "2.5"
 * and basic spoken words like "zero" or "seventy five") for deterministic counter
 * fact-checking against spoken audio.
 */
export function extractTranscriptNumbers(transcriptText: string): number[] {
  const found = new Set<number>();
  const digitMatches = transcriptText.matchAll(/\b\d[\d,]*(?:\.\d+)?\b/g);
  for (const m of digitMatches) {
    const num = Number(m[0].replace(/,/g, ""));
    if (Number.isFinite(num)) found.add(num);
  }
  const tokens = transcriptText
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, " ")
    .split(/[\s-]+/)
    .filter(Boolean);
  for (let i = 0; i < tokens.length; i++) {
    const a = NUMBER_WORDS[tokens[i]];
    if (a === undefined) continue;
    const b = i + 1 < tokens.length ? NUMBER_WORDS[tokens[i + 1]] : undefined;
    if (a >= 20 && a <= 90 && b !== undefined && b >= 1 && b <= 9) {
      found.add(a + b);
      i += 1;
    } else {
      found.add(a);
    }
  }
  return Array.from(found).sort((x, y) => x - y);
}

export function auditCounterAgainstTranscript(
  params: Record<string, unknown>,
  transcriptText: string,
): { grounded: boolean; endValue: number; transcriptNumbers: number[] } {
  const endValue = Number(params.end_value ?? 0);
  const transcriptNumbers = extractTranscriptNumbers(transcriptText);
  const grounded =
    Number.isFinite(endValue) &&
    transcriptNumbers.some((n) => Math.abs(n - endValue) < 1e-6);
  return { grounded, endValue, transcriptNumbers };
}

/** Normalized source window and destination for primitives._crop_speaker_frame.
 * Crop coordinates refer to the already mirrored image. */
export function speakerWindow(
  sourceAspect: number,
  targetAspect: number,
  params: Record<string, unknown>,
  progress: number,
) {
  const p = clamp01(progress);
  const amount = Math.min(0.35, Math.max(0, Number(params.zoom_amount ?? 0.05)));
  const motion = params.motion;
  const drift = motion === "drift_left" || motion === "drift_right";
  const zoom = 1 + (drift ? Math.max(0.05, amount)
    : motion === "push_in" ? amount * p
    : motion === "pull_out" ? amount * (1 - p)
    : motion === "punch_in" ? amount : 0);
  const dx = drift ? (motion === "drift_left" ? 1 : -1) * 0.03 * (0.5 - p) : 0;
  const fitWidth = params.fit_mode === "fit_width" || params.fit_mode === "contain";
  const height = fitWidth ? Math.min(1, targetAspect / sourceAspect) : 1;
  const top = fitWidth ? Math.min(1 - height, clamp01(Number(params.fit_y_norm ?? 0.05))) : 0;
  const w = (fitWidth ? 1 : Math.min(1, targetAspect / sourceAspect)) / zoom;
  const h = (fitWidth ? 1 : Math.min(1, sourceAspect / targetAspect)) / zoom;
  const x = Math.min(1 - w, Math.max(0, Number(params.crop_x ?? 0.5) + dx - w / 2));
  const y = Math.min(1 - h, Math.max(0, Number(params.crop_y ?? 0.5) - h / 2));
  return { x, y, w, h, top, height, flip: Boolean(params.flip_x) };
}

/** Timings for the compositor's default single kinetic headline. */
export function kineticHeadline(rel: number) {
  return {
    offset: Math.round(26 * (1 - easeOutCubic(rel * 6.5))),
    stroke: clamp01((rel - 0.2) / 0.22),
  };
}

/** Match surfaces.make_gradient_shade for the speaker layer. */
export function speakerShade(zone: unknown, strength = .7) {
  const peak = Math.round(225 * Math.min(.92, strength * 1.18));
  if (zone === "none" || peak <= 2) return "none";
  const stops = zone === "top" ? [[0,1],[24,.88],[40,.34],[58,0]]
    : zone === "both" ? [[0,.82],[22,.45],[42,0],[55,0],[78,.85],[100,1]]
    : [[46,0],[63,.36],[76,.88],[100,1]];
  return `linear-gradient(to bottom, ${stops.map(([y,a]) =>
    `rgba(0,0,0,${Math.floor(peak*a)/255}) ${y}%`).join(", ")})`;
}

/** Match Pillow textbbox centering, including italic overhang outside the advance. */
export function headlineInkOffset(m: TextMetrics) {
  return {
    x: (Math.max(0, m.actualBoundingBoxLeft) - Math.max(0, m.actualBoundingBoxRight - m.width)) / 2,
    y: (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent -
        m.fontBoundingBoxAscent + m.fontBoundingBoxDescent) / 2,
  };
}
