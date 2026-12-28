import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import { cueAccent, cueTiming, enterProgress, exitAlpha, withAlpha } from "../tokens";
import { clamp, clamp01, slotText } from "../motion-math";
import { NightfallBackdrop } from "./NightfallBackdrop";
import { DotGrid, EyebrowPill, GlassSheen, IndexTicks, MaskedLines, MicroIcon } from "./MicroUI";
import {
  floatY,
  glassCardStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  titleCaseCopy,
  wrapHeadline,
} from "./theme";

/**
 * Nightfall `quote_tagline`: opaque navy scene, faint giant outlined quote
 * glyph, 54–62px Inter ExtraBold title-case quote with masked line reveal,
 * thin accent rule, small attribution overline and tiny floating cards/dots.
 */
export const NightfallQuote: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const rawQuote = slotText(slots, ["quote", "text", "title", "tagline", "line"]);
  const attribution = slotText(slots, ["attribution", "author", "byline", "source", "label", "name"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]);
  if (!rawQuote && !attribution) return null;
  const quote = titleCaseCopy(rawQuote);

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(sceneEnter, exit);
  if (alpha <= 0.0005) return null;

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const contentWidth = W - marginX * 2;

  let quoteSize = quote.length <= 48 ? 62 : quote.length <= 90 ? 58 : 54;
  let lines = quote ? wrapHeadline(quote, quoteSize, contentWidth - 24, "balanced") : [];
  while (lines.length > 5 && quoteSize > 48) {
    quoteSize -= 2;
    lines = wrapHeadline(quote, quoteSize, contentWidth - 24, "balanced");
  }
  const lineHeight = Math.round(quoteSize * 1.16);
  const quoteBlockH = lines.length * lineHeight;
  const totalH = quoteBlockH + (quote ? 56 : 0) + (attribution ? 48 : 0);
  const blockTop = clamp(760 - totalH / 2, 300, 980);
  const linesStart = cue.t0 + 0.12;
  const lineStagger = Math.max(0.07, timing.staggerS * 0.95);
  const linesEnd = linesStart + Math.max(0, lines.length - 1) * lineStagger + 0.34;
  const ruleP = enterProgress(t, linesEnd - 0.06, timing.slowS, timing.ease);
  const attrP = enterProgress(t, linesEnd + 0.02, timing.inS, timing.ease);
  const glyphP = enterProgress(t, cue.t0 + 0.02, timing.slowS, timing.ease);
  const kickerP = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const floatIn = enterProgress(t, cue.t0 + 0.42, timing.inS, timing.ease);
  const footerP = enterProgress(t, cue.t0 + 0.52, timing.inS, timing.ease);
  const glyphFloat = floatY(t, 0.8, 6, 0.7);

  return (
    <AbsoluteFill
      data-motion-template="quote_tagline"
      data-anchor="nightfall_scene"
      style={{ zIndex: 25, pointerEvents: "none", overflow: "hidden", opacity: alpha }}
    >
      <NightfallBackdrop design={design} t={t} frame={Math.round(t * fps)} variant="scene" />
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(0, ${((1 - exit) * -16).toFixed(2)}px, 0) scale(${(
            1 -
            (1 - exit) * 0.015
          ).toFixed(4)})`,
          transformOrigin: "50% 46%",
        }}
      >
        {/* Overline row */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 134,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: kickerP,
            transform: `translate3d(0, ${((1 - kickerP) * -12).toFixed(2)}px, 0)`,
          }}
        >
          <EyebrowPill design={design} label={(kicker || "Quote").toUpperCase()} icon="quote" tone="glass" />
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.14em", color: "rgba(196,207,244,0.55)" }}>
              03 — 04
            </span>
            <IndexTicks count={4} active={2} accent={accent} inactive="rgba(244,246,255,0.2)" />
          </div>
        </div>

        {/* Faint giant quote glyph outline */}
        <div
          style={{
            position: "absolute",
            left: 22,
            top: 206,
            width: 520,
            height: 400,
            opacity: 0.55 * glyphP,
            transform: `translate3d(0, ${glyphFloat.toFixed(2)}px, 0) scale(${(0.96 + 0.04 * glyphP).toFixed(4)})`,
            transformOrigin: "0% 0%",
          }}
        >
          <svg width="520" height="400" viewBox="0 0 126 92" aria-hidden preserveAspectRatio="xMinYMin meet">
            <path
              d="M0 92 V54 C0 24 18 6 48 0 l8 17 C37 23 28 34 28 48 h20 v44 Z M66 92 V54 C66 24 84 6 114 0 l8 17 C103 23 94 34 94 48 h20 v44 Z"
              fill="none"
              stroke={withAlpha(p.accent2, 0.42)}
              strokeWidth="1.4"
              strokeLinejoin="round"
            />
          </svg>
        </div>

        {/* Dot grid top right */}
        <DotGrid
          cols={6}
          rows={3}
          gap={14}
          opacity={0.4 * kickerP}
          style={{ position: "absolute", right: marginX + 6, top: 236 }}
        />

        {/* Quote block */}
        <div style={{ position: "absolute", left: marginX, top: blockTop, width: contentWidth - 12 }}>
          {lines.length ? (
            <MaskedLines
              t={t}
              start={linesStart}
              stagger={lineStagger}
              duration={0.36}
              ease={timing.ease}
              lines={lines}
              style={{
                ...nfDisplay(design),
                fontSize: quoteSize,
                lineHeight: quoteSize * 1.16,
                color: p.ink,
                textShadow: "0 12px 40px rgba(2,5,18,0.5)",
              }}
            />
          ) : null}
          {quote ? (
            <div
              style={{
                marginTop: 26,
                display: "flex",
                alignItems: "center",
                gap: 14,
                transform: `scaleX(${ruleP.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            >
              <span
                style={{
                  width: 132,
                  height: 3,
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${accent} 0%, ${p.accent2} 70%, ${withAlpha(
                    p.accent2,
                    0,
                  )} 100%)`,
                  boxShadow: `0 0 14px ${withAlpha(accent, 0.4)}`,
                }}
              />
              <span style={{ width: 7, height: 7, borderRadius: 999, background: accent }} />
            </div>
          ) : null}
          {attribution ? (
            <div
              style={{
                marginTop: 22,
                display: "flex",
                alignItems: "center",
                gap: 12,
                opacity: attrP,
                transform: `translate3d(0, ${((1 - attrP) * 14).toFixed(2)}px, 0)`,
              }}
            >
              <span
                style={{
                  width: 42,
                  height: 42,
                  borderRadius: 999,
                  flex: "0 0 auto",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: `linear-gradient(150deg, ${withAlpha(p.accent2, 0.42)}, ${withAlpha(
                    p.accent2,
                    0.14,
                  )})`,
                  border: `1px solid ${withAlpha(p.accent2, 0.42)}`,
                  color: "#DCE4FF",
                }}
              >
                <MicroIcon name="quote" size={18} />
              </span>
              <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                <span
                  style={{
                    ...overlineStyle(design, "rgba(226, 233, 255, 0.86)"),
                    fontSize: 19,
                    letterSpacing: "0.14em",
                  }}
                >
                  {attribution}
                </span>
                <span
                  style={{
                    ...nfText(design),
                    fontSize: 15,
                    letterSpacing: "0.08em",
                    color: "rgba(196, 207, 244, 0.55)",
                  }}
                >
                  Shared note · 03
                </span>
              </div>
            </div>
          ) : null}
        </div>

        {/* Tiny floating cards */}
        <div
          style={{
            position: "absolute",
            left: 84,
            top: 1236,
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            padding: "12px 16px 12px 11px",
            width: 244,
            ...glassCardStyle(22),
            opacity: floatIn * 0.9,
            transform: `translate3d(0, ${(floatY(t, 0.4, 6) + (1 - floatIn) * 20).toFixed(2)}px, 0) rotate(-1.4deg)`,
            overflow: "hidden",
          }}
        >
          <GlassSheen accent={p.accent} width="40%" style={{ left: "8%" }} />
          <span
            style={{
              width: 36,
              height: 36,
              borderRadius: 12,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent, 0.2),
              border: `1px solid ${withAlpha(p.accent, 0.36)}`,
              color: p.accent,
            }}
          >
            <MicroIcon name="spark" size={16} />
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <span style={{ ...nfDisplay(design), fontSize: 19, color: p.ink, lineHeight: 1.1 }}>
              Save this
            </span>
            <span style={{ width: 108, height: 5, borderRadius: 999, background: "rgba(255,255,255,0.16)" }} />
          </div>
        </div>
        <div
          style={{
            position: "absolute",
            right: 78,
            top: 1186,
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "10px 16px 10px 10px",
            ...glassCardStyle(999),
            ...overlineStyle(design, "rgba(226, 233, 255, 0.76)"),
            fontSize: 16,
            letterSpacing: "0.13em",
            opacity: floatIn * 0.88,
            transform: `translate3d(0, ${(floatY(t, 2.4, 7) + (1 - floatIn) * 20).toFixed(2)}px, 0) rotate(1.2deg)`,
          }}
        >
          <span
            style={{
              width: 26,
              height: 26,
              borderRadius: 999,
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent2, 0.24),
              color: "#D6DEFF",
            }}
          >
            <MicroIcon name="quote" size={12} />
          </span>
          Worth keeping
        </div>
        <DotGrid
          cols={5}
          rows={3}
          gap={14}
          opacity={0.38 * footerP}
          style={{ position: "absolute", right: marginX + 10, top: 1300 }}
        />

        {/* Footer micro */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 1352,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: footerP * 0.85,
          }}
        >
          <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.16em", color: "rgba(196,207,244,0.55)" }}>
            {String(Math.max(1, lines.length)).padStart(2, "0")} LINES · ONE IDEA
          </span>
          <span style={{ width: 130, height: 1, background: "rgba(255,255,255,0.14)" }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};
