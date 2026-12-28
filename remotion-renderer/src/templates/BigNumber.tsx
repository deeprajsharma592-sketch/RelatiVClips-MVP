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
import { clamp, fitDisplayFontSize, parseNumericValue, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallBigNumber } from "./nightfall/NightfallBigNumber";

/**
 * `big_number` — kinetic stat card. Huge Anton numeral/value with deterministic
 * count-up (exact unit suffix preserved), grounded Inter label and an accent
 * underline sweep. Fits an editorial paper card on the stage.
 */
export const BigNumber: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallBigNumber cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const valueRaw = slotText(slots, ["value", "number", "stat", "metric", "figure"]);
  const unit = slotText(slots, ["unit", "suffix"]);
  const label = slotText(slots, ["label", "caption", "description", "detail", "subtitle"]);
  const overline = slotText(slots, ["kicker", "overline", "eyebrow", "title", "heading"]);
  if (!valueRaw) return null;

  let valueText = valueRaw;
  if (
    unit &&
    !valueRaw.toLowerCase().includes(unit.toLowerCase()) &&
    !/[%.,]$/.test(valueRaw)
  ) {
    valueText = `${valueRaw}${/^[%.,]/.test(unit) ? "" : " "}${unit}`;
  }

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;
  const muted = design.colors.muted;

  const parsed = parseNumericValue(valueText);
  const countStart = cue.t0 + 0.08;
  const countProgress = enterProgress(t, countStart, timing.settleS, timing.ease);
  const valueTextShown = parsed.formatAt(countProgress);

  const valueEnter = enterProgress(t, cue.t0 + 0.03, timing.fastS, timing.ease);
  const popSpring = springPop(t, cue.t0 + 0.04, fps, { damping: 13, stiffness: 170, mass: 0.7 });
  const valueScale = parsed.numeric ? 0.94 + 0.06 * popSpring : 0.82 + 0.18 * popSpring;

  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const cardEnter = enterProgress(t, cue.t0, timing.inS, timing.ease);

  const overlineEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const underlineStart = cue.t0 + 0.18;
  const underlineProgress = enterProgress(t, underlineStart, timing.slowS, timing.ease);
  const labelStart = cue.t0 + 0.2;
  const labelEnter = enterProgress(t, labelStart, timing.inS, timing.ease);
  const stripeProgress = enterProgress(t, cue.t0 + 0.04, timing.slowS, timing.ease);

  const anchor = String(cue.anchor || "").toLowerCase();
  const anchorPct =
    anchor === "top" || anchor === "top_lane"
      ? 26
      : anchor === "bottom"
        ? 50
        : 40;
  const cardWidth = design.layout.width - design.layout.margin_x * 2;
  const innerWidth = cardWidth - 52 * 2 - 30;
  const valueFontPx = fitDisplayFontSize(valueText, innerWidth, design.type.hero, 96);

  const cardTransform = `translate3d(0, ${((1 - cardEnter) * 44 + (1 - exit) * -20).toFixed(
    2,
  )}px, 0) scale(${(0.92 + 0.08 * cardEnter - (1 - exit) * 0.015).toFixed(4)})`;

  return (
    <div
      data-motion-template="big_number"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        right: design.layout.margin_x,
        top: `${anchorPct}%`,
        transform: "translate3d(0, -50%, 0)",
        zIndex: 25,
        pointerEvents: "none",
        opacity: Math.min(cardEnter, exit),
      }}
    >
      <div
        style={{
          position: "relative",
          boxSizing: "border-box",
          width: "100%",
          padding: "46px 52px 50px 62px",
          borderRadius: 34,
          background: paper,
          color: ink,
          border: `1.5px solid ${withAlpha(ink, 0.09)}`,
          boxShadow: "0 34px 84px rgba(0,0,0,0.46), 0 0 0 1px rgba(255,255,255,0.06)",
          overflow: "hidden",
          transform: cardTransform,
          transformOrigin: "50% 50%",
        }}
      >
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            bottom: 0,
            width: 16,
            background: accent,
            transform: `scaleY(${stripeProgress.toFixed(4)})`,
            transformOrigin: "50% 0%",
          }}
        />
        {overline ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: design.type.overline,
              letterSpacing: "0.14em",
              textTransform: "uppercase",
              lineHeight: 1.1,
              color: muted,
              opacity: overlineEnter * exit,
              transform: `translate3d(0, ${((1 - overlineEnter) * 14).toFixed(2)}px, 0)`,
              marginBottom: 14,
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: 12,
                height: 12,
                borderRadius: 4,
                background: accent,
              }}
            />
            {overline}
          </div>
        ) : null}
        <div
          style={{
            fontFamily: displayFontCss(design),
            fontWeight: 400,
            fontSize: valueFontPx,
            lineHeight: 0.94,
            letterSpacing: "0.005em",
            whiteSpace: "nowrap",
            color: ink,
            opacity: valueEnter * exit,
            transform: `scale(${clamp(valueScale, 0.7, 1.12).toFixed(4)})`,
            transformOrigin: "0% 62%",
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {valueTextShown}
        </div>
        <div
          style={{
            height: 14,
            width: "100%",
            marginTop: 20,
            borderRadius: 999,
            background: accent,
            transform: `scaleX(${underlineProgress.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />
        {label ? (
          <div
            style={{
              marginTop: 22,
              maxWidth: "100%",
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: Math.max(design.type.label, Math.round(design.type.body * 0.7)),
              lineHeight: 1.16,
              letterSpacing: "-0.01em",
              color: ink,
              opacity: labelEnter * exit * 0.86,
              transform: `translate3d(0, ${((1 - labelEnter) * 18).toFixed(2)}px, 0)`,
            }}
          >
            {label}
          </div>
        ) : null}
      </div>
    </div>
  );
};
