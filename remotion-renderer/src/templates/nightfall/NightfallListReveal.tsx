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
import { clamp01, itemEntries, slotText } from "../motion-math";
import { GlassSheen, IndexTicks, MaskedLines, MicroIcon } from "./MicroUI";
import {
  glassCardStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  wrapHeadline,
} from "./theme";

/**
 * Nightfall `list_reveal`: compact top-zone glass card (<=640px, auto height).
 * Overline + ~34px title, rows with small numbered chip + 36–38px item text,
 * thin connector rail, active accent row glow and word-anchored reveals.
 */
export const NightfallListReveal: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const timing = cueTiming(design, cue);
  const slots = cue.slots || {};
  const rawTitle = slotText(slots, ["title", "headline", "heading"]);
  const overline = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const headerSlots = new Set(["title", "headline", "heading", "kicker", "overline", "eyebrow"]);
  const entries = itemEntries(cue, timing.staggerS).filter(
    (item) => !headerSlots.has(item.slot.toLowerCase()),
  );
  const title = rawTitle || (entries.length ? overline : "");
  const kicker = rawTitle ? overline : "";
  if (entries.length === 0 && !title) return null;

  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const n = entries.length;

  const cardEnter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(cardEnter, exit);
  if (alpha <= 0.0005) return null;

  const top = Math.max(104, design.layout.safe_top + 8);
  const cardMaxWidth = 640;
  const padLeft = 32;
  const padRight = 30;
  const innerWidth = cardMaxWidth - padLeft - padRight;

  let titleSize = 34;
  let titleLines = title ? wrapHeadline(title, titleSize, innerWidth, "balanced") : [];
  if (titleLines.length > 2) {
    titleSize = 30;
    titleLines = wrapHeadline(title, titleSize, innerWidth, "balanced").slice(0, 2);
  }
  const kickerBlock = kicker ? 28 : 0;
  const titleBlock = titleLines.length ? titleLines.length * Math.round(titleSize * 1.1) : 0;
  const underlineBlock = title ? 15 : 0;
  const headerHeight = kickerBlock + titleBlock + underlineBlock;

  const itemFont = n <= 3 ? 36 : n === 4 ? 33 : 30;
  const rowH = n <= 3 ? 54 : n === 4 ? 48 : 41;
  const rowGap = n <= 3 ? 5 : n === 4 ? 4 : 3;
  const rowStep = rowH + rowGap;
  const chipSize = n <= 3 ? 30 : 26;
  const listHeight = Math.max(0, n * rowH + Math.max(0, n - 1) * rowGap);
  const padTop = 22;
  const padBottom = n <= 3 ? 26 : 22;
  const titleEst = titleLines.reduce((m, line) => Math.max(m, line.length), 0) * titleSize * 0.56;
  const longestLabel = entries.reduce((m, item) => Math.max(m, item.label.length), 0);
  const rowEst = 8 + chipSize + 12 + longestLabel * itemFont * 0.56 + 12 + 24 + 10;
  const cardWidth = Math.min(
    cardMaxWidth,
    Math.max(
      entries.length > 0 ? 420 : 300,
      Math.ceil(rowEst + padLeft + padRight),
      Math.ceil(titleEst + padLeft + padRight),
    ),
  );

  const latestIndex = entries.reduce((acc, item, idx) => (t >= item.t - 0.0005 ? idx : acc), -1);
  const kickerEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const underline = enterProgress(t, cue.t0 + 0.14, timing.slowS, timing.ease);

  return (
    <div
      data-motion-template="list_reveal"
      data-anchor="nightfall_inset"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        top,
        zIndex: 25,
        pointerEvents: "none",
        maxWidth: cardMaxWidth,
        opacity: alpha,
      }}
    >
      <div
        style={{
          ...glassCardStyle(28),
          position: "relative",
          display: "inline-flex",
          flexDirection: "column",
          alignItems: "stretch",
          width: cardWidth,
          maxWidth: cardMaxWidth,
          padding: `${padTop}px ${padRight}px ${padBottom}px ${padLeft}px`,
          overflow: "hidden",
          transform: `translate3d(0, ${((1 - cardEnter) * 26 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
            0.95 +
            0.05 * cardEnter
          ).toFixed(4)})`,
          transformOrigin: "0% 50%",
        }}
      >
        <GlassSheen accent={p.accent2} width="38%" style={{ left: "5%" }} />
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 18,
            bottom: 18,
            width: 3,
            borderRadius: 999,
            background: `linear-gradient(180deg, ${p.accent2}, ${withAlpha(accent, 0.6)})`,
          }}
        />

        {/* Header */}
        {headerHeight > 0 ? (
          <div style={{ position: "relative", marginBottom: 12 }}>
            {kicker ? (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  height: 24,
                  marginBottom: 4,
                  ...overlineStyle(design, "rgba(196, 207, 244, 0.68)"),
                  fontSize: 17,
                  letterSpacing: "0.15em",
                  opacity: kickerEnter,
                }}
              >
                <span
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: 999,
                    background: accent,
                    boxShadow: `0 0 8px ${withAlpha(accent, 0.8)}`,
                  }}
                />
                {kicker}
              </div>
            ) : null}
            {titleLines.length ? (
              <MaskedLines
                t={t}
                start={cue.t0 + 0.05}
                stagger={Math.max(0.05, timing.staggerS * 0.65)}
                duration={Math.max(0.26, timing.inS)}
                ease={timing.ease}
                lines={titleLines}
                style={{
                  ...nfDisplay(design),
                  fontSize: titleSize,
                  lineHeight: 1.1,
                  color: p.ink,
                }}
              />
            ) : null}
            {title ? (
              <div
                style={{
                  marginTop: 8,
                  width: 92,
                  height: 3,
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${accent}, ${p.accent2})`,
                  transform: `scaleX(${underline.toFixed(4)})`,
                  transformOrigin: "0% 50%",
                }}
              />
            ) : null}
          </div>
        ) : null}

        {/* Rows + connector rails */}
        <div style={{ position: "relative", height: listHeight }}>
          {entries.slice(0, -1).map((item, idx) => {
            const next = entries[idx + 1];
            const railLeft = 8 + chipSize / 2 - 1;
            const fill = enterProgress(t, next.t, timing.inS, timing.ease);
            const visible = t >= Math.min(item.t, next.t) - 0.0005;
            return (
              <React.Fragment key={`rail-${item.key}`}>
                <div
                  style={{
                    position: "absolute",
                    left: railLeft,
                    top: idx * rowStep + rowH / 2,
                    height: rowStep,
                    width: 2,
                    background: "rgba(255, 255, 255, 0.1)",
                    zIndex: 1,
                    opacity: visible ? 1 : 0,
                  }}
                />
                <div
                  style={{
                    position: "absolute",
                    left: railLeft,
                    top: idx * rowStep + rowH / 2,
                    height: rowStep,
                    width: 2,
                    background: `linear-gradient(180deg, ${p.accent2}, ${accent})`,
                    transform: `scaleY(${fill.toFixed(4)})`,
                    transformOrigin: "50% 0%",
                    zIndex: 1,
                    boxShadow: `0 0 8px ${withAlpha(p.accent2, 0.6)}`,
                  }}
                />
              </React.Fragment>
            );
          })}
          {entries.map((item, idx) => {
            const isRevealed = t >= item.t - 0.0005;
            const rowEnter = enterProgress(t, item.t, timing.inS, timing.ease);
            const rowFade = enterProgress(t, item.t, Math.max(0.12, timing.fastS), timing.ease);
            const pop = springPop(t, item.t, fps, { damping: 13, stiffness: 195, mass: 0.65 });
            const isActive = idx === latestIndex;
            const rowTop = idx * rowStep;
            const emphasis = isActive || item.emphasis;
            return (
              <div
                key={item.key}
                data-motion-item={item.slot}
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  top: rowTop,
                  height: rowH,
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                  padding: "0 10px 0 8px",
                  boxSizing: "border-box",
                  borderRadius: 16,
                  background: emphasis ? withAlpha(p.accent2, 0.14) : "rgba(9, 14, 34, 0.28)",
                  border: `1px solid ${
                    emphasis ? withAlpha(p.accent2, 0.36) : "rgba(255, 255, 255, 0.06)"
                  }`,
                  opacity: isRevealed ? rowFade * exit : 0,
                  transform: `translate3d(${((1 - rowEnter) * -16).toFixed(2)}px, 0, 0)`,
                  boxShadow: emphasis ? `0 10px 26px ${withAlpha(p.accent2, 0.14)}` : undefined,
                  zIndex: 2,
                }}
              >
                {/* numbered chip */}
                <span
                  style={{
                    position: "relative",
                    zIndex: 3,
                    width: chipSize,
                    height: chipSize,
                    flex: "0 0 auto",
                    borderRadius: Math.round(chipSize * 0.32),
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: emphasis
                      ? `linear-gradient(150deg, #95A9FF 0%, ${p.accent2} 100%)`
                      : "rgba(255, 255, 255, 0.08)",
                    border: emphasis ? "none" : "1px solid rgba(255, 255, 255, 0.14)",
                    color: emphasis ? "#08102A" : "rgba(226, 233, 255, 0.72)",
                    ...nfText(design),
                    fontSize: n <= 3 ? 14 : 12.5,
                    fontVariantNumeric: "tabular-nums",
                    letterSpacing: "0.02em",
                    boxShadow: emphasis
                      ? `0 6px 16px ${withAlpha(p.accent2, 0.45)}, inset 0 1px 0 rgba(255,255,255,0.35)`
                      : undefined,
                    transform: `scale(${(isRevealed ? 0.75 + 0.25 * pop : 0.75).toFixed(4)})`,
                  }}
                >
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <span
                  style={{
                    position: "relative",
                    zIndex: 2,
                    flex: "0 1 auto",
                    minWidth: 0,
                    ...nfDisplay(design),
                    fontSize: itemFont,
                    lineHeight: 1.12,
                    letterSpacing: "-0.028em",
                    color: emphasis ? p.ink : "rgba(226, 233, 255, 0.78)",
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                  }}
                >
                  {item.label}
                </span>
                {isActive ? (
                  <span
                    style={{
                      position: "relative",
                      zIndex: 2,
                      width: 24,
                      height: 24,
                      borderRadius: 999,
                      flex: "0 0 auto",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      background: withAlpha(accent, 0.18),
                      border: `1px solid ${withAlpha(accent, 0.38)}`,
                      color: accent,
                      opacity: clamp01(rowEnter * 1.2),
                    }}
                  >
                    <MicroIcon name="check" size={12} />
                  </span>
                ) : (
                  <span style={{ width: 24, height: 24, flex: "0 0 auto" }} />
                )}
              </div>
            );
          })}
        </div>

        {/* Micro footer ticks */}
        <div
          style={{
            marginTop: 10,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: 0.6 * kickerEnter,
          }}
        >
          <span style={{ ...nfText(design), fontSize: 14, letterSpacing: "0.14em", color: "rgba(196,207,244,0.6)" }}>
            {String(Math.max(1, latestIndex + 1)).padStart(2, "0")} / {String(n).padStart(2, "0")}
          </span>
          <IndexTicks
            count={Math.max(1, n)}
            active={Math.max(0, latestIndex)}
            accent={accent}
            inactive="rgba(244,246,255,0.18)"
          />
        </div>
      </div>
    </div>
  );
};
