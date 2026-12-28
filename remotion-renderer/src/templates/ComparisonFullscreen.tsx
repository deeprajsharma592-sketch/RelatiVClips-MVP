import React from "react";
import { AbsoluteFill } from "remotion";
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
  revealTimeFor,
  slotText,
} from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallComparison } from "./nightfall/NightfallComparison";

function fallbackItemLabel(cue: EditMotionCue, slotNames: readonly string[]): string {
  const items = Array.isArray(cue.items) ? cue.items : [];
  for (const name of slotNames) {
    const match = items.find(
      (item) => item && typeof item.slot === "string" && item.slot.toLowerCase() === name.toLowerCase(),
    );
    if (match && typeof match.label === "string" && match.label.trim()) return match.label.trim();
  }
  return "";
}

/**
 * `comparison_fullscreen` — edge-to-edge takeover: blurred/dimmed footage,
 * big Anton title, two opposing large cards sliding in from left/right at
 * their reveal times, an animated accent divider/arrow and an accent right side.
 */
export const ComparisonFullscreen: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallComparison cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const title = slotText(slots, ["title", "headline", "heading", "question"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const leftLabel = slotText(slots, ["left_label", "left_kicker", "left_overline", "before_label"]);
  const rightLabel = slotText(slots, ["right_label", "right_kicker", "right_overline", "after_label"]);
  const leftValue =
    slotText(slots, ["left_value", "left", "before", "left_text"]) ||
    fallbackItemLabel(cue, ["left", "left_value"]);
  const rightValue =
    slotText(slots, ["right_value", "right", "after", "right_text"]) ||
    fallbackItemLabel(cue, ["right", "right_value"]);
  if (!title && !leftValue && !rightValue && !leftLabel && !rightLabel) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.paper;
  const surface = design.colors.surface;
  const onAccent = design.colors.on_accent;

  const hasLeft = Boolean(leftValue || leftLabel);
  const hasRight = Boolean(rightValue || rightLabel);
  const leftT = Math.max(
    cue.t0,
    revealTimeFor(cue, ["left_value", "left_label", "left", "left_card"], cue.t0 + 0.08),
  );
  const rightT = Math.max(
    cue.t0,
    revealTimeFor(
      cue,
      ["right_value", "right_label", "right", "right_card"],
      cue.t0 + Math.max(0.3, timing.staggerS * 2.5),
    ),
  );

  const sceneEnter = enterProgress(t, cue.t0, timing.fastS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const sceneAlpha = Math.min(sceneEnter, exit);
  if (sceneAlpha <= 0.0005) return null;

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const titleTop = Math.round(H * 0.115);
  const cardsTop = Math.round(H * 0.3);
  const cardsHeight = Math.round(H * 0.355);
  const cardGap = 28;
  const rowWidth = W - marginX * 2;
  const bothCards = hasLeft && hasRight;
  const cardWidth = bothCards ? (rowWidth - cardGap) / 2 : rowWidth;
  const cardInnerWidth = cardWidth - (bothCards ? 32 + 60 : 48 * 2);

  const titleWords = title ? title.split(/\s+/).filter(Boolean) : [];
  const titleStart = cue.t0 + 0.05;
  const titleFontPx = fitDisplayFontSize(
    title,
    rowWidth,
    Math.round(design.type.headline * 1.12),
    54,
  );
  const kickerEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const titleBar = enterProgress(t, cue.t0 + 0.14, timing.slowS, timing.ease);

  const leftP = enterProgress(t, leftT, timing.inS, timing.ease);
  const leftFade = enterProgress(t, leftT, Math.max(0.1, timing.fastS * 0.75), timing.ease);
  const rightP = enterProgress(t, rightT, timing.inS, timing.ease);
  const rightFade = enterProgress(t, rightT, Math.max(0.1, timing.fastS * 0.75), timing.ease);
  const rightSpring = springPop(t, rightT, fps, { damping: 12, stiffness: 160, mass: 0.75 });
  const rightFocus = hasRight ? enterProgress(t, rightT, timing.inS, timing.ease) : 0;

  const leftAccent = !hasRight;
  const arrowT = hasRight ? rightT : leftT;
  const arrowEnter = enterProgress(t, arrowT, 0.14, timing.ease);
  const arrowSpring = springPop(t, arrowT, fps, { damping: 12, stiffness: 170, mass: 0.7 });
  const arrowRotate = (1 - enterProgress(t, arrowT, timing.inS, timing.ease)) * -26;
  const dividerProgress = enterProgress(t, cue.t0 + 0.16, timing.slowS, timing.ease);

  const cardBase: React.CSSProperties = {
    position: "relative",
    flex: bothCards ? "1 1 0" : "1 1 100%",
    minWidth: 0,
    height: "100%",
    boxSizing: "border-box",
    borderRadius: 30,
    display: "flex",
    flexDirection: "column",
    overflow: "hidden",
  };

  const renderCard = (
    side: "left" | "right",
    label: string,
    value: string,
    revealT: number,
    progress: number,
    fade: number,
    extraTransform: string,
    cardStyle: React.CSSProperties,
  ) => {
    if (!label && !value) return null;
    const valueFontPx = fitDisplayFontSize(value || label, cardInnerWidth, 106, 46);
    const isRevealed = t >= revealT - 0.001;
    const padLeft = bothCards ? (side === "left" ? 32 : 60) : 48;
    const padRight = bothCards ? (side === "left" ? 60 : 32) : 48;
    return (
      <div
        key={`compare-card-${side}`}
        data-compare-side={side}
        data-reveal-slot={`${side}_value`}
        style={{
          ...cardBase,
          padding: `40px ${padRight}px 42px ${padLeft}px`,
          ...cardStyle,
          opacity: isRevealed ? fade : 0,
          transform: extraTransform,
          transformOrigin: "50% 50%",
          willChange: "transform",
        }}
      >
        {label ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 12,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: Math.max(22, design.type.overline),
              letterSpacing: "0.14em",
              textTransform: "uppercase",
              lineHeight: 1.1,
              color: cardStyle.color,
              opacity: 0.68,
              marginBottom: 20,
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: 34,
                height: 6,
                borderRadius: 999,
                background: cardStyle.color,
                opacity: 0.55,
              }}
            />
            {label}
          </div>
        ) : null}
        <div
          style={{
            flex: 1,
            display: "flex",
            alignItems: "center",
            fontFamily: displayFontCss(design),
            fontWeight: 400,
            fontSize: valueFontPx,
            lineHeight: 0.94,
            letterSpacing: "0.01em",
            textTransform: "uppercase",
            color: cardStyle.color,
            opacity: clamp01(progress * 1.15),
            overflowWrap: "break-word",
            wordBreak: "normal",
          }}
        >
          {value || label}
        </div>
      </div>
    );
  };

  return (
    <AbsoluteFill
      data-motion-template="comparison_fullscreen"
      style={{
        zIndex: 25,
        pointerEvents: "none",
        overflow: "hidden",
        opacity: sceneAlpha,
      }}
    >
      {/* Edge-to-edge dark translucent takeover with subtle footage blur */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse at 50% 8%, ${withAlpha(
            accent,
            0.16,
          )} 0%, rgba(0,0,0,0) 48%), linear-gradient(180deg, ${withAlpha(
            ink,
            0.93,
          )} 0%, ${withAlpha(ink, 0.87)} 52%, ${withAlpha(ink, 0.94)} 100%)`,
          backdropFilter: "blur(9px)",
          WebkitBackdropFilter: "blur(9px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(0, ${((1 - exit) * -18).toFixed(2)}px, 0) scale(${(
            1 -
            (1 - exit) * 0.015
          ).toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: titleTop,
            width: 112,
            height: 12,
            borderRadius: 999,
            background: accent,
            transform: `scaleX(${titleBar.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />
        {kicker ? (
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: titleTop + 30,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: design.type.overline,
              letterSpacing: "0.16em",
              textTransform: "uppercase",
              lineHeight: 1.1,
              color: accent,
              opacity: kickerEnter,
              transform: `translate3d(0, ${((1 - kickerEnter) * 12).toFixed(2)}px, 0)`,
            }}
          >
            {kicker}
          </div>
        ) : null}
        {title ? (
          <div
            style={{
              position: "absolute",
              left: marginX,
              right: marginX,
              top: titleTop + (kicker ? 74 : 34),
              display: "flex",
              flexWrap: "wrap",
              alignItems: "flex-end",
              columnGap: "0.2em",
              rowGap: "0.02em",
              fontFamily: displayFontCss(design),
              fontWeight: 400,
              fontSize: titleFontPx,
              lineHeight: 0.94,
              letterSpacing: "0.01em",
              textTransform: "uppercase",
              color: surface,
              textShadow: "0 10px 34px rgba(0,0,0,0.45)",
            }}
          >
            {titleWords.map((word, idx) => {
              const p = enterProgress(
                t,
                titleStart + idx * Math.max(0.05, timing.staggerS * 0.7),
                timing.inS,
                timing.ease,
              );
              return (
                <span
                  key={`compare-title-${idx}-${word}`}
                  style={{
                    display: "inline-block",
                    overflow: "hidden",
                    paddingBottom: "0.09em",
                    marginBottom: "-0.09em",
                    verticalAlign: "top",
                  }}
                >
                  <span
                    style={{
                      display: "inline-block",
                      transform: `translate3d(0, ${((1 - p) * 114).toFixed(2)}%, 0)`,
                      opacity: clamp01(p * 1.6),
                    }}
                  >
                    {word}
                  </span>
                </span>
              );
            })}
          </div>
        ) : null}

        {/* Opposing cards */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: cardsTop,
            width: rowWidth,
            height: cardsHeight,
            display: "flex",
            gap: cardGap,
            alignItems: "stretch",
            zIndex: 2,
          }}
        >
          {renderCard(
            "left",
            leftLabel,
            leftValue,
            leftT,
            leftP,
            leftFade,
            `translate3d(${((1 - leftP) * -(cardWidth + 180)).toFixed(2)}px, 0, 0) rotate(${(
              (1 - leftP) * -2.2
            ).toFixed(2)}deg) scale(${(
              (0.94 + 0.06 * leftP) *
              (1 - 0.035 * rightFocus)
            ).toFixed(4)})`,
            leftAccent
              ? {
                  background: accent,
                  color: onAccent,
                  boxShadow: `0 36px 90px rgba(0,0,0,0.55), 0 0 0 5px ${withAlpha(
                    accent,
                    0.24,
                  )}`,
                }
              : {
                  background: surface,
                  color: ink,
                  border: `1.5px solid ${withAlpha(ink, 0.1)}`,
                  boxShadow: "0 30px 70px rgba(0,0,0,0.45)",
                },
          )}
          {renderCard(
            "right",
            rightLabel,
            rightValue,
            rightT,
            rightP,
            rightFade,
            `translate3d(${((1 - rightP) * (cardWidth + 180)).toFixed(2)}px, 0, 0) rotate(${(
              (1 - rightP) * 2.2
            ).toFixed(2)}deg) scale(${(
              0.9 +
              0.1 * Math.min(1.08, rightSpring) +
              0.02 * rightFocus
            ).toFixed(4)})`,
            {
              background: accent,
              color: onAccent,
              border: `2px solid ${withAlpha("#FFFFFF", 0.18)}`,
              boxShadow: `0 38px 92px rgba(0,0,0,0.58), 0 0 0 6px ${withAlpha(
                accent,
                0.22,
              )}`,
            },
          )}
        </div>

        {/* Animated divider + arrow sitting between the opposing cards */}
        <div
          style={{
            position: "absolute",
            left: W / 2 - 2,
            top: cardsTop + cardsHeight * 0.12,
            width: 4,
            height: cardsHeight * 0.76,
            borderRadius: 999,
            background: withAlpha(accent, 0.85),
            zIndex: 1,
            transform: `scaleY(${dividerProgress.toFixed(4)})`,
            transformOrigin: "50% 50%",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: W / 2,
            top: cardsTop + cardsHeight / 2,
            width: 104,
            height: 104,
            borderRadius: 999,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: ink,
            border: `3px solid ${accent}`,
            boxShadow: "0 18px 40px rgba(0,0,0,0.5)",
            zIndex: 4,
            opacity: arrowEnter,
            transform: `translate3d(-50%, -50%, 0) scale(${Math.max(
              0,
              0.2 + 0.8 * arrowSpring,
            ).toFixed(4)}) rotate(${arrowRotate.toFixed(2)}deg)`,
          }}
        >
          <svg width="54" height="54" viewBox="0 0 58 58" aria-hidden>
            <path
              d="M9 29 H47 M47 29 L31 13 M47 29 L31 45"
              fill="none"
              stroke={accent}
              strokeWidth="6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>
      </div>
    </AbsoluteFill>
  );
};
