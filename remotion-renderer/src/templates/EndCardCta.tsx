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
import { clamp01, fitDisplayFontSize, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallEndCard } from "./nightfall/NightfallEndCard";

/**
 * `end_card_cta` — clean full-frame end lockup: kicker, Anton title with
 * masked word reveal, subtitle, accent CTA pill and optional handle/url.
 */
export const EndCardCta: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallEndCard cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const title = slotText(slots, ["title", "headline", "heading", "text", "value"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "description", "tagline"]);
  const cta = slotText(slots, ["cta", "cta_text", "cta_label", "button", "action", "link"]);
  const ctaSub = slotText(slots, ["cta_sub", "url", "handle", "site", "website", "footer"]);
  if (!title && !subtitle && !cta && !kicker) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const toneSource = [
    slotText(slots, ["surface", "tone", "theme"]),
    String(cue.variant || ""),
  ]
    .join(" ")
    .toLowerCase();
  const darkMode = /dark|\bink\b/.test(toneSource) && !/paper|light/.test(toneSource);
  const bg = darkMode ? design.colors.ink : design.colors.paper;
  const fg = darkMode ? design.colors.surface : design.colors.ink;
  const onAccent = design.colors.on_accent;

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.14, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const sceneAlpha = Math.min(sceneEnter, exit);
  if (sceneAlpha <= 0.0005) return null;

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;

  const words = title.split(/\s+/).filter(Boolean);
  const titleStart = cue.t0 + 0.08;
  const wordStagger = Math.max(0.05, timing.staggerS * 0.75);
  const titleFontPx = fitDisplayFontSize(
    title,
    innerWidth,
    title.length <= 12 ? design.type.hero : design.type.display,
    56,
  );
  const wordsEnd = titleStart + Math.max(0, words.length - 1) * wordStagger + timing.inS;
  const underlineEnter = enterProgress(t, wordsEnd - timing.inS * 0.35, timing.slowS, timing.ease);
  const subtitleEnter = enterProgress(t, wordsEnd - timing.inS * 0.15, timing.inS, timing.ease);
  const ctaStart = wordsEnd + 0.06;
  const ctaEnter = enterProgress(t, ctaStart, 0.14, timing.ease);
  const ctaSpring = springPop(t, ctaStart, fps, { damping: 11, stiffness: 165, mass: 0.7 });
  const ctaSubEnter = enterProgress(t, ctaStart + 0.12, timing.inS, timing.ease);
  const kickerEnter = enterProgress(t, cue.t0 + 0.03, timing.fastS, timing.ease);
  const barEnter = enterProgress(t, cue.t0 + 0.04, timing.slowS, timing.ease);
  const shapeEnter = enterProgress(t, cue.t0 + 0.02, timing.slowS, timing.ease);

  return (
    <AbsoluteFill
      data-motion-template="end_card_cta"
      style={{
        zIndex: 25,
        pointerEvents: "none",
        overflow: "hidden",
        opacity: sceneAlpha,
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: darkMode
            ? `radial-gradient(ellipse at 50% 30%, ${withAlpha(accent, 0.16)} 0%, rgba(0,0,0,0) 55%), ${bg}`
            : `radial-gradient(ellipse at 50% 28%, rgba(255,255,255,0.75) 0%, rgba(247,243,234,0) 56%), ${bg}`,
          transform: `translate3d(0, ${((1 - exit) * -16).toFixed(2)}px, 0) scale(${(
            1 -
            (1 - exit) * 0.02
          ).toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {/* Accent geometry */}
        <div
          style={{
            position: "absolute",
            right: -190,
            bottom: -170,
            width: 540,
            height: 540,
            borderRadius: 999,
            background: accent,
            opacity: darkMode ? 0.16 : 0.24,
            transform: `scale(${(0.84 + 0.16 * shapeEnter).toFixed(4)})`,
            transformOrigin: "50% 50%",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: design.layout.safe_top + 40,
            width: 112,
            height: 12,
            borderRadius: 999,
            background: accent,
            transform: `scaleX(${barEnter.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: design.layout.safe_top + 108,
            height: 2,
            background: withAlpha(fg, 0.12),
            transform: `scaleX(${barEnter.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />

        <div
          style={{
            position: "absolute",
            inset: 0,
            paddingLeft: marginX,
            paddingRight: marginX,
            paddingBottom: 180,
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            textAlign: "center",
            transform: `translate3d(0, ${((1 - exit) * -18).toFixed(2)}px, 0)`,
          }}
        >
          {kicker ? (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 12,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: design.type.overline,
                letterSpacing: "0.16em",
                textTransform: "uppercase",
                lineHeight: 1.1,
                color: fg,
                opacity: kickerEnter * 0.66,
                transform: `translate3d(0, ${((1 - kickerEnter) * 14).toFixed(2)}px, 0)`,
                marginBottom: 26,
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
              {kicker}
            </div>
          ) : null}

          {title ? (
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "center",
                alignItems: "flex-end",
                columnGap: "0.2em",
                rowGap: "0.02em",
                maxWidth: innerWidth,
                fontFamily: displayFontCss(design),
                fontWeight: 400,
                fontSize: titleFontPx,
                lineHeight: 0.92,
                letterSpacing: "0.01em",
                textTransform: "uppercase",
                color: fg,
              }}
            >
              {words.map((word, idx) => {
                const p = enterProgress(
                  t,
                  titleStart + idx * wordStagger,
                  timing.inS,
                  timing.ease,
                );
                return (
                  <span
                    key={`end-word-${idx}-${word}`}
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

          {title ? (
            <div
              style={{
                width: 144,
                height: 12,
                borderRadius: 999,
                background: accent,
                marginTop: 28,
                transform: `scaleX(${underlineEnter.toFixed(4)})`,
                transformOrigin: "50% 50%",
              }}
            />
          ) : null}

          {subtitle ? (
            <div
              style={{
                marginTop: 26,
                maxWidth: innerWidth * 0.88,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.body * 0.74),
                lineHeight: 1.2,
                letterSpacing: "-0.01em",
                color: fg,
                opacity: subtitleEnter * 0.8,
                transform: `translate3d(0, ${((1 - subtitleEnter) * 18).toFixed(2)}px, 0)`,
              }}
            >
              {subtitle}
            </div>
          ) : null}

          {cta ? (
            <div
              style={{
                marginTop: 44,
                display: "inline-flex",
                alignItems: "center",
                gap: 16,
                padding: "22px 46px 23px",
                borderRadius: 999,
                background: accent,
                color: onAccent,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.body * 0.78),
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                lineHeight: 1.05,
                boxShadow: `0 24px 54px ${withAlpha("#000000", 0.32)}`,
                opacity: ctaEnter,
                transform: `scale(${Math.max(0.2, 0.7 + 0.3 * ctaSpring).toFixed(4)})`,
                transformOrigin: "50% 50%",
              }}
            >
              <span>{cta}</span>
              <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden>
                <path
                  d="M5 17 H28 M28 17 L18 7 M28 17 L18 27"
                  fill="none"
                  stroke={onAccent}
                  strokeWidth="4.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
          ) : null}

          {ctaSub ? (
            <div
              style={{
                marginTop: 24,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.label * 0.96),
                letterSpacing: "0.06em",
                color: fg,
                opacity: ctaSubEnter * 0.62,
                transform: `translate3d(0, ${((1 - ctaSubEnter) * 14).toFixed(2)}px, 0)`,
              }}
            >
              {ctaSub}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
