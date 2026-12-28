import type { CSSProperties } from "react";
import type { ResolvedMotionDesign } from "../tokens";
import { displayFontCss, numericFontCss, textFontCss, withAlpha } from "../tokens";
import { splitBalancedLines, splitLines } from "../motion-math";

/** Nightfall v4 palette + typography + glass helpers shared by all scenes. */
export interface NightfallPalette {
  ink: string;
  muted: string;
  accent: string;
  accent2: string;
  paper: string;
  paperDeep: string;
  surface: string;
  onAccent: string;
  line: string;
  goldSoft: string;
  blueSoft: string;
}

export function nightfallPalette(design: ResolvedMotionDesign): NightfallPalette {
  const c = design.colors;
  return {
    ink: c.ink || "#F4F6FF",
    muted: c.muted || "#8E9AC2",
    accent: c.accent || "#FFC857",
    accent2: c.accent2 || "#6F8BFF",
    paper: c.paper || "#070B1A",
    paperDeep: "#050814",
    surface: c.surface || "#111A36",
    onAccent: c.on_accent || "#0A0F1F",
    line: c.line || "rgba(255,255,255,0.10)",
    goldSoft: withAlpha(c.accent || "#FFC857", 0.16, "#FFC857"),
    blueSoft: withAlpha(c.accent2 || "#6F8BFF", 0.18, "#6F8BFF"),
  };
}

/** Inter ExtraBold (display family at weight 400 in resolved Nightfall fonts). */
export const nfDisplay = (design: ResolvedMotionDesign): CSSProperties => ({
  fontFamily: displayFontCss(design),
  fontWeight: 400,
  letterSpacing: "-0.035em",
});

/** Inter Bold for micro labels, body, UI rows. */
export const nfText = (design: ResolvedMotionDesign): CSSProperties => ({
  fontFamily: textFontCss(design),
  fontWeight: 800,
  letterSpacing: "-0.01em",
});

export const nfNumeric = (design: ResolvedMotionDesign): CSSProperties => ({
  fontFamily: numericFontCss(design),
  fontWeight: 400,
  letterSpacing: "0.01em",
});

export function overlineStyle(design: ResolvedMotionDesign, color: string): CSSProperties {
  return {
    fontFamily: textFontCss(design),
    fontWeight: 800,
    fontSize: Math.max(16, Math.round(design.type.overline || 20)),
    letterSpacing: "0.16em",
    textTransform: "uppercase",
    lineHeight: 1.1,
    color,
  };
}

export function glassCardStyle(radius = 28): CSSProperties {
  return {
    borderRadius: radius,
    background:
      "linear-gradient(155deg, rgba(26, 37, 78, 0.74) 0%, rgba(12, 19, 44, 0.66) 55%, rgba(10, 15, 36, 0.74) 100%)",
    border: "1px solid rgba(255, 255, 255, 0.11)",
    boxShadow:
      "0 34px 78px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.13), 0 0 0 1px rgba(8, 12, 28, 0.3)",
    backdropFilter: "blur(18px) saturate(1.25)",
    WebkitBackdropFilter: "blur(18px) saturate(1.25)",
    boxSizing: "border-box",
  };
}

export function glassChipStyle(radius = 999): CSSProperties {
  return {
    borderRadius: radius,
    background:
      "linear-gradient(150deg, rgba(24, 34, 72, 0.72) 0%, rgba(11, 17, 40, 0.62) 100%)",
    border: "1px solid rgba(255, 255, 255, 0.12)",
    boxShadow:
      "0 16px 36px rgba(0, 0, 0, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.12)",
    backdropFilter: "blur(14px) saturate(1.2)",
    WebkitBackdropFilter: "blur(14px) saturate(1.2)",
    boxSizing: "border-box",
  };
}

/** Deterministic ambient float (px) from time + phase. */
export function floatY(t: number, phase = 0, amp = 5, speed = 0.9): number {
  const time = Math.max(0, t);
  return (
    Math.sin(time * speed + phase) * amp +
    Math.cos(time * speed * 0.61 + phase * 1.7) * amp * 0.32
  );
}

