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
import {
  clamp01,
  fitDisplayFontSize,
  itemEntries,
  slotText,
  splitLines,
} from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallListReveal } from "./nightfall/NightfallListReveal";

/**
 * `list_reveal` — numbered paper card or full-width band with a connector
 * rail. The card opens downward with a clip-path reveal as each row appears
 * at its individual t value; earlier rows stay visible and the current or
 * emphasised row carries the accent highlight.
 */
export const ListReveal: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallListReveal cue={cue} design={design} t={t} fps={fps} />;
  }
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
  const ink = design.colors.ink;
  const paper = design.colors.paper;
  const muted = design.colors.muted;
  const onAccent = design.colors.on_accent;

  const cardEnter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const cardAlpha = Math.min(cardEnter, exit);
  if (cardAlpha <= 0.0005) return null;
  const cardY = (1 - cardEnter) * 42 + (1 - exit) * -18;
  const cardScale = 0.94 + 0.06 * cardEnter;

  const n = entries.length;
  const rowH = n <= 3 ? 124 : n === 4 ? 110 : 96;
  const rowGap = n <= 3 ? 18 : 14;
  const rowStep = rowH + rowGap;
  const badgeSize = n <= 3 ? 58 : 52;
  const rowPadX = 18;
  const railX = rowPadX + badgeSize / 2 - 2;
  const labelSize =
    n <= 3
      ? Math.min(48, design.type.body)
      : n === 4
        ? Math.min(43, Math.round(design.type.body * 0.84))
        : Math.min(38, Math.round(design.type.body * 0.74));

  const anchor = String(cue.anchor || "").toLowerCase();
  const layoutSlot = slotText(slots, ["layout", "style", "surface", "treatment"]).toLowerCase();
  const fullWidth = /full|band|bleed/.test(anchor) || /band|full/.test(layoutSlot);
  const anchorPct = anchor === "top" || anchor === "top_lane" ? 23 : anchor === "bottom" ? 33 : 29;
  const sideMargin = design.layout.margin_x;
  const containerLeft = fullWidth ? 0 : sideMargin;
  const containerRight = fullWidth ? 0 : sideMargin;
  const cardPadX = fullWidth ? sideMargin : 42;
  const cardWidth = design.layout.width - containerLeft - containerRight;
  const titleInnerWidth = cardWidth - cardPadX * 2;
  const titleFontPx = fitDisplayFontSize(title, titleInnerWidth, design.type.title, 42);
  const titleLineH = Math.round(titleFontPx * 1.0);
  const titleLines = title
    ? splitLines(title, Math.max(8, Math.floor(titleInnerWidth / (titleFontPx * 0.5))))
    : [];
  const titleHeight = titleLines.length * titleLineH;
  const kickerLineH = Math.round(design.type.overline * 1.1);
  const kickerTotal = kicker ? kickerLineH + 12 : 0;
  const underlineBlock = title ? 16 + 9 + (entries.length ? 22 : 0) : 0;
  const headerHeight = kickerTotal + titleHeight + underlineBlock;
  const fullListHeight = n > 0 ? n * rowH + (n - 1) * rowGap : 0;
  const cardPadTop = 46;
  const cardPadBottom = 42;
  const cardHeight = cardPadTop + headerHeight + fullListHeight + cardPadBottom;

  const titleBaseStart = cue.t0 + 0.04;
  const wordStagger = Math.max(0.045, timing.staggerS * 0.6);
  let wordIndex = -1;
  const titleBaseIndex: number[] = titleLines.map((line) => {
    const count = line.split(/\s+/).filter(Boolean).length;
    const startIdx = wordIndex + 1;
    wordIndex += count;
    return startIdx;
  });
  const underlineProgress = enterProgress(t, cue.t0 + 0.12, timing.slowS, timing.ease);
  const tabProgress = enterProgress(t, cue.t0 + 0.05, timing.slowS, timing.ease);
  const overlineEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);

  const grow = entries.map((item) => enterProgress(t, item.t, timing.inS, timing.ease));
  let visibleListBottom = 0;
  for (let i = 0; i < n; i += 1) {
    if (grow[i] > 0.0005) {
      visibleListBottom = Math.max(visibleListBottom, i * rowStep + rowH * grow[i]);
    }
  }
  const hiddenBottom = Math.max(0, fullListHeight - visibleListBottom);
  const clipRadius = fullWidth ? 0 : 30;
  const latestIndex = entries.reduce((acc, item, idx) => (t >= item.t - 0.0005 ? idx : acc), -1);

  return (
    <div
      data-motion-template="list_reveal"
      style={{
        position: "absolute",
        left: containerLeft,
        right: containerRight,
        top: `${anchorPct}%`,
        zIndex: 25,
        pointerEvents: "none",
        opacity: cardAlpha,
      }}
    >
      <div
        style={{
          transform: `translate3d(0, ${cardY.toFixed(2)}px, 0) scale(${cardScale.toFixed(4)})`,
          transformOrigin: "50% 50%",
          filter: fullWidth
            ? "drop-shadow(0 24px 34px rgba(0,0,0,0.4))"
            : "drop-shadow(0 28px 38px rgba(0,0,0,0.44))",
        }}
      >
        <div
          data-list-clip
          style={{
            position: "relative",
            boxSizing: "border-box",
            width: "100%",
            height: cardHeight,
            padding: `${cardPadTop}px ${cardPadX}px ${cardPadBottom}px`,
            borderRadius: clipRadius,
            background: paper,
            color: ink,
            border: fullWidth ? "none" : `1.5px solid ${withAlpha(ink, 0.1)}`,
            overflow: "hidden",
            clipPath: `inset(0px 0px ${hiddenBottom.toFixed(2)}px 0px round ${clipRadius}px)`,
          }}
        >
          <div
            style={{
              position: "absolute",
              top: 0,
              left: cardPadX,
              width: 96,
              height: 10,
              borderRadius: "0 0 8px 8px",
              background: accent,
              transform: `scaleX(${tabProgress.toFixed(4)})`,
              transformOrigin: "0% 50%",
            }}
          />
          <div style={{ position: "relative", height: headerHeight }}>
            {kicker ? (
              <div
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  right: 0,
                  height: kickerLineH,
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  fontFamily: textFontCss(design),
                  fontWeight: 800,
                  fontSize: design.type.overline,
                  letterSpacing: "0.14em",
                  textTransform: "uppercase",
                  lineHeight: `${kickerLineH}px`,
                  color: muted,
                  opacity: overlineEnter * 0.95,
                  transform: `translate3d(0, ${((1 - overlineEnter) * 12).toFixed(2)}px, 0)`,
                }}
              >
                <span
                  style={{
                    display: "inline-block",
                    width: 11,
                    height: 11,
                    borderRadius: 4,
                    background: accent,
                  }}
                />
                {kicker}
              </div>
            ) : null}
            {titleLines.length ? (
              <div
                style={{
                  position: "absolute",
                  top: kickerTotal,
                  left: 0,
                  right: 0,
                  height: titleHeight,
                  color: ink,
                }}
              >
                {titleLines.map((line, lineIdx) => {
                  const lineWords = line.split(/\s+/).filter(Boolean);
                  const baseIndex = titleBaseIndex[lineIdx];
                  return (
                    <div
                      key={`list-line-${lineIdx}`}
                      style={{
                        display: "flex",
                        alignItems: "flex-end",
                        columnGap: "0.2em",
                        height: titleLineH,
                        whiteSpace: "nowrap",
                        fontFamily: displayFontCss(design),
                        fontWeight: 400,
                        fontSize: titleFontPx,
                        lineHeight: 0.98,
                        letterSpacing: "0.01em",
                        textTransform: "uppercase",
                      }}
                    >
                      {lineWords.map((word, wIdx) => {
                        const p = enterProgress(
                          t,
                          titleBaseStart + (baseIndex + wIdx) * wordStagger,
                          timing.inS,
                          timing.ease,
                        );
                        return (
                          <span
                            key={`list-title-${lineIdx}-${wIdx}-${word}`}
                            style={{
                              display: "inline-flex",
                              overflow: "hidden",
                              height: titleLineH,
                              alignItems: "flex-start",
                            }}
                          >
                            <span
                              style={{
                                display: "inline-block",
                                lineHeight: `${titleLineH}px`,
                                transform: `translate3d(0, ${((1 - p) * 112).toFixed(2)}%, 0)`,
                                opacity: clamp01(p * 1.6),
                              }}
                            >
                              {word}
                            </span>
                          </span>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            ) : null}
            {title ? (
              <div
                style={{
                  position: "absolute",
                  top: kickerTotal + titleHeight + 16,
                  left: 0,
                  width: 104,
                  height: 9,
                  borderRadius: 999,
                  background: accent,
                  transform: `scaleX(${underlineProgress.toFixed(4)})`,
                  transformOrigin: "0% 50%",
                }}
              />
            ) : null}
          </div>

          {entries.length ? (
            <div style={{ position: "relative", height: fullListHeight }}>
              {entries.map((item, idx) => {
                const growP = grow[idx];
                const rowAlpha = enterProgress(
                  t,
                  item.t,
                  Math.max(0.12, timing.fastS * 0.9),
                  timing.ease,
                );
                const badgePop = springPop(t, item.t, fps, {
                  damping: 13,
                  stiffness: 195,
                  mass: 0.65,
                });
                const isLatest = idx === latestIndex;
                const nextT = entries[idx + 1]?.t;
                let activeP = 0;
                if (isLatest) {
                  activeP = enterProgress(t, item.t, 0.14, timing.ease);
                } else if (nextT !== undefined && t >= nextT) {
                  activeP = 1 - enterProgress(t, nextT, 0.2, timing.ease);
                }
                const emphasisBase = item.emphasis
                  ? 0.62 * enterProgress(t, item.t, 0.18, timing.ease)
                  : 0;
                const activeContribution = activeP * (item.emphasis ? 0.38 : 1);
                const highlight = clamp01(emphasisBase + activeContribution);
                const badgeAccent = isLatest || item.emphasis;
                const nextItem = entries[idx + 1];
                const segmentP = nextItem
                  ? enterProgress(t, nextItem.t, timing.inS, timing.ease)
                  : 0;
                const rowVisible = t >= item.t - 0.0005;
                return (
                  <div
                    key={item.key}
                    data-motion-item={item.slot}
                    style={{
                      position: "absolute",
                      left: 0,
                      right: 0,
                      top: idx * rowStep,
                      height: rowH,
                      display: "flex",
                      alignItems: "center",
                      gap: 22,
                      paddingLeft: rowPadX,
                      paddingRight: rowPadX,
                      boxSizing: "border-box",
                      opacity: rowVisible ? rowAlpha * exit : 0,
                      transform: `translate3d(${((1 - growP) * -44).toFixed(2)}px, 0, 0)`,
                    }}
                  >
                    <div
                      style={{
                        position: "absolute",
                        inset: 0,
                        borderRadius: 20,
                        background: accent,
                        opacity: highlight * 0.24,
                      }}
                    />
                    {nextItem ? (
                      <>
                        <div
                          style={{
                            position: "absolute",
                            left: railX,
                            top: rowH / 2,
                            height: rowStep,
                            width: 4,
                            borderRadius: 999,
                            background: withAlpha(ink, 0.13),
                            zIndex: 1,
                          }}
                        />
                        <div
                          style={{
                            position: "absolute",
                            left: railX,
                            top: rowH / 2,
                            height: rowStep,
                            width: 4,
                            borderRadius: 999,
                            background: accent,
                            zIndex: 1,
                            transform: `scaleY(${segmentP.toFixed(4)})`,
                            transformOrigin: "50% 0%",
                          }}
                        />
                      </>
                    ) : null}
                    <div
                      style={{
                        position: "relative",
                        zIndex: 2,
                        width: badgeSize,
                        height: badgeSize,
                        flex: "0 0 auto",
                        borderRadius: 999,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        background: badgeAccent ? accent : ink,
                        color: badgeAccent ? onAccent : paper,
                        fontFamily: textFontCss(design),
                        fontWeight: 800,
                        fontSize: n <= 3 ? 26 : 22,
                        fontVariantNumeric: "tabular-nums",
                        transform: `scale(${((0.7 + 0.3 * badgePop) * (1 + 0.06 * activeP)).toFixed(4)})`,
                        boxShadow: badgeAccent
                          ? `0 8px 22px ${withAlpha(accent, 0.34)}`
                          : "0 4px 12px rgba(0,0,0,0.16)",
                      }}
                    >
                      {String(idx + 1).padStart(2, "0")}
                    </div>
                    <div
                      style={{
                        position: "relative",
                        zIndex: 2,
                        minWidth: 0,
                        flex: 1,
                        fontFamily: textFontCss(design),
                        fontWeight: 800,
                        fontSize: labelSize,
                        lineHeight: 1.12,
                        letterSpacing: "-0.015em",
                        color: ink,
                      }}
                    >
                      {item.label}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
