"use client";

/**
 * Deterministic, mobile-legible TSX preview for `concept_diagram` metric cards:
 *   - `scoped_comparison`: Scope-labeled baseline vs candidate metric rows with
 *     zero-baseline bars, derived deltas, and mandatory benchmark provenance.
 *   - `live_meter`: Timed live meter synchronized to the video clock with exact
 *     readout, optional checkpoints, and playback-rate disclosure.
 *   - `stacked_ab_payoff`: Full-width vertical A/B payoff stack built for phones.
 *
 * Geometry, palette contrast guarantees, validation rules, number formatting,
 * and animation timing mirror `backend/pipeline/unified_edit/metric_cards.py` 1:1
 * on the 1080x1920 SVG viewBox.
 *
 * Honesty invariant: benchmark cards strictly require `workload`, `hardware`,
 * `preset`, and `evidence_kind` ("measured" | "illustrative"). Missing or invalid
 * inputs render an explicit fail-closed diagnostic card — never invented data.
 */

import React from "react";
import {
  DEFAULT_UNIFIED_PALETTE,
  clamp01,
  easeOutCubic,
  resolveConceptHeader,
  resolvePaletteColor,
  resolveSurfaceColors,
  type UnifiedPaletteLike,
} from "@/lib/unified-preview-math";
import {
  buildPreviewFontStack,
  fitTextBlock,
  type PreviewFontRole,
} from "@/lib/unified-typography";

export const METRIC_CARD_DIAGRAM_KINDS = [
  "scoped_comparison",
  "live_meter",
  "stacked_ab_payoff",
] as const;

export type MetricCardDiagramKind = (typeof METRIC_CARD_DIAGRAM_KINDS)[number];
export type EvidenceKind = "measured" | "illustrative";
export type BetterDirection = "lower" | "higher" | "neutral";
export type MeterMode = "elapsed" | "target_bar";
export type DeltaFormat = "auto" | "percent" | "absolute" | "ratio";

export function isMetricCardDiagramKind(
  value: unknown,
): value is MetricCardDiagramKind {
  const key = String(value ?? "").trim().toLowerCase();
  return (
    key === "scoped_comparison" ||
    key === "live_meter" ||
    key === "stacked_ab_payoff"
  );
}

const VALID_EVIDENCE_KINDS = new Set(["measured", "illustrative"]);
const VALID_BETTER_DIRECTIONS = new Set(["lower", "higher", "neutral"]);
const VALID_METER_MODES = new Set(["elapsed", "target_bar"]);
const VALID_DELTA_FORMATS = new Set(["auto", "percent", "absolute", "ratio"]);

const TIME_UNITS = new Set([
  "s",
  "sec",
  "secs",
  "second",
  "seconds",
  "ms",
  "min",
  "mins",
  "hr",
  "hrs",
]);
const ATTACH_SUFFIX_UNITS = new Set(["%", "×", "x", "°"]);
const CURRENCY_PREFIX_UNITS = new Set(["$", "€", "£", "₹"]);
const PLACEHOLDER_STRINGS = new Set([
  "tbd",
  "todo",
  "unknown",
  "n/a",
  "na",
  "none",
  "null",
  "?",
  "-",
  "--",
  "...",
  "placeholder",
  "example",
  "sample",
]);

const BASE_W = 1080;
const BASE_H = 1920;
const CARD_W = 936;
const CHROME_H = 88;
const LEGEND_H = 54;
const PROV_H = 128;
const DEFAULT_SCOPED_Y_NORM = 0.575;
const DEFAULT_METER_Y_NORM = 0.575;
const DEFAULT_AB_Y_NORM = 0.58;

const WHITE = "#FFFFFF";
const DARK_INK = "#141519";
const MUTED_SLATE = "#475569";
const LIGHT_SLATE = "#64748B";
const TRACK_BG = "#E2E8F0";
const HAIRLINE_LIGHT = "#CBD5E1";

const MEASURED_FG = "#166534";
const MEASURED_BG = "#DCFCE7";
const MEASURED_BORDER = "#15803D";

const ILLUSTRATIVE_FG = "#92400E";
const ILLUSTRATIVE_BG = "#FEF3C7";
const ILLUSTRATIVE_BORDER = "#D97706";

const REGRESSED_FG = "#991B1B";
const REGRESSED_BG = "#FEE2E2";
const REGRESSED_BORDER = "#DC2626";

const NEUTRAL_FG = "#334155";
const NEUTRAL_BG = "#E2E8F0";
const NEUTRAL_BORDER = "#94A3B8";

const SCOPE_FG_FALLBACK = "#1E3A8A";

// ---------------------------------------------------------------------------
// Color & contrast helpers (mirrored 1:1 from metric_cards.py)
// ---------------------------------------------------------------------------

function parseHexRgb(hex: string): [number, number, number] {
  const clean = hex.trim().replace(/^#/, "");
  if (clean.length !== 6) return [20, 21, 25];
  const r = Number.parseInt(clean.slice(0, 2), 16);
  const g = Number.parseInt(clean.slice(2, 4), 16);
  const b = Number.parseInt(clean.slice(4, 6), 16);
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) {
    return [20, 21, 25];
  }
  return [r, g, b];
}

function rgbToHex(r: number, g: number, b: number): string {
  const byte = (v: number) =>
    Math.max(0, Math.min(255, Math.round(v)))
      .toString(16)
      .padStart(2, "0")
      .toUpperCase();
  return `#${byte(r)}${byte(g)}${byte(b)}`;
}

function mixHex(hexA: string, hexB: string, t: number): string {
  const w = clamp01(t);
  const a = parseHexRgb(hexA);
  const b = parseHexRgb(hexB);
  return rgbToHex(
    a[0] + (b[0] - a[0]) * w,
    a[1] + (b[1] - a[1]) * w,
    a[2] + (b[2] - a[2]) * w,
  );
}

function linearChannel(val: number): number {
  const c = val / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hexColor: string): number {
  const [r, g, b] = parseHexRgb(hexColor);
  return (
    0.2126 * linearChannel(r) +
    0.7152 * linearChannel(g) +
    0.0722 * linearChannel(b)
  );
}

