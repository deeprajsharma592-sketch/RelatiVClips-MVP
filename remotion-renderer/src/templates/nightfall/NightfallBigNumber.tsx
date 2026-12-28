import React from "react";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import {
  cueAccent,
  cueTiming,
  enterProgress,
  exitAlpha,
  springPop,
  withAlpha,
} from "../tokens";
import { clamp, parseNumericValue, slotText } from "../motion-math";
import { GlassSheen, MicroIcon } from "./MicroUI";
import {
  glassCardStyle,
  nfDisplay,
  nfNumeric,
  nfText,
  nightfallPalette,
  overlineStyle,
} from "./theme";

/**
 * Nightfall `big_number`: compact glass card in the inset top zone (max 640px,
 * left aligned, auto height). Micro tag, 104–116px value (Anton for pure
 * numerals, Inter ExtraBold for words), small unit, accent underline sweep and
 * a tiny detail row.
 */
export const NightfallBigNumber: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const rawValue = slotText(slots, ["value", "number", "stat", "metric", "figure"]);
  if (!rawValue) return null;
  const unitSlot = slotText(slots, ["unit", "suffix"]);
  const label = slotText(slots, ["label", "caption", "description", "detail", "subtitle"]);
  const tag = slotText(slots, ["kicker", "overline", "eyebrow", "title", "heading"]) || "Key metric";
  const detail = slotText(slots, ["footnote", "note", "context", "micro"]);

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const parsed = parseNumericValue(rawValue);
  const countProgress = enterProgress(t, cue.t0 + 0.08, timing.settleS, timing.ease);
  const shown = parsed.formatAt(countProgress);
  const hasInlineUnit =
    parsed.numeric && parsed.suffix.trim().length > 0 && /[a-zA-Z%$]/.test(parsed.suffix);
  const showSeparateUnit =
    Boolean(unitSlot) &&
    !hasInlineUnit &&
    !rawValue.toLowerCase().includes(unitSlot.toLowerCase());
  const totalLen = shown.length + (showSeparateUnit ? Math.min(2, unitSlot.length * 0.45) : 0);

  const maxWidth = 620;
  const padLeft = 34;
  const padRight = 30;
  const innerWidth = maxWidth - padLeft - padRight;

  const numericFont = parsed.numeric;
  let valueSize = numericFont
    ? Math.floor(innerWidth / Math.max(1.6, totalLen * 0.5))
    : Math.floor(innerWidth / Math.max(1.6, totalLen * 0.58));
  valueSize = numericFont ? clamp(valueSize, 76, 116) : clamp(valueSize, 54, 104);

  const cardEnter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(cardEnter, exit);
  if (alpha <= 0.0005) return null;

  const pop = springPop(t, cue.t0 + 0.04, fps, { damping: 13, stiffness: 170, mass: 0.7 });
  const valueEnter = enterProgress(t, cue.t0 + 0.03, timing.fastS, timing.ease);
  const underline = enterProgress(t, cue.t0 + 0.16, timing.slowS, timing.ease);
  const detailEnter = enterProgress(t, cue.t0 + 0.22, timing.inS, timing.ease);
  const tagEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const top = Math.max(104, design.layout.safe_top + 8);

  return (
    <div
      data-motion-template="big_number"
      data-anchor="nightfall_inset"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        top,
        zIndex: 25,
        pointerEvents: "none",
        maxWidth,
        opacity: alpha,
      }}
    >
      <div
        style={{
          ...glassCardStyle(28),
          position: "relative",
          display: "inline-flex",
          flexDirection: "column",
          alignItems: "flex-start",
          maxWidth,
          padding: `24px ${padRight}px 24px ${padLeft}px`,
          overflow: "hidden",
          transform: `translate3d(0, ${((1 - cardEnter) * 26 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
            0.95 +
            0.05 * cardEnter
          ).toFixed(4)})`,
          transformOrigin: "0% 50%",
        }}
      >
        <GlassSheen accent={accent} width="36%" style={{ left: "6%" }} />
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 20,
            bottom: 20,
            width: 3,
            borderRadius: 999,
            background: `linear-gradient(180deg, ${accent}, ${withAlpha(p.accent2, 0.55)})`,
          }}
        />

        {/* Micro tag */}
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "5px 12px 5px 9px",
            borderRadius: 999,
            background: `linear-gradient(120deg, ${withAlpha("#FF6B6B", 0.16)}, ${withAlpha(p.accent, 0.16)})`,
            border: `1px solid ${withAlpha(p.accent, 0.28)}`,
            ...overlineStyle(design, "rgba(255, 226, 170, 0.92)"),
            fontSize: 18,
            letterSpacing: "0.15em",
            opacity: tagEnter,
            transform: `translate3d(0, ${((1 - tagEnter) * 10).toFixed(2)}px, 0)`,
            marginBottom: 10,
          }}
        >
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: 999,
              background: "#FF7A6B",
              boxShadow: "0 0 8px rgba(255,122,107,0.8)",
            }}
          />
          {tag}
        </div>

        {/* Value row */}
        <div
          style={{
            display: "flex",
            alignItems: "baseline",
            gap: 10,
            maxWidth: "100%",
          }}
        >
          <span
            style={{
              ...(numericFont ? nfNumeric(design) : nfDisplay(design)),
              fontSize: valueSize,
              lineHeight: 0.92,
              letterSpacing: numericFont ? "0.012em" : "-0.04em",
              color: p.ink,
              whiteSpace: "nowrap",
              fontVariantNumeric: "tabular-nums",
              textShadow: "0 10px 34px rgba(3, 7, 22, 0.4)",
              opacity: valueEnter,
              transform: `scale(${clamp(0.9 + 0.1 * pop, 0.85, 1.08).toFixed(4)})`,
              transformOrigin: "0% 64%",
            }}
          >
            {shown}
          </span>
          {showSeparateUnit ? (
            <span
              style={{
                ...nfDisplay(design),
                fontSize: Math.round(Math.min(54, Math.max(34, valueSize * 0.4))),
                lineHeight: 1,
                color: accent,
                letterSpacing: "-0.02em",
                opacity: valueEnter,
              }}
            >
              {unitSlot}
            </span>
          ) : null}
        </div>

        {/* Accent underline sweep */}
        <div
          style={{
            marginTop: 14,
            width: "100%",
            maxWidth: 380,
            height: 4,
            borderRadius: 999,
            background: `linear-gradient(90deg, ${accent} 0%, ${p.accent2} 62%, ${withAlpha(
              p.accent2,
              0,
            )} 100%)`,
            transform: `scaleX(${underline.toFixed(4)})`,
            transformOrigin: "0% 50%",
            boxShadow: `0 0 14px ${withAlpha(accent, 0.35)}`,
          }}
        />

        {/* Tiny detail row */}
        <div
          style={{
            marginTop: 14,
            display: "flex",
            alignItems: "flex-start",
            gap: 10,
            maxWidth: "100%",
            opacity: detailEnter,
            transform: `translate3d(0, ${((1 - detailEnter) * 10).toFixed(2)}px, 0)`,
          }}
        >
          <span
            style={{
              width: 26,
              height: 26,
              borderRadius: 8,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent2, 0.2),
              border: `1px solid ${withAlpha(p.accent2, 0.36)}`,
              color: "#D6DEFF",
            }}
          >
            <MicroIcon name="spark" size={13} />
          </span>
          <span
            style={{
              ...nfText(design),
              fontSize: 21,
              lineHeight: 1.24,
              letterSpacing: "-0.005em",
              color: "rgba(232, 238, 255, 0.82)",
              maxWidth: 470,
            }}
          >
            {detail || label || "Signal in motion"}
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 4 }}>
            {[0, 1, 2].map((i) => (
              <span
                key={`bn-dot-${i}`}
                style={{
                  width: 4,
                  height: 4,
                  borderRadius: 999,
                  background: i === 0 ? accent : "rgba(244,246,255,0.24)",
                }}
              />
            ))}
          </span>
        </div>
      </div>
    </div>
  );
};
