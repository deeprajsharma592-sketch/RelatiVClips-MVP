import React from "react";
import type { EditMotionCue } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import {
  cueAccent,
  cueTiming,
  displayFontCss,
  enterProgress,
  exitAlpha,
  springPop,
  textFontCss,
  withAlpha,
} from "./tokens";
import { clamp01, slotText, splitBalancedLines } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallQuote } from "./nightfall/NightfallQuote";

/**
 * `quote_tagline` — oversized accent quote glyph, line-mask reveal of the
 * quote text and an optional attribution line on a paper (or dark) card.
 */
export const QuoteTagline: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallQuote cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const quote = slotText(slots, ["quote", "text", "title", "tagline", "line"]);
  const attribution = slotText(slots, ["attribution", "author", "byline", "source", "label", "name"]);
  if (!quote && !attribution) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const toneSource = [
    slotText(slots, ["surface", "tone", "theme"]),
    String(cue.variant || ""),
  ]
    .join(" ")
    .toLowerCase();
  const darkMode = /dark|\bink\b/.test(toneSource) && !/paper|light/.test(toneSource);
  const cardBg = darkMode ? design.colors.ink : design.colors.paper;
  const fg = darkMode ? design.colors.surface : design.colors.ink;
  const mutedFg = darkMode ? withAlpha(design.colors.surface, 0.72) : design.colors.muted;

  const cardEnter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const cardAlpha = Math.min(cardEnter, exit);
  if (cardAlpha <= 0.0005) return null;

  const anchor = String(cue.anchor || "").toLowerCase();
  const anchorPct =
    anchor === "top" || anchor === "top_lane" ? 27 : anchor === "bottom" ? 50 : 41;

  const lines = splitBalancedLines(quote || attribution, design.layout.max_line_chars);
  const lineStagger = Math.max(0.06, timing.staggerS * 0.85);
  const lineDuration = Math.max(timing.inS, 0.3);
  const lineBaseStart = cue.t0 + 0.12;
  const lineEnd = lineBaseStart + Math.max(0, lines.length - 1) * lineStagger + lineDuration;
  const attrStart = lineEnd + 0.04;
  const attrEnter = enterProgress(t, attrStart, timing.inS, timing.ease);
  const dashProgress = enterProgress(t, attrStart + 0.04, timing.slowS, timing.ease);
  const glyphProgress = springPop(t, cue.t0 + 0.04, fps, {
    damping: 11,
    stiffness: 170,
    mass: 0.7,
  });
  const glyphFade = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);

  const cardTransform = `translate3d(0, ${((1 - cardEnter) * 42 + (1 - exit) * -18).toFixed(
    2,
  )}px, 0) scale(${(0.94 + 0.06 * cardEnter).toFixed(4)})`;

  return (
    <div
      data-motion-template="quote_tagline"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        right: design.layout.margin_x,
        top: `${anchorPct}%`,
        transform: "translate3d(0, -50%, 0)",
        zIndex: 25,
        pointerEvents: "none",
        opacity: cardAlpha,
      }}
    >
      <div
        style={{
          position: "relative",
          boxSizing: "border-box",
          width: "100%",
          padding: "48px 52px 48px 58px",
          borderRadius: 32,
          background: cardBg,
          color: fg,
          border: `1.5px solid ${withAlpha(fg, 0.1)}`,
          boxShadow: "0 34px 84px rgba(0,0,0,0.46), 0 0 0 1px rgba(255,255,255,0.06)",
          overflow: "hidden",
          transform: cardTransform,
          transformOrigin: "50% 50%",
        }}
      >
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 58,
            width: 104,
            height: 10,
            borderRadius: "0 0 8px 8px",
            background: accent,
            transform: `scaleX(${dashProgress.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />
        <div
          style={{
            marginBottom: 10,
            opacity: glyphFade,
            transform: `scale(${(0.5 + 0.5 * glyphProgress).toFixed(4)}) rotate(${(
              (1 - clamp01(glyphProgress)) * -10
            ).toFixed(2)}deg)`,
            transformOrigin: "0% 80%",
            width: 126,
            height: 92,
          }}
        >
          <svg width="126" height="92" viewBox="0 0 126 92" aria-hidden>
            <path
              d="M0 92 V54 C0 24 18 6 48 0 l8 17 C37 23 28 34 28 48 h20 v44 Z M66 92 V54 C66 24 84 6 114 0 l8 17 C103 23 94 34 94 48 h20 v44 Z"
              fill={accent}
            />
          </svg>
        </div>

        <div
          style={{
            fontFamily: displayFontCss(design),
            fontWeight: 400,
            fontSize: design.type.title,
            lineHeight: 1.02,
            letterSpacing: "0.012em",
            textTransform: "uppercase",
            color: fg,
          }}
        >
          {lines.map((line, idx) => {
            const p = enterProgress(
              t,
              lineBaseStart + idx * lineStagger,
              lineDuration,
              timing.ease,
            );
            return (
              <span
                key={`quote-line-${idx}-${line}`}
                style={{
                  display: "block",
                  overflow: "hidden",
                  paddingBottom: "0.08em",
                  marginBottom: "-0.08em",
                }}
              >
                <span
                  style={{
                    display: "block",
                    transform: `translate3d(0, ${((1 - p) * 116).toFixed(2)}%, 0)`,
                    opacity: clamp01(p * 1.5),
                  }}
                >
                  {line}
                </span>
              </span>
            );
          })}
        </div>

        {attribution ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 14,
              marginTop: 28,
              opacity: attrEnter * 0.95,
              transform: `translate3d(0, ${((1 - attrEnter) * 14).toFixed(2)}px, 0)`,
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: 42,
                height: 5,
                borderRadius: 999,
                background: accent,
                transform: `scaleX(${dashProgress.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            />
            <span
              style={{
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.label * 0.96),
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                lineHeight: 1.15,
                color: mutedFg,
              }}
            >
              {attribution}
            </span>
          </div>
        ) : null}
      </div>
    </div>
  );
};
