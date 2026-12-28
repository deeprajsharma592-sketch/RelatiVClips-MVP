import type { EditMotionCue, EditMotionItem } from "../types";

/** Pure, deterministic helpers shared by the motion v2 templates (no React/Remotion imports). */

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function clamp01(value: number): number {
  return clamp(value, 0, 1);
}

export function safeNumber(raw: unknown, fallback: number): number {
  if (typeof raw === "number" && Number.isFinite(raw)) return raw;
  if (typeof raw === "string" && raw.trim() !== "") {
    const parsed = Number(raw);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
}

export function nonEmptyString(raw: unknown): string {
  return typeof raw === "string" ? raw.trim() : "";
}

/** First non-empty string slot from a cue (accepts string/number values). */
export function slotText(slots: Record<string, unknown> | undefined, keys: readonly string[]): string {
  if (!slots) return "";
  for (const key of keys) {
    const raw = slots[key];
    if (typeof raw === "string") {
      const trimmed = raw.trim();
      if (trimmed) return trimmed;
    } else if (typeof raw === "number" && Number.isFinite(raw)) {
      return String(raw);
    }
  }
  return "";
}

/** Convert a hex colour to rgba(); non-hex strings are passed through unchanged. */
export function withAlpha(color: string | undefined, alpha: number, fallback = "#101114"): string {
  const a = clamp01(alpha);
  const raw = (color || "").trim() || fallback;
  let hex = raw;
  if (/^#[0-9a-fA-F]{3}$/.test(hex)) {
    hex = `#${hex[1]}${hex[1]}${hex[2]}${hex[2]}${hex[3]}${hex[3]}`;
  }
  if (/^#[0-9a-fA-F]{6}$/.test(hex)) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return `rgba(${r}, ${g}, ${b}, ${Math.round(a * 1000) / 1000})`;
  }
  return raw;
}

export interface ParsedNumericValue {
  /** True when the value contains a parseable numeric token. */
  numeric: boolean;
  prefix: string;
  suffix: string;
  target: number;
  decimals: number;
  useGrouping: boolean;
  /** Formats the value at eased progress 0..1, preserving exact prefix/unit suffix. */
  formatAt: (progress: number) => string;
}

/**
 * Splits a value such as "$1,200", "90%", "8 bags" or "-3.5x" into prefix,
 * numeric core and exact unit suffix. Count-up never drops or rewrites the unit.
 */
export function parseNumericValue(rawValue: string): ParsedNumericValue {
  const text = String(rawValue ?? "").trim();
  const match = /^([^0-9+-]*)([+-]?\d[\d,]*(?:\.\d+)?)([\s\S]*)$/.exec(text);
  if (!match) {
    return {
      numeric: false,
      prefix: "",
      suffix: "",
      target: 0,
      decimals: 0,
      useGrouping: false,
      formatAt: () => text,
    };
  }
  const prefix = match[1] || "";
  const numberCore = match[2] || "0";
  const suffix = match[3] || "";
  const clean = numberCore.replace(/,/g, "");
  const target = Number(clean);
  if (!Number.isFinite(target)) {
    return {
      numeric: false,
      prefix: "",
      suffix: "",
      target: 0,
      decimals: 0,
      useGrouping: false,
      formatAt: () => text,
    };
  }
  const decimals = numberCore.includes(".") ? numberCore.split(".")[1].length : 0;
  const useGrouping = numberCore.includes(",");
  const formatNumber = (value: number): string => {
    if (decimals === 0) {
      const rounded = Math.round(value);
      return useGrouping ? Math.round(rounded).toLocaleString("en-US") : String(rounded);
    }
    const fixed = value.toFixed(decimals);
    if (!useGrouping) return fixed;
    const [whole, frac] = fixed.split(".");
    return `${Number(whole).toLocaleString("en-US")}.${frac}`;
  };
  const formatAt = (progress: number): string => {
    const p = clamp01(progress);
    if (p >= 1) return `${prefix}${numberCore}${suffix}`;
    if (p <= 0) return `${prefix}${formatNumber(0)}${suffix}`;
    return `${prefix}${formatNumber(target * p)}${suffix}`;
  };
  return { numeric: true, prefix, suffix, target, decimals, useGrouping, formatAt };
}

/** Greedy deterministic word wrap into lines capped at maxChars characters. */
export function splitLines(text: string, maxChars: number): string[] {
  const limit = Math.max(6, Math.round(safeNumber(maxChars, 24)));
  const paragraphs = String(text || "").split(/\n+/);
  const lines: string[] = [];
  for (const paragraph of paragraphs) {
    const words = paragraph.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    let line = "";
    for (const word of words) {
      if (!line) {
        line = word;
      } else if (line.length + 1 + word.length <= limit) {
        line = `${line} ${word}`;
      } else {
        lines.push(line);
        line = word;
      }
    }
    if (line) lines.push(line);
  }
  return lines;
}

/** Word wrap with balanced line lengths (keeps 2-3 line quotes looking intentional). */
export function splitBalancedLines(text: string, maxChars: number): string[] {
  const trimmed = String(text || "").trim();
  if (!trimmed) return [];
  const limit = Math.max(6, Math.round(safeNumber(maxChars, 24)));
  if (trimmed.length <= limit) return [trimmed];
  const lineCount = Math.ceil(trimmed.length / limit);
  const balanced = Math.max(6, Math.ceil(trimmed.length / Math.max(1, lineCount)) + 2);
  return splitLines(trimmed, Math.min(limit + 4, balanced));
}

export function revealTimeFor(
  cue: EditMotionCue,
  slotNames: readonly string[],
  fallback: number,
): number {
  const reveals = Array.isArray(cue.reveals) ? cue.reveals : [];
  for (const name of slotNames) {
    const lower = name.toLowerCase();
    const match = reveals.find(
      (item) => item && typeof item.slot === "string" && item.slot.toLowerCase() === lower,
    );
    if (match && Number.isFinite(Number(match.t))) return Number(match.t);
  }
  const items = Array.isArray(cue.items) ? cue.items : [];
  for (const name of slotNames) {
    const lower = name.toLowerCase();
    const match = items.find(
      (item) => item && typeof item.slot === "string" && item.slot.toLowerCase() === lower,
    );
    if (match && match.t !== undefined && Number.isFinite(Number(match.t))) return Number(match.t);
  }
  return fallback;
}

export interface MotionItemEntry {
  key: string;
  slot: string;
  index: number;
  label: string;
  t: number;
  emphasis: boolean;
}

/**
 * Normalises cue items from `items[]`, `slots.item_1..N` or an array under
 * `slots.items` into a deterministic ordered list with reveal times.
 */
export function itemEntries(cue: EditMotionCue, staggerS: number): MotionItemEntry[] {
  const slots = (cue.slots || {}) as Record<string, unknown>;
  const entries: MotionItemEntry[] = [];
  const sourceItems: EditMotionItem[] = Array.isArray(cue.items)
    ? cue.items.filter((item): item is EditMotionItem => Boolean(item && typeof item === "object"))
    : [];

  const explicitTime = (raw: unknown): number => {
    if (raw === undefined || raw === null || raw === "") return NaN;
    const n = typeof raw === "number" ? raw : Number(raw);
    return Number.isFinite(n) ? n : NaN;
  };

  let index = 0;
  for (const item of sourceItems) {
    const slot = nonEmptyString(item.slot) || `item_${index + 1}`;
    const slotLabel = slotText(slots, [slot, `item_${index + 1}`, `item${index + 1}`]);
    const label = nonEmptyString(item.label) || slotLabel;
    if (!label) continue;
    let t = explicitTime(item.t);
    if (!Number.isFinite(t)) {
      t = revealTimeFor(
        cue,
        [slot, `item_${index + 1}`, `item${index + 1}`, `${slot}_label`],
        NaN,
      );
    }
    if (!Number.isFinite(t)) t = cue.t0 + index * Math.max(0, staggerS);
    entries.push({
      key: `${slot}-${index}`,
      slot,
      index,
      label,
      t,
      emphasis: Boolean(item.emphasis),
    });
    index += 1;
  }
  if (entries.length > 0) return entries;

  const arrayItems = slots.items;
  if (Array.isArray(arrayItems)) {
    arrayItems.forEach((raw, i) => {
      if (typeof raw === "string" && raw.trim()) {
        const slot = `item_${i + 1}`;
        const t = revealTimeFor(cue, [slot, `item${i + 1}`], cue.t0 + i * Math.max(0, staggerS));
        entries.push({ key: `${slot}-${i}`, slot, index: entries.length, label: raw.trim(), t, emphasis: false });
      } else if (raw && typeof raw === "object") {
        const rec = raw as Record<string, unknown>;
        const label = nonEmptyString(rec.label) || nonEmptyString(rec.text) || nonEmptyString(rec.value);
        if (!label) return;
        const slot = nonEmptyString(rec.slot) || `item_${i + 1}`;
        let t = explicitTime(rec.t);
        if (!Number.isFinite(t)) t = revealTimeFor(cue, [slot, `item_${i + 1}`], cue.t0 + entries.length * Math.max(0, staggerS));
        entries.push({ key: `${slot}-${entries.length}`, slot, index: entries.length, label, t, emphasis: Boolean(rec.emphasis) });
      }
    });
    if (entries.length > 0) return entries;
  }

  const slotKeys = Object.keys(slots)
    .map((key) => {
      const m = /^item[_-]?(\d+)$/i.exec(key);
      return m ? { key, order: Number(m[1]) } : null;
    })
    .filter((item): item is { key: string; order: number } => Boolean(item))
    .sort((a, b) => a.order - b.order);
  for (const { key, order } of slotKeys) {
    const label = slotText(slots, [key]);
    if (!label) continue;
    const i = entries.length;
    const t = revealTimeFor(
      cue,
      [key, `item_${order}`, `item${order}`],
      cue.t0 + i * Math.max(0, staggerS),
    );
    entries.push({
      key: `${key}-${i}`,
      slot: key,
      index: i,
      label,
      t,
      emphasis: false,
    });
  }
  return entries;
}

/** Heuristic Anton display sizing that avoids overflow on the 1080px canvas. */
export function fitDisplayFontSize(
  text: string,
  maxWidth: number,
  maxSize: number,
  minSize = 40,
): number {
  const cleaned = String(text || "").trim();
  if (!cleaned) return maxSize;
  const words = cleaned.split(/\s+/).filter(Boolean);
  const longestWord = words.reduce((acc, word) => Math.max(acc, word.length), 1);
  const byLongestWord = maxWidth / (longestWord * 0.52);
  const byArea = maxWidth / (Math.sqrt(Math.max(1, cleaned.length)) * 0.84);
  const size = Math.min(maxSize, byLongestWord, byArea);
  return Math.max(minSize, Math.floor(size));
}
