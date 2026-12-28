import React from "react";
import type { EditMotionCue } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import {
  cueAccent,
  cueTiming,
  displayFontCss,
  enterProgress,
  exitAlpha,
  textFontCss,
  withAlpha,
} from "./tokens";
import { clamp01, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallHookFlash } from "./nightfall/NightfallHookFlash";

/**
 * `hook_flash` — opening hook headline with kicker chip + accent bar sweep.
 * Big Anton word-by-word masked reveal; renders either in the top lane or as a
 * full-screen hero behind the opening flash/zoom.
 */
export const HookFlash: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps?: number;
}> = ({ cue, design, t, fps = 30 }) => {
  if (isNightfallDesign(design)) {
    return <NightfallHookFlash cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const rawHeadline = slotText(slots, ["headline", "title", "text", "value", "word"]);
  const headline = rawHeadline || kicker;
  const kickerText = rawHeadline ? kicker : "";
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "tagline", "caption", "detail"]);
  if (!headline) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;
  const onAccent = design.colors.on_accent;
  const anchor = String(cue.anchor || "").toLowerCase();
  const variant = String(cue.variant || "").toLowerCase();
  const fullscreen =
    anchor === "fullscreen" ||
    anchor === "center" ||
    anchor === "hero" ||
    anchor === "screen" ||
    variant === "fullscreen" ||
    variant === "hero";

  const words = headline.split(/\s+/).filter(Boolean);
  const baseStart = cue.t0 + 0.06;
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const exitShift = (1 - exit) * -26;
  const exitScale = 1 - (1 - exit) * 0.015;

  const chipEnter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const chipOpacity = chipEnter * exit;
  const chipTransform = `translate3d(0, ${((1 - chipEnter) * -22 + exitShift).toFixed(2)}px, 0) scale(${(
    0.9 +
    0.1 * chipEnter
  ).toFixed(3)})`;

  const barStart = baseStart + Math.min(words.length, 5) * timing.staggerS * 0.65;
  const barProgress = enterProgress(t, barStart, timing.slowS, timing.ease);

  const subtitleStart = baseStart + Math.min(words.length, 5) * timing.staggerS * 0.85 + 0.08;
  const subtitleProgress = enterProgress(t, subtitleStart, timing.inS, timing.ease);
  const subtitleOpacity = subtitleProgress * exit;

  const wordElements = words.map((word, idx) => {
    const start = baseStart + idx * timing.staggerS;
    const p = enterProgress(t, start, timing.inS, timing.ease);
    return (
      <span
        key={`hook-word-${idx}-${word}`}
        style={{
          display: "inline-block",
          overflow: "hidden",
          paddingBottom: "0.1em",
          marginBottom: "-0.1em",
          verticalAlign: "top",
        }}
      >
        <span
          style={{
            display: "inline-block",
            transform: `translate3d(0, ${((1 - p) * 114).toFixed(2)}%, 0) rotate(${(
              (1 - p) * 2.2
            ).toFixed(2)}deg)`,
            transformOrigin: "0% 100%",
            opacity: clamp01(p * 1.6),
            willChange: "transform",
          }}
        >
          {word}
        </span>
      </span>
    );
  });

  const headlineStyle: React.CSSProperties = {
    display: "flex",
    flexWrap: "wrap",
    justifyContent: "center",
    alignItems: "flex-end",
    columnGap: fullscreen ? "0.2em" : "0.22em",
    rowGap: fullscreen ? "0.02em" : "0.04em",
    fontFamily: displayFontCss(design),
    fontWeight: 400,
    textTransform: "uppercase",
    color: paper,
    textAlign: "center",
    letterSpacing: "0.01em",
    lineHeight: fullscreen ? 0.9 : 0.95,
    textShadow: "0 10px 34px rgba(0,0,0,0.55)",
  };

  if (fullscreen) {
    const charCount = headline.length;
    const heroSize =
      charCount <= 14
        ? design.type.hero
        : charCount <= 28
          ? design.type.display
          : Math.max(design.type.headline, Math.round(design.type.display * 0.74));
    return (
      <div
        data-motion-template="hook_flash"
        data-anchor="fullscreen"
        style={{
          position: "absolute",
          inset: 0,
          zIndex: 25,
          pointerEvents: "none",
          overflow: "hidden",
        }}
      >
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: Math.min(enterProgress(t, cue.t0, timing.fastS, timing.ease), exit) * 0.98,
            background: `radial-gradient(ellipse at 50% 34%, ${withAlpha(
              accent,
              0.2,
            )} 0%, rgba(0,0,0,0) 52%), linear-gradient(180deg, ${withAlpha(
              ink,
              0.88,
            )} 0%, ${withAlpha(ink, 0.66)} 40%, ${withAlpha(ink, 0.42)} 70%, ${withAlpha(
              ink,
              0.66,
            )} 100%)`,
          }}
        />
        <div
          style={{
            position: "absolute",
            left: design.layout.margin_x,
            right: design.layout.margin_x,
            top: "35%",
            transform: `translate3d(0, -50%, 0) translate3d(0, ${exitShift.toFixed(
              2,
            )}px, 0) scale(${exitScale.toFixed(4)})`,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            opacity: exit,
          }}
        >
          {kickerText ? (
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 12,
                padding: "10px 24px 11px",
                borderRadius: 999,
                background: accent,
                color: onAccent,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: design.type.overline,
                letterSpacing: "0.12em",
                textTransform: "uppercase",
                lineHeight: 1.05,
                boxShadow: "0 12px 30px rgba(0,0,0,0.35)",
                opacity: chipOpacity,
                transform: chipTransform,
                marginBottom: 30,
              }}
            >
              <span
                style={{
                  width: 10,
                  height: 10,
                  borderRadius: 999,
                  background: onAccent,
                  display: "inline-block",
                }}
              />
              {kickerText}
            </div>
          ) : null}
          <div style={{ ...headlineStyle, fontSize: heroSize }}>{wordElements}</div>
          <div
            style={{
              width: Math.min(280, Math.max(150, charCount * 9)),
              height: 14,
              borderRadius: 999,
              background: accent,
              marginTop: 34,
              transform: `scaleX(${barProgress.toFixed(4)})`,
              transformOrigin: "50% 50%",
              boxShadow: `0 0 0 1px ${withAlpha(ink, 0.08)}`,
            }}
          />
          {subtitle ? (
            <div
              style={{
                marginTop: 28,
                maxWidth: 860,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.label * 1.06),
                letterSpacing: "0.08em",
                textTransform: "uppercase",
                lineHeight: 1.2,
                color: paper,
                textAlign: "center",
                textShadow: "0 4px 18px rgba(0,0,0,0.5)",
                opacity: subtitleOpacity,
                transform: `translate3d(0, ${((1 - subtitleProgress) * 18).toFixed(
                  2,
                )}px, 0)`,
              }}
            >
              {subtitle}
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  // Top lane treatment: editorial lower-height lockup over a soft top scrim.
  const topPct = design.layout.top_lane_y_pct;
  const laneTop = Math.max(design.layout.safe_top, (topPct / 100) * design.layout.height);
  const laneSize = design.type.headline;
  const scrimEnter = enterProgress(t, cue.t0, timing.fastS, timing.ease);
  return (
    <div
      data-motion-template="hook_flash"
      data-anchor="top_lane"
      style={{
        position: "absolute",
        inset: 0,
        zIndex: 25,
        pointerEvents: "none",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 0,
          height: Math.min(design.layout.height * 0.52, laneTop + laneSize * 4.6),
          opacity: Math.min(scrimEnter, exit) * 0.96,
          background: `linear-gradient(180deg, ${withAlpha(
            ink,
            0.86,
          )} 0%, ${withAlpha(ink, 0.62)} 48%, rgba(0,0,0,0) 100%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          right: design.layout.margin_x,
          top: laneTop,
          transform: `translate3d(0, ${exitShift.toFixed(2)}px, 0) scale(${exitScale.toFixed(
            4,
          )})`,
          transformOrigin: "50% 0%",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          opacity: exit,
        }}
      >
        {kickerText ? (
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 10,
              padding: "9px 20px 10px",
              borderRadius: 999,
              background: accent,
              color: onAccent,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: design.type.overline,
              letterSpacing: "0.12em",
              textTransform: "uppercase",
              lineHeight: 1.05,
              boxShadow: "0 10px 26px rgba(0,0,0,0.32)",
              opacity: chipOpacity,
              transform: chipTransform,
              marginBottom: 20,
            }}
          >
            <span
              style={{
                width: 9,
                height: 9,
                borderRadius: 999,
                background: onAccent,
                display: "inline-block",
              }}
            />
            {kickerText}
          </div>
        ) : null}
        <div style={{ ...headlineStyle, fontSize: laneSize, maxWidth: "100%" }}>
          {wordElements}
        </div>
        <div
          style={{
            width: 190,
            height: 10,
            borderRadius: 999,
            background: accent,
            marginTop: 22,
            transform: `scaleX(${barProgress.toFixed(4)})`,
            transformOrigin: "50% 50%",
          }}
        />
        {subtitle ? (
          <div
            style={{
              marginTop: 18,
              maxWidth: 820,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: Math.round(design.type.label * 0.94),
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              lineHeight: 1.2,
              color: paper,
              textAlign: "center",
              textShadow: "0 4px 16px rgba(0,0,0,0.48)",
              opacity: subtitleOpacity,
              transform: `translate3d(0, ${((1 - subtitleProgress) * 16).toFixed(2)}px, 0)`,
            }}
          >
            {subtitle}
          </div>
        ) : null}
      </div>
    </div>
  );
};