export function breatheScale(t: number, phase = 0, amp = 0.03, speed = 0.55): number {
  return 1 + Math.sin(Math.max(0, t) * speed + phase) * amp;
}

export function parseHexColor(color: string | undefined, fallback = "#6F8BFF"): string {
  const raw = String(color || "").trim();
  return /^#[0-9a-fA-F]{3,8}$/.test(raw) ? raw : fallback;
}

export function borderCss(design: ResolvedMotionDesign): string {
  const raw = String(design.layout.video_inset.border || "").trim();
  if (/^rgba?\(/i.test(raw)) return raw;
  if (/^#[0-9a-fA-F]{3,8}$/.test(raw)) return withAlpha(raw, 0.1, "#FFFFFF");
  return "rgba(255,255,255,0.10)";
}

/** Balanced word wrapping for Inter ExtraBold headlines (DP raggedness minimisation). */
export function wrapHeadline(
  text: string,
  fontSize: number,
  maxWidth: number,
  mode: "balanced" | "greedy" = "balanced",
): string[] {
  const cleaned = String(text || "").trim().replace(/\s+/g, " ");
  if (!cleaned) return [];
  // Inter ExtraBold average glyph width is ~0.56em; keep a little breathing room.
  const maxChars = Math.max(8, Math.floor(maxWidth / Math.max(8, fontSize * 0.56)));
  if (mode === "greedy") return splitLines(cleaned, maxChars);
  const words = cleaned.split(" ").filter(Boolean);
  if (words.length <= 1) return words.length ? [words[0]] : [];
  if (cleaned.length <= maxChars) return [cleaned];
  const n = words.length;
  const lineCountMin = Math.max(1, Math.ceil(cleaned.length / maxChars));
  const target = cleaned.length / lineCountMin;
  type State = { cost: number; lines: Array<[number, number]> };
  const dp: Array<State | null> = new Array(n + 1).fill(null);
  dp[0] = { cost: 0, lines: [] };
  for (let i = 1; i <= n; i += 1) {
    for (let j = 0; j < i; j += 1) {
      const prev = dp[j];
      if (!prev) continue;
      const slice = words.slice(j, i);
      const len = slice.join(" ").length;
      if (len > maxChars && slice.length > 1) continue;
      const slack = len - target;
      const cost = prev.cost + slack * slack + 6;
      const cur = dp[i];
      if (!cur || cost < cur.cost) {
        dp[i] = { cost, lines: [...prev.lines, [j, i]] };
      }
    }
  }
  const best = dp[n];
  if (!best) return splitLines(cleaned, maxChars);
  return best.lines.map(([a, b]) => words.slice(a, b).join(" "));
}

/** Fit a short display headline between min and max px. */
export function fitHeadlineSize(
  text: string,
  maxWidth: number,
  maxSize: number,
  minSize = 44,
  lines = 2,
): number {
  const cleaned = String(text || "").trim();
  if (!cleaned) return maxSize;
  const perLine = Math.max(6, Math.ceil(cleaned.length / Math.max(1, lines)));
  // Inter ExtraBold ~0.55em per char on average.
  const byWidth = maxWidth / (perLine * 0.56);
  return Math.max(minSize, Math.min(maxSize, Math.floor(byWidth)));
}

/** Split a value phrase into words for word-anchored masked reveals. */
export function wordsOf(text: string): string[] {
  return String(text || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
}

/** Convert ALL-CAPS slot copy to title case while preserving mixed-case copy. */
export function titleCaseCopy(text: string): string {
  const raw = String(text || "").trim();
  if (!raw) return "";
  const letters = raw.replace(/[^A-Za-z]/g, "");
  if (letters.length >= 2 && letters === letters.toUpperCase()) {
    return raw
      .toLowerCase()
      .replace(/\b[a-z]/g, (c) => c.toUpperCase());
  }
  return raw;
}