export function contrastRatio(hexA: string, hexB: string): number {
  const la = relativeLuminance(hexA);
  const lb = relativeLuminance(hexB);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function pickReadableText(
  bgHex: string,
  darkHex = DARK_INK,
  lightHex = WHITE,
): string {
  return contrastRatio(bgHex, darkHex) >= contrastRatio(bgHex, lightHex)
    ? darkHex
    : lightHex;
}

function ensureContrastAgainst(
  fgHex: string,
  bgHex: string,
  minRatio: number,
  fallbackHex = DARK_INK,
): string {
  if (contrastRatio(fgHex, bgHex) >= minRatio) return fgHex;
  const target =
    contrastRatio(fallbackHex, bgHex) >= contrastRatio(WHITE, bgHex)
      ? fallbackHex
      : WHITE;
  for (let step = 1; step <= 20; step += 1) {
    const cand = mixHex(fgHex, target, step / 20);
    if (contrastRatio(cand, bgHex) >= minRatio) return cand;
  }
  return target;
}

export interface MetricPalette {
  surfaceBg: string;
  cardBg: string;
  chromeBg: string;
  subcardBg: string;
  footerBg: string;
  cardBorder: string;
  hairline: string;
  ink: string;
  mutedInk: string;
  accentBar: string;
  accentText: string;
  accentFg: string;
  baselineBar: string;
  trackBg: string;
  highlightBg: string;
  highlightBorder: string;
  scopeBg: string;
  scopeFg: string;
  scopeBorder: string;
}

export function resolveMetricPalette(
  surfaceKey: string | undefined,
  palette?: Partial<UnifiedPaletteLike> | null,
  accentOverride?: string,
): MetricPalette {
  const pal = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const surface = resolveSurfaceColors(surfaceKey, pal);
  const rawAccent = accentOverride ?? surface.accent;
  const isPaper = (surfaceKey ?? "primary").trim().toLowerCase() === "paper";

  const cardBg = isPaper ? WHITE : mixHex(pal.paper, WHITE, 0.72);
  const chromeBg = isPaper ? "#F4F1EA" : mixHex(pal.paper, cardBg, 0.45);
  const subcardBg = mixHex(cardBg, "#F1F5F9", 0.55);
  const footerBg = isPaper ? "#F8FAFC" : mixHex(pal.paper, "#E2E8F0", 0.42);
  const cardBorder = isPaper
    ? HAIRLINE_LIGHT
    : mixHex(pal.muted_text, pal.ink, 0.25);
  const hairline = mixHex(cardBg, "#94A3B8", 0.38);
  const ink = ensureContrastAgainst(pal.ink, cardBg, 7.0, DARK_INK);
  const mutedInk = ensureContrastAgainst(MUTED_SLATE, cardBg, 5.2, DARK_INK);

  const accentBar = ensureContrastAgainst(rawAccent, cardBg, 3.2, pal.primary);
  const accentText = ensureContrastAgainst(rawAccent, cardBg, 4.8, pal.primary);
  const accentFg = pickReadableText(accentBar, DARK_INK, WHITE);

  const highlightBg = mixHex(accentBar, WHITE, 0.91);
  const scopeBg = mixHex(pal.primary, WHITE, 0.9);
  const scopeFg = ensureContrastAgainst(
    pal.primary,
    scopeBg,
    5.2,
    SCOPE_FG_FALLBACK,
  );
  const scopeBorder = mixHex(pal.primary, WHITE, 0.72);

  return {
    surfaceBg: surface.bg,
    cardBg,
    chromeBg,
    subcardBg,
    footerBg,
    cardBorder,
    hairline,
    ink,
    mutedInk,
    accentBar,
    accentText,
    accentFg,
    baselineBar: LIGHT_SLATE,
    trackBg: TRACK_BG,
    highlightBg,
    highlightBorder: accentBar,
    scopeBg,
    scopeFg,
    scopeBorder,
  };
}

// ---------------------------------------------------------------------------
// Strict validation (never invent data or provenance defaults!)
// ---------------------------------------------------------------------------

function isFiniteNumber(val: unknown): val is number {
  return typeof val === "number" && Number.isFinite(val);
}

function isRealLabel(val: unknown): val is string {
  if (typeof val !== "string") return false;
  const trimmed = val.trim();
  if (!trimmed) return false;
  return !PLACEHOLDER_STRINGS.has(trimmed.toLowerCase());
}

function isBenchmarkRequired(
  diagramKind: string,
  params: Record<string, unknown>,
): boolean {
  if ("is_benchmark" in params) {
    return Boolean(params.is_benchmark);
  }
  if (diagramKind === "scoped_comparison" || diagramKind === "live_meter") {
    return true;
  }
  if (params.delta_value !== undefined && params.delta_value !== null) {
    return true;
  }
  for (const key of ["panel_a", "panel_b"] as const) {
    const panel = params[key];
    if (
      panel &&
      typeof panel === "object" &&
      (panel as Record<string, unknown>).value !== undefined &&
      (panel as Record<string, unknown>).value !== null
    ) {
      return true;
    }
  }
  return false;
}

export function validateBenchmarkMetadata(
  params: Record<string, unknown>,
  required = true,
): string[] {
  const errors: string[] = [];
  const rawEv = params.evidence_kind;
  if (
    rawEv === undefined ||
    rawEv === null ||
    (typeof rawEv === "string" && !rawEv.trim())
  ) {
    if (required) {
      errors.push("evidence_kind is required ('measured' or 'illustrative')");
    }
  } else if (!VALID_EVIDENCE_KINDS.has(String(rawEv).trim().toLowerCase())) {
    errors.push(
      `evidence_kind must be 'measured' or 'illustrative', got ${String(rawEv)}`,
    );
  }

  for (const field of ["workload", "hardware", "preset"] as const) {
    const raw = params[field];
    if (
      raw === undefined ||
      raw === null ||
      (typeof raw === "string" && !raw.trim())
    ) {
      if (required) {
        errors.push(`${field} is required for benchmark numbers`);
      }
    } else if (!isRealLabel(raw)) {
      errors.push(
        `${field} must be a concrete non-placeholder label, got ${String(raw)}`,
      );
    }
  }
  return errors;
}

function validateDecimals(val: unknown, label: string, errors: string[]): void {
  if (val === undefined || val === null) return;
  if (!Number.isInteger(val) || (val as number) < 0 || (val as number) > 3) {
    errors.push(`${label} must be an integer in [0, 3], got ${String(val)}`);
  }
}

function validateRevealList(
  times: unknown,
  durationSec: number,
  errors: string[],
  count: number,
): void {
  if (!Array.isArray(times) || times.length !== count) {
    errors.push(
      `reveal_sec must be ${count} sorted finite timestamps in [0, ${durationSec})`,
    );
    return;
  }
  let prev = -1;
  for (const t of times) {
    if (!isFiniteNumber(t) || t < 0 || t >= durationSec || t < prev) {
      errors.push(
        `reveal_sec must be ${count} sorted finite timestamps in [0, ${durationSec})`,
      );
      return;
    }
    prev = t;
  }
}

export function validateMetricCardParams(
  diagramKind: string,
  params: Record<string, unknown>,
  durationSec: number,
): string[] {
  const errors: string[] = [];
  const dkind = String(diagramKind).trim().toLowerCase();
  if (!isMetricCardDiagramKind(dkind)) {
    return [`Unknown metric_cards diagram_kind: ${diagramKind}`];
  }
  if (!isFiniteNumber(durationSec) || durationSec <= 0) {
    return [`scene duration_sec must be > 0, got ${String(durationSec)}`];
  }
  if (
    "is_benchmark" in params &&
    typeof params.is_benchmark !== "boolean"
  ) {
    errors.push("is_benchmark must be a boolean");
  }
  if ("diagram_y_norm" in params) {
    const y = params.diagram_y_norm;
    if (!isFiniteNumber(y) || y < 0.4 || y > 0.72) {
      errors.push("diagram_y_norm must be a finite number in [0.40, 0.72]");
    }
  }
  if ("better_direction" in params) {
    const bd = String(params.better_direction ?? "").trim().toLowerCase();
    if (!VALID_BETTER_DIRECTIONS.has(bd)) {
      errors.push(`Invalid better_direction: ${String(params.better_direction)}`);
    }
  }

  const reqBench = isBenchmarkRequired(dkind, params);
  errors.push(...validateBenchmarkMetadata(params, reqBench));

  if (dkind === "scoped_comparison") {
    const rows = params.rows;
    if (!Array.isArray(rows) || rows.length === 0) {
      errors.push("scoped_comparison requires non-empty rows list (1 to 4 rows)");
      return errors;
    }
    if (rows.length > 4) {
      errors.push(
        `scoped_comparison supports at most 4 mobile-legible rows, got ${rows.length}`,
      );
    }
    const hasTopScope = isRealLabel(params.scope);
    rows.forEach((raw, idx) => {
      if (!raw || typeof raw !== "object") {
        errors.push(`rows[${idx}] must be an object`);
        return;
      }
      const row = raw as Record<string, unknown>;
      if (!isRealLabel(row.label)) {
        errors.push(`rows[${idx}].label is required`);
      }
      if (!isRealLabel(row.scope) && !hasTopScope) {
        errors.push(`rows[${idx}].scope (or top-level scope) is required`);
      }
      const bval = row.baseline_value;
      const cval = row.candidate_value;
      if (bval !== undefined && bval !== null && !isFiniteNumber(bval)) {
        errors.push(`rows[${idx}].baseline_value must be a finite number or null`);
      }
      if (cval !== undefined && cval !== null && !isFiniteNumber(cval)) {
        errors.push(`rows[${idx}].candidate_value must be a finite number or null`);
      }
      if (
        (bval === undefined || bval === null) &&
        (cval === undefined || cval === null)
      ) {
        errors.push(
          `rows[${idx}] requires at least one numeric baseline_value or candidate_value`,
        );
      }
      if (!row.allow_negative) {
        if (isFiniteNumber(bval) && bval < 0) {
          errors.push(`rows[${idx}].baseline_value must be >= 0 for zero-baseline bars`);
        }
        if (isFiniteNumber(cval) && cval < 0) {
          errors.push(`rows[${idx}].candidate_value must be >= 0 for zero-baseline bars`);
        }
      }
      if (row.bar_max !== undefined && row.bar_max !== null) {
        if (!isFiniteNumber(row.bar_max) || row.bar_max <= 0) {
          errors.push(`rows[${idx}].bar_max must be > 0`);
        }
      }
      if ("better_direction" in row) {
        const rbd = String(row.better_direction ?? "").trim().toLowerCase();
        if (!VALID_BETTER_DIRECTIONS.has(rbd)) {
          errors.push(
            `rows[${idx}].better_direction invalid: ${String(row.better_direction)}`,
          );
        }
      }
      if ("delta_format" in row) {
        const dfmt = String(row.delta_format ?? "").trim().toLowerCase();
        if (!VALID_DELTA_FORMATS.has(dfmt)) {
          errors.push(
            `rows[${idx}].delta_format invalid: ${String(row.delta_format)}`,
          );
        }
      }
      validateDecimals(row.decimals, `rows[${idx}].decimals`, errors);
    });
    if (params.reveal_sec !== undefined && params.reveal_sec !== null) {
      validateRevealList(params.reveal_sec, durationSec, errors, rows.length);
    }
  } else if (dkind === "live_meter") {
    if (!isRealLabel(params.label)) {
      errors.push("live_meter requires a non-empty label");
    }
    if (!isRealLabel(params.scope)) {
      errors.push("live_meter requires a non-empty scope");
    }
    if (!isFiniteNumber(params.end_value)) {
      errors.push("live_meter requires a finite numeric end_value");
    }
    const startV = params.start_value ?? 0;
    if (!isFiniteNumber(startV)) {
      errors.push("live_meter start_value must be a finite number");
    }
    const mode = String(params.meter_mode ?? "elapsed").trim().toLowerCase();
    if (!VALID_METER_MODES.has(mode)) {
      errors.push(`live_meter invalid meter_mode: ${mode}`);
    }
    if (params.max_value !== undefined && params.max_value !== null) {
      if (!isFiniteNumber(params.max_value) || params.max_value <= 0) {
        errors.push("live_meter max_value must be > 0");
      }
    }
    if (params.target_value !== undefined && params.target_value !== null) {
      if (!isFiniteNumber(params.target_value) || params.target_value < 0) {
        errors.push("live_meter target_value must be a finite number >= 0");
      }
    }
    if (params.playback_rate !== undefined && params.playback_rate !== null) {
      if (!isFiniteNumber(params.playback_rate) || params.playback_rate <= 0) {
        errors.push("live_meter playback_rate must be > 0");
      }
    }
    const ms = params.meter_start_rel ?? 0.15;
    const defaultEnd = Math.min(durationSec * 0.78, Math.max(0.35, durationSec - 0.35));
    const me = params.meter_end_rel ?? defaultEnd;
    if (!isFiniteNumber(ms) || ms < 0 || ms >= durationSec) {
      errors.push("live_meter meter_start_rel must satisfy 0 <= meter_start_rel < duration_sec");
    }
    if (
      !isFiniteNumber(me) ||
      me <= (isFiniteNumber(ms) ? ms : 0) ||
      me > durationSec
    ) {
      errors.push(
        "live_meter meter_end_rel must satisfy meter_start_rel < meter_end_rel <= duration_sec",
      );
    }
    validateDecimals(params.decimals, "decimals", errors);
    if (params.checkpoints !== undefined && params.checkpoints !== null) {
      if (!Array.isArray(params.checkpoints) || params.checkpoints.length > 4) {
        errors.push("live_meter checkpoints must be a list of at most 4 items");
      } else {
        params.checkpoints.forEach((cp, i) => {
          const item = cp as Record<string, unknown>;
          if (
            !item ||
            typeof item !== "object" ||
            !isFiniteNumber(item.value) ||
            !isRealLabel(item.label)
          ) {
            errors.push(`checkpoints[${i}] requires numeric value and non-empty label`);
          }
        });
      }
    }
  } else if (dkind === "stacked_ab_payoff") {
    for (const key of ["panel_a", "panel_b"] as const) {
      const raw = params[key];
      if (!raw || typeof raw !== "object") {
        errors.push(`stacked_ab_payoff requires object ${key}`);
        continue;
      }
      const panel = raw as Record<string, unknown>;
      if (!isRealLabel(panel.title)) {
        errors.push(`${key}.title is required`);
      }
      if (panel.value !== undefined && panel.value !== null && !isFiniteNumber(panel.value)) {
        errors.push(`${key}.value must be a finite number or null`);
      }
      validateDecimals(panel.decimals, `${key}.decimals`, errors);
    }
    if (
      params.delta_value !== undefined &&
      params.delta_value !== null &&
      !isFiniteNumber(params.delta_value)
    ) {
      errors.push("delta_value must be a finite number or null");
    }
    if (reqBench && !isRealLabel(params.scope)) {
      const pa = params.panel_a as Record<string, unknown> | undefined;
      const pb = params.panel_b as Record<string, unknown> | undefined;
      if (!isRealLabel(pa?.scope) && !isRealLabel(pb?.scope)) {
        errors.push("stacked_ab_payoff with benchmark numbers requires a non-empty scope");
      }
    }
    if (params.reveal_sec !== undefined && params.reveal_sec !== null) {
      validateRevealList(params.reveal_sec, durationSec, errors, 2);
    }
  }

  return errors;
}

// ---------------------------------------------------------------------------
// Formatting & delta helpers (mirrored 1:1 from metric_cards.py)
// ---------------------------------------------------------------------------

function inferDecimals(value: number, unit: string, explicit?: number | null): number {
  if (explicit !== undefined && explicit !== null) {
    return Math.max(0, Math.min(3, Math.trunc(explicit)));
  }
  if (Math.abs(value - Math.round(value)) < 1e-9) return 0;
  if (CURRENCY_PREFIX_UNITS.has(unit) || unit.toUpperCase() === "USD") return 2;
  return 1;
}

export function formatMetricValue(
  value: number | null | undefined,
  unit = "",
  decimals?: number | null,
): string {
  if (!isFiniteNumber(value)) return "N/A";
  let num = Math.abs(value) < 1e-9 ? 0 : value;
  const u = String(unit ?? "").trim();
  const d = inferDecimals(num, u, decimals);
  const scale = 10 ** d;
  if (Math.abs(Math.round(num * scale) / scale) < 1e-9) {
    num = 0;
  }
  const formattedRaw = num.toLocaleString("en-US", {
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  });
  if (!u) return formattedRaw.replace(/^-/, "−");
  if (CURRENCY_PREFIX_UNITS.has(u)) {
    return formattedRaw.startsWith("-")
      ? `−${u}${formattedRaw.slice(1)}`
      : `${u}${formattedRaw}`;
  }
  const formatted = formattedRaw.replace(/^-/, "−");
  return ATTACH_SUFFIX_UNITS.has(u) ? `${formatted}${u}` : `${formatted} ${u}`;
}

export type DeltaTone = "improved" | "regressed" | "neutral";

export interface MetricDeltaResult {
  text: string;
  tone: DeltaTone;
  diff: number | null;
  pct: number | null;
  ratio: number | null;
}

function signedAbsDelta(diff: number, unit: string, decimals?: number | null): string {
  const sign = diff > 0 ? "+" : diff < 0 ? "−" : "";
  const u = String(unit ?? "").trim();
  if (u === "%") {
    const d = inferDecimals(Math.abs(diff), "", decimals);
    const numStr = Math.abs(diff).toLocaleString("en-US", {
      minimumFractionDigits: d,
      maximumFractionDigits: d,
    });
    return `${sign}${numStr} pp`;
  }
  return `${sign}${formatMetricValue(Math.abs(diff), u, decimals)}`;
}

export function computeMetricDelta(
  baseline: number | null | undefined,
  candidate: number | null | undefined,
  options: {
    unit?: string;
    betterDirection?: string;
    decimals?: number | null;
    deltaFormat?: string;
  } = {},
): MetricDeltaResult {
  if (!isFiniteNumber(baseline) || !isFiniteNumber(candidate)) {
    return { text: "Unmeasured", tone: "neutral", diff: null, pct: null, ratio: null };
  }
  const rawDiff = candidate - baseline;
  const diff = Math.abs(rawDiff) < 1e-9 ? 0 : rawDiff;
  const direction = String(options.betterDirection ?? "neutral")
    .trim()
    .toLowerCase();
  let tone: DeltaTone = "neutral";
  if (diff !== 0 && direction !== "neutral") {
    tone =
      direction === "lower"
        ? diff < 0
          ? "improved"
          : "regressed"
        : diff > 0
          ? "improved"
          : "regressed";
  }
  const pct = Math.abs(baseline) > 1e-9 ? ((candidate - baseline) / baseline) * 100 : null;
  const ratio = baseline > 0 && candidate > 0 ? candidate / baseline : null;
  const fmt = String(options.deltaFormat ?? "auto").trim().toLowerCase();
  const u = String(options.unit ?? "").trim();

  let text: string;
  if (diff === 0) {
    text = "No change";
  } else if (fmt === "ratio" && baseline > 0 && candidate > 0) {
    const isTime = TIME_UNITS.has(u.toLowerCase());
    if (direction === "lower" && candidate < baseline) {
      text = `${(baseline / candidate).toFixed(2)}× ${isTime ? "faster" : "lower"}`;
    } else if (direction === "lower" && candidate > baseline) {
      text = `${(candidate / baseline).toFixed(2)}× ${isTime ? "slower" : "higher"}`;
    } else if (direction === "higher" && candidate > baseline) {
      text = `${(candidate / baseline).toFixed(2)}× higher`;
    } else if (direction === "higher" && candidate < baseline) {
      text = `${(baseline / candidate).toFixed(2)}× lower`;
    } else {
      text = `${(candidate / baseline).toFixed(2)}×`;
    }
  } else if (fmt === "percent" && pct !== null) {
    const pd = Math.abs(pct) >= 10 || Math.abs(pct - Math.round(pct)) < 1e-6 ? 0 : 1;
    const sign = pct > 0 ? "+" : "−";
    text = `${sign}${Math.abs(pct).toFixed(pd)}%`;
  } else {
    text = signedAbsDelta(diff, u, options.decimals);
  }
  return { text, tone, diff, pct, ratio };
}

function deltaColors(tone: DeltaTone): [string, string, string] {
  if (tone === "improved") return [MEASURED_BG, MEASURED_FG, MEASURED_BORDER];
  if (tone === "regressed") return [REGRESSED_BG, REGRESSED_FG, REGRESSED_BORDER];
  return [NEUTRAL_BG, NEUTRAL_FG, NEUTRAL_BORDER];
}

function evidenceColors(
  evidenceKind: string | null | undefined,
): [string, string, string, string] | null {
  if (!evidenceKind) return null;
  const ev = evidenceKind.trim().toLowerCase();
  if (ev === "measured") {
    return ["MEASURED", MEASURED_BG, MEASURED_FG, MEASURED_BORDER];
  }
  if (ev === "illustrative") {
    return ["ILLUSTRATIVE", ILLUSTRATIVE_BG, ILLUSTRATIVE_FG, ILLUSTRATIVE_BORDER];
  }
  return null;
}

function extractProvenance(params: Record<string, unknown>): Array<[string, string]> {
  const out: Array<[string, string]> = [];
  for (const [key, label] of [
    ["workload", "WORKLOAD"],
    ["hardware", "HARDWARE"],
    ["preset", "PRESET"],
  ] as const) {
    if (isRealLabel(params[key])) {
      out.push([label, String(params[key]).trim()]);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Pure layout & animation state calculators (mirrored 1:1 from metric_cards.py)
// ---------------------------------------------------------------------------

interface CardFrame {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  w: number;
  h: number;
}

function computeCardFrame(cardH: number, yNorm: number): CardFrame {
  const x0 = (BASE_W - CARD_W) / 2;
  const cy = BASE_H * yNorm;
  const y0 = Math.max(24, Math.min(BASE_H - cardH - 24, cy - cardH / 2));
  return { x0, y0, x1: x0 + CARD_W, y1: y0 + cardH, w: CARD_W, h: cardH };
}

export interface ScopedRowState {
  index: number;
  label: string;
  scope: string;
  baselineValue: number | null;
  candidateValue: number | null;
  baselineText: string;
  candidateText: string;
  baselineFrac: number | null;
  candidateFrac: number | null;
  delta: MetricDeltaResult;
  visible: boolean;
  progress: number;
  slidePx: number;
  y0: number;
  h: number;
}

export function computeScopedComparisonState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
) {
  const rowsRaw = Array.isArray(params.rows) ? params.rows : [];
  const nRows = Math.max(1, Math.min(4, rowsRaw.length));
  const provenance = extractProvenance(params);
  const hasProv = provenance.length > 0;

  const rowH = ({ 1: 186, 2: 164, 3: 142, 4: 122 } as Record<number, number>)[nRows];
  const padY = 16;
  const gap = 14;
  const footerH = hasProv ? PROV_H : 0;
  const cardH =
    CHROME_H + LEGEND_H + padY * 2 + nRows * rowH + Math.max(0, nRows - 1) * gap + footerH;
  const yNorm = isFiniteNumber(params.diagram_y_norm)
    ? params.diagram_y_norm
    : DEFAULT_SCOPED_Y_NORM;
  const frame = computeCardFrame(cardH, yNorm);

  const safeDur = Math.max(0.05, dur);
  const safeRel = Math.max(0, rel);
  const reveals =
    Array.isArray(params.reveal_sec) && params.reveal_sec.length === rowsRaw.length
      ? params.reveal_sec.map((v) => Number(v))
      : Array.from({ length: nRows }, (_, i) => {
          const step = Math.min(0.32, (safeDur * 0.42) / Math.max(1, nRows));
          return Number((0.06 + i * step).toFixed(4));
        });

  const topScope = String(params.scope ?? "").trim();
  const topBetter = String(params.better_direction ?? "neutral").trim().toLowerCase();

  const rows: ScopedRowState[] = rowsRaw.slice(0, 4).map((item, idx) => {
    const raw = (item ?? {}) as Record<string, unknown>;
    const appearAt = reveals[idx] ?? 0;
    const visible = safeRel >= appearAt;
    const progress = visible ? easeOutCubic((safeRel - appearAt) / 0.42) : 0;
    const unit = String(raw.unit ?? "").trim();
    const decimals = isFiniteNumber(raw.decimals) ? Math.trunc(raw.decimals) : null;
    const better = String(raw.better_direction ?? topBetter).trim().toLowerCase();
    const deltaFormat = String(raw.delta_format ?? "auto").trim().toLowerCase();
    const bval = isFiniteNumber(raw.baseline_value) ? raw.baseline_value : null;
    const cval = isFiniteNumber(raw.candidate_value) ? raw.candidate_value : null;
    const vals = [bval, cval].filter((v): v is number => v !== null);
    const explicitMax = isFiniteNumber(raw.bar_max) && raw.bar_max > 0 ? raw.bar_max : null;
    const axisMax = explicitMax ?? (vals.length ? Math.max(...vals) : 1);
    const safeMax = axisMax > 0 ? axisMax : 1;

    return {
      index: idx,
      label: String(raw.label ?? "").trim(),
      scope: String(raw.scope ?? topScope).trim(),
      baselineValue: bval,
      candidateValue: cval,
      baselineText: bval !== null ? formatMetricValue(bval, unit, decimals) : "N/A",
      candidateText: cval !== null ? formatMetricValue(cval, unit, decimals) : "N/A",
      baselineFrac: bval !== null ? clamp01((bval / safeMax) * progress) : null,
      candidateFrac: cval !== null ? clamp01((cval / safeMax) * progress) : null,
      delta: computeMetricDelta(bval, cval, {
        unit,
        betterDirection: better,
        decimals,
        deltaFormat,
      }),
      visible,
      progress,
      slidePx: Math.round(18 * (1 - progress)),
      y0: frame.y0 + CHROME_H + LEGEND_H + padY + idx * (rowH + gap),
      h: rowH,
    };
  });

  return {
    frame,
    chromeH: CHROME_H,
    legendH: LEGEND_H,
    footerH,
    title: String(params.title ?? "").trim(),
    scope: topScope,
    evidenceKind: String(params.evidence_kind ?? "").trim().toLowerCase() || null,
    baselineLabel: String(params.baseline_label ?? "BEFORE").trim().toUpperCase(),
    candidateLabel: String(params.candidate_label ?? "AFTER").trim().toUpperCase(),
    provenance,
    rows,
    sourceNote: String(params.source_note ?? "").trim(),
  };
}

export function computeLiveMeterState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
) {
  const provenance = extractProvenance(params);
  const hasProv = provenance.length > 0;
  const bodyH = 428;
  const footerH = hasProv ? PROV_H : 0;
  const cardH = CHROME_H + bodyH + footerH;
  const yNorm = isFiniteNumber(params.diagram_y_norm)
    ? params.diagram_y_norm
    : DEFAULT_METER_Y_NORM;
  const frame = computeCardFrame(cardH, yNorm);

  const safeDur = Math.max(0.05, dur);
  const safeRel = Math.max(0, rel);
  const startV = isFiniteNumber(params.start_value) ? params.start_value : 0;
  const endV = Number(params.end_value);
  const unit = String(params.unit ?? "").trim();
  const decimals = isFiniteNumber(params.decimals) ? Math.trunc(params.decimals) : null;
  const targetV = isFiniteNumber(params.target_value) ? params.target_value : null;

  const mStart = isFiniteNumber(params.meter_start_rel) ? params.meter_start_rel : 0.15;
  const defaultEnd = Math.min(safeDur * 0.78, Math.max(0.35, safeDur - 0.35));
  const mEnd = isFiniteNumber(params.meter_end_rel)
    ? params.meter_end_rel
    : Math.max(mStart + 0.1, defaultEnd);
  const windowSec = Math.max(0.05, mEnd - mStart);
  const rawProgress = clamp01((safeRel - mStart) / windowSec);
  const currentV = startV + (endV - startV) * rawProgress;

  const axisMin = Math.min(startV, endV) >= 0 ? 0 : Math.min(startV, endV);
  const explicitMax = isFiniteNumber(params.max_value) ? params.max_value : null;
  const naturalMax = Math.max(endV, startV, targetV ?? axisMin);
  const axisMax =
    explicitMax !== null && explicitMax > axisMin
      ? explicitMax
      : naturalMax > axisMin
        ? naturalMax
        : axisMin + 1;
  const fillFrac = clamp01((currentV - axisMin) / (axisMax - axisMin));
  const targetFrac =
    targetV !== null ? clamp01((targetV - axisMin) / (axisMax - axisMin)) : null;

  const playbackRate = isFiniteNumber(params.playback_rate)
    ? params.playback_rate
    : null;
  let rateLabel = `${windowSec.toFixed(1)} s WINDOW`;
  let rateWarn = false;
  if (playbackRate !== null) {
    if (Math.abs(playbackRate - 1) <= 1e-3) {
      rateLabel = "REAL-TIME 1×";
      rateWarn = false;
    } else {
      rateLabel = `${Number(playbackRate.toPrecision(4))}× SPEED`;
      rateWarn = true;
    }
  }

  const checkpointsRaw = Array.isArray(params.checkpoints)
    ? params.checkpoints.slice(0, 4)
    : [];
  const checkpoints = checkpointsRaw.map((cp) => {
    const item = cp as Record<string, unknown>;
    const cv = Number(item.value);
    const frac = clamp01((cv - axisMin) / (axisMax - axisMin));
    const reached = endV >= startV ? currentV >= cv - 1e-6 : currentV <= cv + 1e-6;
    return {
      value: cv,
      label: String(item.label ?? "").trim(),
      frac,
      reached,
    };
  });

  return {
    frame,
    chromeH: CHROME_H,
    bodyH,
    footerH,
    label: String(params.label ?? "").trim(),
    scope: String(params.scope ?? "").trim(),
    evidenceKind: String(params.evidence_kind ?? "").trim().toLowerCase() || null,
    startText: formatMetricValue(axisMin, unit, decimals),
    endText: formatMetricValue(axisMax, unit, decimals),
    currentValue: currentV,
    currentText: formatMetricValue(currentV, unit, decimals),
    targetLabel: String(params.target_label ?? "").trim(),
    targetFrac,
    fillFrac,
    rawProgress,
    settled: safeRel >= mEnd - 1e-6,
    rateLabel,
    rateWarn,
    comparisonNote: String(params.comparison_note ?? "").trim(),
    checkpoints,
    provenance,
  };
}

export function computeStackedAbPayoffState(
  rel: number,
  dur: number,
  params: Record<string, unknown>,
) {
  const provenance = extractProvenance(params);
  const hasProv = provenance.length > 0;
  const pad = 20;
  const aH = hasProv ? 236 : 250;
  const connH = hasProv ? 84 : 88;
  const bH = hasProv ? 252 : 268;
  const footerH = hasProv ? PROV_H : 0;
  const cardH = CHROME_H + pad + aH + connH + bH + pad + footerH;
  const yNorm = isFiniteNumber(params.diagram_y_norm)
    ? params.diagram_y_norm
    : DEFAULT_AB_Y_NORM;
  const frame = computeCardFrame(cardH, yNorm);

  const safeDur = Math.max(0.05, dur);
  const safeRel = Math.max(0, rel);
  const rawReveals = params.reveal_sec;
  let tA = 0.05;
  let tB = Math.min(0.85, safeDur * 0.34);
  if (Array.isArray(rawReveals) && rawReveals.length === 2) {
    tA = Number(rawReveals[0]);
    tB = Number(rawReveals[1]);
  }

  const pa = ((params.panel_a ?? {}) as Record<string, unknown>);
  const pb = ((params.panel_b ?? {}) as Record<string, unknown>);
  const better = String(params.better_direction ?? "neutral").trim().toLowerCase();

  const aVal = isFiniteNumber(pa.value) ? pa.value : null;
  const bVal = isFiniteNumber(pb.value) ? pb.value : null;
  const aUnit = String(pa.unit ?? "").trim();
  const bUnit = String(pb.unit ?? aUnit).trim();
  const aDec = isFiniteNumber(pa.decimals) ? Math.trunc(pa.decimals) : null;
  const bDec = isFiniteNumber(pb.decimals) ? Math.trunc(pb.decimals) : null;
  const aText = aVal !== null ? formatMetricValue(aVal, aUnit, aDec) : "";
  const bText = bVal !== null ? formatMetricValue(bVal, bUnit, bDec) : "";

  const explicitPayoff = String(params.payoff_label ?? "").trim();
  const delta = computeMetricDelta(aVal, bVal, {
    unit: aUnit === bUnit ? aUnit : "",
    betterDirection: better,
    decimals: bDec ?? aDec,
  });
  let payoffLabel = "";
  let payoffTone: DeltaTone | "accent" = "neutral";
  if (explicitPayoff) {
    payoffLabel = explicitPayoff;
    payoffTone = aVal !== null && bVal !== null ? delta.tone : "accent";
  } else if (aVal !== null && bVal !== null && aUnit === bUnit) {
    payoffLabel = delta.text;
    payoffTone = delta.tone;
  }

  const aVisible = safeRel >= tA;
  const bVisible = safeRel >= tB;
  const aProg = aVisible ? easeOutCubic((safeRel - tA) / 0.32) : 0;
  const bProg = bVisible ? easeOutCubic((safeRel - tB) / 0.36) : 0;
  const yA0 = frame.y0 + CHROME_H + pad;
  const yConn0 = yA0 + aH;
  const yB0 = yConn0 + connH;

  return {
    frame,
    chromeH: CHROME_H,
    footerH,
    scope: String(params.scope ?? "").trim(),
    evidenceKind: String(params.evidence_kind ?? "").trim().toLowerCase() || null,
    provenance,
    payoffLabel,
    payoffTone,
    payoffNote: String(params.payoff_note ?? "").trim(),
    payoffVisible: bVisible,
    panelA: {
      badge: String(pa.badge ?? "A").trim(),
      label: String(pa.label ?? "BEFORE").trim().toUpperCase(),
      title: String(pa.title ?? "").trim(),
      detail: String(pa.detail ?? "").trim(),
      scope: String(pa.scope ?? "").trim(),
      metricText: aText,
      visible: aVisible,
      slidePx: Math.round(20 * (1 - aProg)),
      y0: yA0,
      h: aH,
    },
    connector: { y0: yConn0, h: connH },
    panelB: {
      badge: String(pb.badge ?? "B").trim(),
      label: String(pb.label ?? "AFTER").trim().toUpperCase(),
      title: String(pb.title ?? "").trim(),
      detail: String(pb.detail ?? "").trim(),
      scope: String(pb.scope ?? "").trim(),
      metricText: bText,
      visible: bVisible,
      slidePx: Math.round(22 * (1 - bProg)),
      y0: yB0,
      h: bH,
    },
  };
}

// ---------------------------------------------------------------------------
// Shared SVG helpers
// ---------------------------------------------------------------------------

function SvgFittedText({
  text,
  x,
  y,
  baseSize,
  maxWidth,
  fill,
  role = "extrabold",
  maxLines = 1,
  maxHeight,
  minSize = 18,
  anchor = "middle",
  wrap = false,
}: {
  text: string;
  x: number;
  y: number;
  baseSize: number;
  maxWidth: number;
  fill: string;
  role?: PreviewFontRole;
  maxLines?: number;
  maxHeight?: number;
  minSize?: number;
  anchor?: "start" | "middle" | "end";
  wrap?: boolean;
}) {
  if (!text.trim()) return null;
  const plan = fitTextBlock({
    text,
    baseSize,
    maxWidth,
    role,
    maxLines,
    maxHeight,
    minSize,
    wrap,
  });
  if (!plan.lines.length) return null;
  const step = plan.fontSize * plan.lineHeight;
  const firstY = y - ((plan.lines.length - 1) * step) / 2;
  const weight = role === "extrabold" ? 800 : 700;
  return (
    <text
      x={x}
      y={firstY}
      textAnchor={anchor}
      dominantBaseline="central"
      fill={fill}
      fontSize={plan.fontSize}
      fontWeight={weight}
      fontFamily={buildPreviewFontStack(role, plan.scriptProfile)}
      style={{ fontVariantNumeric: "tabular-nums" }}
    >
      {plan.lines.map((line, idx) => (
        <tspan key={`${idx}-${line}`} x={x} y={firstY + idx * step}>
          {line}
        </tspan>
      ))}
    </text>
  );
}

function measurePillWidth(text: string, fontSize: number, padX: number, maxWidth: number, minSize = 18): number {
  const plan = fitTextBlock({
    text,
    baseSize: fontSize,
    maxWidth: Math.max(24, maxWidth - padX * 2),
    role: "extrabold",
    maxLines: 1,
    minSize,
    wrap: false,
  });
  const tw = Math.max(0, ...plan.lineWidths);
  return Math.min(maxWidth, tw + padX * 2);
}

function PillSvg({
  text,
  cx,
  cy,
  height,
  bg,
  fg,
  border,
  fontSize,
  padX,
  maxWidth,
  borderWidth = 2,
  minSize = 18,
  testId,
}: {
  text: string;
  cx: number;
  cy: number;
  height: number;
  bg: string;
  fg: string;
  border: string;
  fontSize: number;
  padX: number;
  maxWidth: number;
  borderWidth?: number;
  minSize?: number;
  testId?: string;
}) {
  const pw = measurePillWidth(text, fontSize, padX, maxWidth, minSize);
  return (
    <g data-testid={testId}>
      <rect
        x={cx - pw / 2}
        y={cy - height / 2}
        width={pw}
        height={height}
        rx={height / 2}
        fill={bg}
        stroke={border}
        strokeWidth={borderWidth}
      />
      <SvgFittedText
        text={text}
        x={cx}
        y={cy}
        baseSize={fontSize}
        maxWidth={pw - padX * 2}
        fill={fg}
        minSize={minSize}
      />
    </g>
  );
}

function CardHeaderOverlay({
  header,
  textHex,
}: {
  header: { kicker: string; hero: string } | null;
  textHex: string;
}) {
  if (!header) return null;
  return (
    <g>
      {header.kicker ? (
        <SvgFittedText
          text={header.kicker}
          x={BASE_W * 0.49}
          y={BASE_H * 0.205}
          baseSize={50}
          maxWidth={BASE_W * 0.8}
          fill={textHex}
          role="sans"
          maxLines={2}
          wrap
        />
      ) : null}
      {header.hero ? (
        <SvgFittedText
          text={header.hero}
          x={BASE_W * 0.49}
          y={BASE_H * 0.29}
          baseSize={140}
          maxWidth={BASE_W * 0.82}
          fill={textHex}
          role="serif_italic"
          maxLines={2}
          maxHeight={BASE_H * 0.16}
          wrap
        />
      ) : null}
    </g>
  );
}

function CardShellAndChromeSvg({
  frame,
  chromeH,
  mp,
  scopeText,
  titleText,
  evidenceKind,
  clipId,
  shadowId,
}: {
  frame: CardFrame;
  chromeH: number;
  mp: MetricPalette;
  scopeText: string;
  titleText: string;
  evidenceKind: string | null;
  clipId: string;
  shadowId: string;
}) {
  const cy = frame.y0 + chromeH / 2;
  const ev = evidenceColors(evidenceKind);
  const badgeW = ev ? measurePillWidth(ev[0], 26, 20, 260, 18) : 0;
  const availLeft = frame.w - 56 - (badgeW > 0 ? badgeW + 20 : 0);
  const leftX = frame.x0 + 30;
  const scopeMax = availLeft * (titleText ? 0.52 : 1);
  const scopeW = scopeText
    ? measurePillWidth(scopeText.toUpperCase(), 24, 18, scopeMax, 18)
    : 0;

  return (
    <g>
      <defs>
        <clipPath id={clipId}>
          <rect x={frame.x0} y={frame.y0} width={frame.w} height={frame.h} rx={30} />
        </clipPath>
        <filter id={shadowId} x="-12%" y="-12%" width="124%" height="132%">
          <feDropShadow dx="0" dy="14" stdDeviation="16" floodColor="#0A0E18" floodOpacity="0.28" />
        </filter>
      </defs>
      <rect
        x={frame.x0}
        y={frame.y0}
        width={frame.w}
        height={frame.h}
        rx={30}
        fill={mp.cardBg}
        filter={`url(#${shadowId})`}
      />
      <g clipPath={`url(#${clipId})`}>
        <rect
          x={frame.x0}
          y={frame.y0}
          width={frame.w}
          height={chromeH}
          fill={mp.chromeBg}
        />
        <line
          x1={frame.x0}
          y1={frame.y0 + chromeH}
          x2={frame.x1}
          y2={frame.y0 + chromeH}
          stroke={mp.hairline}
          strokeWidth={2}
        />
      </g>
      {scopeText ? (
        <PillSvg
          text={scopeText.toUpperCase()}
          cx={leftX + scopeW / 2}
          cy={cy}
          height={46}
          bg={mp.scopeBg}
          fg={mp.scopeFg}
          border={mp.scopeBorder}
          fontSize={24}
          padX={18}
          maxWidth={scopeMax}
          testId="metric-card-scope-badge"
        />
      ) : null}
      {titleText ? (
        <SvgFittedText
          text={titleText}
          x={scopeText ? leftX + scopeW + 16 : leftX}
          y={cy}
          baseSize={scopeText ? 30 : 32}
          maxWidth={Math.max(40, availLeft - (scopeText ? scopeW + 16 : 0))}
          fill={mp.ink}
          role={scopeText ? "sans" : "extrabold"}
          anchor="start"
          minSize={20}
        />
      ) : null}
      {ev ? (
        <PillSvg
          text={ev[0]}
          cx={frame.x1 - 28 - badgeW / 2}
          cy={cy}
          height={48}
          bg={ev[1]}
          fg={ev[2]}
          border={ev[3]}
          fontSize={26}
          padX={20}
          maxWidth={badgeW}
          testId="metric-card-evidence-badge"
        />
      ) : null}
    </g>
  );
}

function ProvenanceFooterSvg({
  frame,
  footerH,
  mp,
  provenance,
  clipId,
}: {
  frame: CardFrame;
  footerH: number;
  mp: MetricPalette;
  provenance: Array<[string, string]>;
  clipId: string;
}) {
  if (!provenance.length || footerH <= 0) return null;
  const fy0 = frame.y1 - footerH;
  const padX = 28;
  const colW = (frame.w - padX * 2) / provenance.length;

  return (
    <g data-testid="metric-card-provenance">
      <g clipPath={`url(#${clipId})`}>
        <rect
          x={frame.x0}
          y={fy0}
          width={frame.w}
          height={footerH}
          fill={mp.footerBg}
        />
        <line
          x1={frame.x0}
          y1={fy0}
          x2={frame.x1}
          y2={fy0}
          stroke={mp.hairline}
          strokeWidth={2}
        />
        {provenance.map(([kLabel, vText], idx) => {
          const cx0 = frame.x0 + padX + idx * colW;
          const tx = cx0 + (idx > 0 ? 10 : 0);
          return (
            <g key={kLabel}>
              {idx > 0 ? (
                <line
                  x1={cx0 - 6}
                  y1={fy0 + 22}
                  x2={cx0 - 6}
                  y2={frame.y1 - 22}
                  stroke={mp.hairline}
                  strokeWidth={2}
                />
              ) : null}
              <SvgFittedText
                text={kLabel}
                x={tx}
                y={fy0 + 30}
                baseSize={22}
                maxWidth={colW - 22}
                fill={mp.mutedInk}
                anchor="start"
                minSize={16}
              />
              <SvgFittedText
                text={vText}
                x={tx}
                y={fy0 + 78}
                baseSize={28}
                maxWidth={colW - 22}
                maxHeight={68}
                maxLines={2}
                fill={mp.ink}
                role="sans"
                anchor="start"
                minSize={18}
                wrap
              />
            </g>
          );
        })}
      </g>
      <rect
        x={frame.x0}
        y={frame.y0}
        width={frame.w}
        height={frame.h}
        rx={30}
        fill="none"
        stroke={mp.cardBorder}
        strokeWidth={3}
      />
    </g>
  );
}

// ---------------------------------------------------------------------------
// Main exported component
// ---------------------------------------------------------------------------

export interface MetricCardPreviewProps {
  rel: number;
  dur: number;
  params: Record<string, unknown>;
  palette?: Partial<UnifiedPaletteLike> | null;
  surface?: string;
  includeSurface?: boolean;
}

export function MetricCardPreview({
  rel,
  dur,
  params,
  palette,
  surface,
  includeSurface = false,
}: MetricCardPreviewProps) {
  const dkind = String(params.diagram_kind ?? "scoped_comparison")
    .trim()
    .toLowerCase();
  const pal = { ...DEFAULT_UNIFIED_PALETTE, ...(palette ?? {}) };
  const surfaceKey = String(surface ?? params.surface ?? "primary");
  const surfaceCols = resolveSurfaceColors(surfaceKey, pal);
  const accentOverride = resolvePaletteColor(
    params.accent_color,
    surfaceCols.accent,
    pal,
  );
  const mp = resolveMetricPalette(surfaceKey, pal, accentOverride);
  const header = includeSurface ? resolveConceptHeader(rel, params) : null;
  const uid = React.useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const clipId = `rv-metric-clip-${uid}`;
  const shadowId = `rv-metric-shadow-${uid}`;

  // Fail closed when required benchmark labels or numeric data are missing.
  const errors = validateMetricCardParams(dkind, params, dur);
  if (errors.length > 0) {
    const errFrame = computeCardFrame(420, 0.56);
    return (
      <svg
        viewBox={`0 0 ${BASE_W} ${BASE_H}`}
        role="alert"
        aria-label={`Invalid metric card: ${errors.join("; ")}`}
        data-testid="metric-card-error"
        style={{ width: "100%", height: "100%", display: "block" }}
      >
        {includeSurface ? (
          <rect width={BASE_W} height={BASE_H} fill={surfaceCols.bg} />
        ) : null}
        <CardHeaderOverlay header={header} textHex={surfaceCols.text} />
        <rect
          x={errFrame.x0}
          y={errFrame.y0}
          width={errFrame.w}
          height={errFrame.h}
          rx={28}
          fill={REGRESSED_BG}
          stroke={REGRESSED_BORDER}
          strokeWidth={4}
        />
        <SvgFittedText
          text="MISSING REQUIRED METRIC METADATA"
          x={BASE_W / 2}
          y={errFrame.y0 + 78}
          baseSize={30}
          maxWidth={errFrame.w - 64}
          fill={REGRESSED_FG}
          minSize={22}
        />
        {errors.slice(0, 4).map((err, idx) => (
          <SvgFittedText
            key={`${idx}-${err}`}
            text={`• ${err}`}
            x={errFrame.x0 + 40}
            y={errFrame.y0 + 152 + idx * 62}
            baseSize={26}
            maxWidth={errFrame.w - 80}
            maxLines={2}
            fill={DARK_INK}
            role="sans"
            anchor="start"
            minSize={18}
            wrap
          />
        ))}
      </svg>
    );
  }

  if (dkind === "live_meter") {
    const st = computeLiveMeterState(rel, dur, params);
    const { frame } = st;
    const by0 = frame.y0 + st.chromeH;
    const cx = (frame.x0 + frame.x1) / 2;
    const tx0 = frame.x0 + 48;
    const tw = frame.w - 96;
    const barCy = by0 + 332;
    const barH = 34;
    const ty0 = barCy - barH / 2;
    const ty1 = barCy + barH / 2;
    const fw = st.fillFrac > 0.002 ? Math.min(tw, Math.max(barH, tw * st.fillFrac)) : 0;
    const aria = `${st.label}: ${st.currentText} (${st.scope}${
      st.evidenceKind ? `, ${st.evidenceKind}` : ""
    }${
      st.provenance.length
        ? `, ${st.provenance.map(([k, v]) => `${k}: ${v}`).join(", ")}`
        : ""
    })`;

    return (
      <svg
        viewBox={`0 0 ${BASE_W} ${BASE_H}`}
        role="img"
        aria-label={aria}
        data-testid="metric-card-live-meter"
        style={{ width: "100%", height: "100%", display: "block" }}
      >
        {includeSurface ? (
          <rect width={BASE_W} height={BASE_H} fill={surfaceCols.bg} />
        ) : null}
        <CardHeaderOverlay header={header} textHex={surfaceCols.text} />
        <CardShellAndChromeSvg
          frame={frame}
          chromeH={st.chromeH}
          mp={mp}
          scopeText={st.scope}
          titleText=""
          evidenceKind={st.evidenceKind}
          clipId={clipId}
          shadowId={shadowId}
        />
        <PillSvg
          text={st.rateLabel}
          cx={cx}
          cy={by0 + 54}
          height={40}
          bg={st.rateWarn ? ILLUSTRATIVE_BG : mp.subcardBg}
          fg={st.rateWarn ? ILLUSTRATIVE_FG : mp.mutedInk}
          border={st.rateWarn ? ILLUSTRATIVE_BORDER : mp.hairline}
          fontSize={22}
          padX={18}
          maxWidth={320}
          minSize={16}
          testId="live-meter-rate-badge"
        />
        <g data-testid="live-meter-value">
          <SvgFittedText
            text={st.currentText}
            x={cx}
            y={by0 + 150}
            baseSize={118}
            maxWidth={frame.w - 72}
            fill={mp.accentText}
            minSize={64}
          />
        </g>
        <SvgFittedText
          text={st.label}
          x={cx}
          y={by0 + 234}
          baseSize={38}
          maxWidth={frame.w - 84}
          fill={mp.ink}
          role="sans"
          minSize={24}
        />
        {st.comparisonNote ? (
          <SvgFittedText
            text={st.comparisonNote}
            x={cx}
            y={by0 + 276}
            baseSize={26}
            maxWidth={frame.w - 84}
            fill={mp.mutedInk}
            role="sans"
            minSize={18}
          />
        ) : null}
        <rect
          x={tx0}
          y={ty0}
          width={tw}
          height={barH}
          rx={barH / 2}
          fill={mp.trackBg}
          stroke={mp.hairline}
          strokeWidth={2}
        />
        {fw > 0 ? (
          <g data-testid="live-meter-fill">
            <rect
              x={tx0}
              y={ty0}
              width={fw}
              height={barH}
              rx={barH / 2}
              fill={mp.accentBar}
            />
            <circle cx={tx0 + fw - barH / 2} cy={barCy} r={9} fill={WHITE} />
          </g>
        ) : null}
        {st.targetFrac !== null ? (
          <g data-testid="live-meter-target">
            <line
              x1={tx0 + tw * st.targetFrac}
              y1={ty0 - 10}
              x2={tx0 + tw * st.targetFrac}
              y2={ty1 + 10}
              stroke={mp.ink}
              strokeWidth={4}
            />
            {st.targetLabel ? (
              <SvgFittedText
                text={st.targetLabel}
                x={Math.max(
                  tx0 + 240,
                  Math.min(
                    frame.x1 - 48,
                    tx0 + tw * st.targetFrac + (st.targetFrac > 0.65 ? 8 : 120),
                  ),
                )}
                y={ty0 - 22}
                baseSize={22}
                maxWidth={240}
                fill={mp.ink}
                anchor="end"
                minSize={16}
              />
            ) : null}
          </g>
        ) : null}
        {st.checkpoints.map((cp) => {
          const px = tx0 + tw * cp.frac;
          return (
            <g key={`${cp.value}-${cp.label}`}>
              <circle
                cx={px}
                cy={ty1 + 16}
                r={6}
                fill={cp.reached ? mp.accentBar : mp.hairline}
              />
              <SvgFittedText
                text={cp.label}
                x={Math.max(tx0 + 52, Math.min(tx0 + tw - 52, px))}
                y={ty1 + 42}
                baseSize={22}
                maxWidth={140}
                fill={cp.reached ? mp.ink : mp.mutedInk}
                role="sans"
                minSize={16}
              />
            </g>
          );
        })}
        {!st.checkpoints.length ? (
          <g>
            <SvgFittedText
              text={st.startText}
              x={tx0}
              y={by0 + 396}
              baseSize={26}
              maxWidth={200}
              fill={mp.mutedInk}
              role="sans"
              anchor="start"
              minSize={18}
            />
            <SvgFittedText
              text={st.endText}
              x={tx0 + tw}
              y={by0 + 396}
              baseSize={26}
              maxWidth={200}
              fill={mp.mutedInk}
              role="sans"
              anchor="end"
              minSize={18}
            />
          </g>
        ) : null}
        <ProvenanceFooterSvg
          frame={frame}
          footerH={st.footerH}
          mp={mp}
          provenance={st.provenance}
          clipId={clipId}
        />
        {!st.provenance.length ? (
          <rect
            x={frame.x0}
            y={frame.y0}
            width={frame.w}
            height={frame.h}
            rx={30}
            fill="none"
            stroke={mp.cardBorder}
            strokeWidth={3}
          />
        ) : null}
      </svg>
    );
  }

  if (dkind === "stacked_ab_payoff") {
    const st = computeStackedAbPayoffState(rel, dur, params);
    const { frame } = st;
    const px0 = frame.x0 + 28;
    const pw = frame.w - 56;
    const connY0 = st.connector.y0;
    const connH = st.connector.h;
    const connCy = connY0 + connH / 2;
    const cx = frame.x0 + frame.w / 2;
    const [pBg, pFg, pBorder] =
      st.payoffTone === "accent"
        ? [mp.accentBar, mp.accentFg, mp.accentBar]
        : deltaColors(st.payoffTone);
    const aria = `A/B comparison: ${st.panelA.title} vs ${st.panelB.title}${
      st.payoffLabel ? ` (${st.payoffLabel})` : ""
    }${st.evidenceKind ? `, ${st.evidenceKind}` : ""}${
      st.provenance.length
        ? `, ${st.provenance.map(([k, v]) => `${k}: ${v}`).join(", ")}`
        : ""
    }`;

    const renderPanel = (
      panel: typeof st.panelA,
      isPayoff: boolean,
      testId: string,
    ) => {
      if (!panel.visible) return null;
      const y0 = panel.y0 + panel.slidePx;
      const y1 = y0 + panel.h;
      const topCy = y0 + 46;
      const br = 22;
      const bx = px0 + 28 + br;
      const labelText = panel.scope
        ? `${panel.label}  ·  ${panel.scope.toUpperCase()}`
        : panel.label;
      const titleMaxW = panel.metricText ? pw - 322 : pw - 60;
      const titleCy =
        y0 +
        panel.h *
          (!panel.detail && !(isPayoff && st.payoffNote)
            ? 0.5
            : !(isPayoff && st.payoffNote)
              ? 0.46
              : 0.42);
      return (
        <g data-testid={testId}>
          <rect
            x={px0}
            y={y0}
            width={pw}
            height={panel.h}
            rx={22}
            fill={isPayoff ? mp.highlightBg : mp.subcardBg}
            stroke={isPayoff ? mp.highlightBorder : mp.hairline}
            strokeWidth={isPayoff ? 4 : 2}
          />
          <circle
            cx={bx}
            cy={topCy}
            r={br}
            fill={isPayoff ? mp.accentBar : mp.baselineBar}
          />
          <SvgFittedText
            text={panel.badge}
            x={bx}
            y={topCy}
            baseSize={26}
            maxWidth={br * 1.8}
            fill={isPayoff ? mp.accentFg : WHITE}
            minSize={16}
          />
          <SvgFittedText
            text={labelText}
            x={bx + br + 14}
            y={topCy}
            baseSize={26}
            maxWidth={pw - 110}
            fill={isPayoff ? mp.accentText : mp.mutedInk}
            anchor="start"
            minSize={18}
          />
          {panel.metricText ? (
            <SvgFittedText
              text={panel.metricText}
              x={px0 + pw - 28}
              y={y0 + panel.h * (isPayoff && st.payoffNote ? 0.46 : 0.5)}
              baseSize={isPayoff ? 62 : 54}
              maxWidth={240}
              fill={isPayoff ? mp.accentText : mp.ink}
              anchor="end"
              minSize={34}
            />
          ) : null}
          <SvgFittedText
            text={panel.title}
            x={px0 + 28}
            y={titleCy}
            baseSize={isPayoff ? 54 : 48}
            maxWidth={titleMaxW}
            maxHeight={panel.h * 0.42}
            maxLines={2}
            fill={mp.ink}
            anchor="start"
            minSize={30}
            wrap
          />
          {panel.detail ? (
            <SvgFittedText
              text={panel.detail}
              x={px0 + 28}
              y={y0 + panel.h * (isPayoff && st.payoffNote ? 0.69 : 0.76)}
              baseSize={32}
              maxWidth={pw - 56}
              fill={mp.mutedInk}
              role="sans"
              anchor="start"
              minSize={20}
            />
          ) : null}
          {isPayoff && st.payoffNote ? (
            <SvgFittedText
              text={st.payoffNote}
              x={px0 + 28}
              y={y1 - 30}
              baseSize={26}
              maxWidth={pw - 56}
              fill={mp.accentText}
              anchor="start"
              minSize={18}
            />
          ) : null}
        </g>
      );
    };

    return (
      <svg
        viewBox={`0 0 ${BASE_W} ${BASE_H}`}
        role="img"
        aria-label={aria}
        data-testid="metric-card-stacked-ab"
        style={{ width: "100%", height: "100%", display: "block" }}
      >
        {includeSurface ? (
          <rect width={BASE_W} height={BASE_H} fill={surfaceCols.bg} />
        ) : null}
        <CardHeaderOverlay header={header} textHex={surfaceCols.text} />
        <CardShellAndChromeSvg
          frame={frame}
          chromeH={st.chromeH}
          mp={mp}
          scopeText={st.scope}
          titleText={st.scope ? "" : "COMPARISON"}
          evidenceKind={st.evidenceKind}
          clipId={clipId}
          shadowId={shadowId}
        />
        {renderPanel(st.panelA, false, "stacked-ab-panel-a")}
        {st.payoffVisible ? (
          <g>
            <line
              x1={cx}
              y1={connY0 + 4}
              x2={cx}
              y2={connY0 + connH - 14}
              stroke={mp.accentBar}
              strokeWidth={4}
            />
            <polygon
              points={`${cx - 11},${connY0 + connH - 17} ${cx + 11},${connY0 + connH - 17} ${cx},${connY0 + connH - 6}`}
              fill={mp.accentBar}
            />
            {st.payoffLabel ? (
              <PillSvg
                text={st.payoffLabel}
                cx={cx}
                cy={connCy - 3}
                height={52}
                bg={pBg}
                fg={pFg}
                border={pBorder}
                fontSize={28}
                padX={24}
                maxWidth={pw * 0.72}
                borderWidth={3}
                minSize={20}
                testId="stacked-ab-payoff-pill"
              />
            ) : null}
          </g>
        ) : null}
        {renderPanel(st.panelB, true, "stacked-ab-panel-b")}
        <ProvenanceFooterSvg
          frame={frame}
          footerH={st.footerH}
          mp={mp}
          provenance={st.provenance}
          clipId={clipId}
        />
        {!st.provenance.length ? (
          <rect
            x={frame.x0}
            y={frame.y0}
            width={frame.w}
            height={frame.h}
            rx={30}
            fill="none"
            stroke={mp.cardBorder}
            strokeWidth={3}
          />
        ) : null}
      </svg>
    );
  }

  // Default: scoped_comparison
  const st = computeScopedComparisonState(rel, dur, params);
  const { frame } = st;
  const legY = frame.y0 + st.chromeH + st.legendH / 2;
  const swSize = 16;
  const lx = frame.x0 + 30;
  const baseLegendPlan = fitTextBlock({
    text: st.baselineLabel,
    baseSize: 24,
    maxWidth: 240,
    role: "extrabold",
    maxLines: 1,
    minSize: 18,
    wrap: false,
  });
  const baseLegendW = Math.max(0, ...baseLegendPlan.lineWidths);
  const cxLeg = lx + swSize + 10 + baseLegendW + 32;
  const rowX0 = frame.x0 + 26;
  const rowW = frame.w - 52;
  const aria = `Scoped comparison: ${st.scope || st.title}${
    st.evidenceKind ? `, ${st.evidenceKind}` : ""
  }${
    st.provenance.length
      ? `, ${st.provenance.map(([k, v]) => `${k}: ${v}`).join(", ")}`
      : ""
  }`;

  return (
    <svg
      viewBox={`0 0 ${BASE_W} ${BASE_H}`}
      role="img"
      aria-label={aria}
      data-testid="metric-card-scoped-comparison"
      style={{ width: "100%", height: "100%", display: "block" }}
    >
      {includeSurface ? (
        <rect width={BASE_W} height={BASE_H} fill={surfaceCols.bg} />
      ) : null}
      <CardHeaderOverlay header={header} textHex={surfaceCols.text} />
      <CardShellAndChromeSvg
        frame={frame}
        chromeH={st.chromeH}
        mp={mp}
        scopeText={st.scope || "COMPARISON"}
        titleText={st.title}
        evidenceKind={st.evidenceKind}
        clipId={clipId}
        shadowId={shadowId}
      />
      <rect
        x={lx}
        y={legY - swSize / 2}
        width={swSize}
        height={swSize}
        rx={4}
        fill={mp.baselineBar}
      />
      <SvgFittedText
        text={st.baselineLabel}
        x={lx + swSize + 10}
        y={legY}
        baseSize={24}
        maxWidth={240}
        fill={mp.mutedInk}
        anchor="start"
        minSize={18}
      />
      <rect
        x={cxLeg}
        y={legY - swSize / 2}
        width={swSize}
        height={swSize}
        rx={4}
        fill={mp.accentBar}
      />
      <SvgFittedText
        text={st.candidateLabel}
        x={cxLeg + swSize + 10}
        y={legY}
        baseSize={24}
        maxWidth={240}
        fill={mp.accentText}
        anchor="start"
        minSize={18}
      />
      {st.sourceNote ? (
        <SvgFittedText
          text={st.sourceNote}
          x={frame.x1 - 30}
          y={legY}
          baseSize={22}
          maxWidth={320}
          fill={mp.mutedInk}
          role="sans"
          anchor="end"
          minSize={16}
        />
      ) : null}
      <line
        x1={frame.x0 + 26}
        y1={frame.y0 + st.chromeH + st.legendH}
        x2={frame.x1 - 26}
        y2={frame.y0 + st.chromeH + st.legendH}
        stroke={mp.hairline}
        strokeWidth={1.5}
      />

      {st.rows.map((row) => {
        if (!row.visible) return null;
        const ry0 = row.y0 + row.slidePx;
        const rh = row.h;
        const topCy = ry0 + rh * 0.28;
        const [dbg, dfg, dborder] = deltaColors(row.delta.tone);
        const dpW = measurePillWidth(row.delta.text, 26, 16, 220, 18);
        const labelStr =
          row.scope && row.scope.toLowerCase() !== st.scope.toLowerCase()
            ? `${row.label}  ·  ${row.scope}`
            : row.label;
        const barX0 = rowX0 + 20;
        const valColW = 176;
        const trackW = rowW - 40 - valColW - 16;
        const barH = Math.max(10, Math.min(20, rh * 0.145));
        const bCy = ry0 + rh * 0.58;
        const cCy = ry0 + rh * 0.8;

        return (
          <g key={`${row.index}-${row.label}`} data-testid={`scoped-row-${row.index}`}>
            <rect
              x={rowX0}
              y={ry0}
              width={rowW}
              height={rh}
              rx={18}
              fill={mp.subcardBg}
              stroke={mp.hairline}
              strokeWidth={2}
            />
            <SvgFittedText
              text={labelStr}
              x={rowX0 + 20}
              y={topCy}
              baseSize={32}
              maxWidth={Math.max(120, rowW - dpW - 56)}
              fill={mp.ink}
              anchor="start"
              minSize={20}
            />
            <PillSvg
              text={row.delta.text}
              cx={rowX0 + rowW - 18 - dpW / 2}
              cy={topCy}
              height={40}
              bg={dbg}
              fg={dfg}
              border={dborder}
              fontSize={26}
              padX={16}
              maxWidth={dpW}
              minSize={18}
              testId={`scoped-delta-${row.index}`}
            />
            {(
              [
                [row.baselineFrac, bCy, mp.baselineBar, row.baselineText, mp.mutedInk, "sans"],
                [row.candidateFrac, cCy, mp.accentBar, row.candidateText, mp.ink, "extrabold"],
              ] as const
            ).map(([frac, cy, fillCol, txt, txtCol, role], bIdx) => (
              <g key={bIdx}>
                <rect
                  x={barX0}
                  y={cy - barH / 2}
                  width={trackW}
                  height={barH}
                  rx={barH / 2}
                  fill={mp.trackBg}
                />
                {frac !== null && frac > 0.002 ? (
                  <rect
                    x={barX0}
                    y={cy - barH / 2}
                    width={Math.min(trackW, Math.max(barH, trackW * frac))}
                    height={barH}
                    rx={barH / 2}
                    fill={fillCol}
                  />
                ) : frac !== null ? (
                  <line
                    x1={barX0 + 2}
                    y1={cy - barH / 2}
                    x2={barX0 + 2}
                    y2={cy + barH / 2}
                    stroke={fillCol}
                    strokeWidth={3}
                  />
                ) : null}
                <SvgFittedText
                  text={txt}
                  x={rowX0 + rowW - 20}
                  y={cy}
                  baseSize={30}
                  maxWidth={valColW}
                  fill={txtCol}
                  role={role}
                  anchor="end"
                  minSize={20}
                />
              </g>
            ))}
          </g>
        );
      })}

      <ProvenanceFooterSvg
        frame={frame}
        footerH={st.footerH}
        mp={mp}
        provenance={st.provenance}
        clipId={clipId}
      />
      {!st.provenance.length ? (
        <rect
          x={frame.x0}
          y={frame.y0}
          width={frame.w}
          height={frame.h}
          rx={30}
          fill="none"
          stroke={mp.cardBorder}
          strokeWidth={3}
        />
      ) : null}
    </svg>
  );
}

export default MetricCardPreview;
