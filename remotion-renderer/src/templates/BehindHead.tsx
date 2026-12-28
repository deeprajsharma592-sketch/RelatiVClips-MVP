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
import { clamp01, fitDisplayFontSize, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallBehindFallback } from "./nightfall/NightfallFullscreenScene";

/**
 * `behind_head` — giant RelatiV backdrop word/number with an accent marker
 * slab. When a speaker matte is available it renders inside the camera stage
 * below the cutout (the speaker covers part of the letters). Without a matte
 * (faceless / B-roll) it falls back to a full-screen typographic hero.
 */
export const BehindHead: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
  mode?: "behind" | "fullscreen";
}> = ({ cue, design, t, fps = 30, mode = "behind" }) => {
  if (mode === "fullscreen" && isNightfallDesign(design)) {
    return <NightfallBehindFallback cue={cue} design={design} t={t} fps={fps} />;
  }
  const _fps = fps;
  const slots = cue.slots || {};
  const word =
    slotText(slots, ["word", "headline", "title", "text", "value", "number", "label"]) || "";
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "tag"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "detail", "caption"]);
  if (!word) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;
  const onAccent = design.colors.on_accent;

  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  if (Math.min(exit, enter) <= 0.0005 && t >= cue.t0) {
    if (exit <= 0.0005) return null;
  }

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;
  const words = word.split(/\s+/).filter(Boolean);
  const wordStart = cue.t0 + 0.05;
  const wordStagger = Math.max(0.05, timing.staggerS * 0.85);
  const span = Math.max(0.1, cue.t1 - cue.t0);
  const drift = clamp01((t - cue.t0) / span);

  const size = fitDisplayFontSize(
    word,
    innerWidth * 0.96,
    Math.round(design.type.hero * 1.16),
    88,
  );
  const slabStart = wordStart + Math.min(words.length, 4) * wordStagger * 0.55;
  const slabP = enterProgress(t, slabStart, timing.slowS, timing.ease);
  const kickerP = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const subtitleP = enterProgress(t, slabStart + 0.12, timing.inS, timing.ease);

  const isBehind = mode === "behind";
  const centerY = isBehind ? H * 0.55 : H * 0.43;

  const wordNodes = words.map((w, idx) => {
    const p = enterProgress(t, wordStart + idx * wordStagger, timing.inS, timing.ease);
    return (
      <span
        key={`bh-word-${idx}-${w}`}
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
            transform: `translate3d(0, ${((1 - p) * 112).toFixed(2)}%, 0) rotate(${(
              (1 - p) * 2.4
            ).toFixed(2)}deg)`,
            transformOrigin: "0% 100%",
            opacity: clamp01(p * 1.6),
          }}
        >
          {w}
        </span>
      </span>
    );
  });

  const content = (
    <>
      {kicker ? (
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            padding: isBehind ? "8px 18px 9px" : "10px 22px 11px",
            borderRadius: 999,
            background: accent,
            color: onAccent,
            fontFamily: textFontCss(design),
            fontWeight: 800,
            fontSize: design.type.overline,
            letterSpacing: "0.14em",
            textTransform: "uppercase",
            lineHeight: 1.05,
            boxShadow: "0 10px 26px rgba(0,0,0,0.32)",
            opacity: kickerP * exit,
            transform: `translate3d(0, ${((1 - kickerP) * -16).toFixed(2)}px, 0)`,
            marginBottom: 22,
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
          {kicker}
        </div>
      ) : null}
      <div style={{ position: "relative", maxWidth: "100%" }}>
        {/* Accent marker slab behind the lower third of the word */}
        <div
          style={{
            position: "absolute",
            left: "-1.5%",
            right: "-1.5%",
            bottom: "0.06em",
            height: "0.3em",
            borderRadius: 999,
            background: accent,
            opacity: isBehind ? 0.94 : 0.9,
            transform: `scaleX(${slabP.toFixed(4)}) rotate(-1.2deg)`,
            transformOrigin: "0% 50%",
            zIndex: 0,
          }}
        />
        <div
          style={{
            position: "relative",
            zIndex: 1,
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "center",
            alignItems: "flex-end",
            columnGap: "0.18em",
            rowGap: "0.02em",
            fontFamily: displayFontCss(design),
            fontWeight: 400,
            fontSize: size,
            lineHeight: 0.9,
            letterSpacing: "0.01em",
            textTransform: "uppercase",
            color: isBehind ? paper : paper,
            textAlign: "center",
            textShadow: isBehind
              ? `0 10px 34px ${withAlpha(ink, 0.6)}, 0 2px 0 ${withAlpha(ink, 0.35)}`
              : "0 12px 38px rgba(0,0,0,0.55)",
          }}
        >
          {wordNodes}
        </div>
      </div>
      <div
        style={{
          width: Math.min(260, Math.max(140, word.length * 11)),
          height: isBehind ? 12 : 14,
          borderRadius: 999,
          background: accent,
          marginTop: 26,
          transform: `scaleX(${slabP.toFixed(4)})`,
          transformOrigin: "50% 50%",
          boxShadow: `0 0 0 1px ${withAlpha(ink, 0.08)}`,
        }}
      />
      {subtitle ? (
        <div
          style={{
            marginTop: 22,
            maxWidth: 820,
            fontFamily: textFontCss(design),
            fontWeight: 800,
            fontSize: Math.round(design.type.label * 1.02),
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            lineHeight: 1.2,
            color: paper,
            textAlign: "center",
            textShadow: "0 4px 18px rgba(0,0,0,0.5)",
            opacity: subtitleP * exit,
            transform: `translate3d(0, ${((1 - subtitleP) * 16).toFixed(2)}px, 0)`,
          }}
        >
          {subtitle}
        </div>
      ) : null}
    </>
  );

  return (
    <div
      data-motion-template="behind_head"
      data-mode={mode}
      style={{
        position: "absolute",
        inset: 0,
        zIndex: isBehind ? 12 : 25,
        pointerEvents: "none",
        overflow: "hidden",
        opacity: isBehind ? Math.min(enterProgress(t, cue.t0, timing.fastS, timing.ease), exit) : 1,
      }}
    >
      {!isBehind ? (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: Math.min(enterProgress(t, cue.t0, timing.fastS, timing.ease), exit) * 0.96,
            background: `radial-gradient(ellipse at 50% 40%, ${withAlpha(
              accent,
              0.18,
            )} 0%, rgba(0,0,0,0) 55%), linear-gradient(180deg, ${withAlpha(
              ink,
              0.9,
            )} 0%, ${withAlpha(ink, 0.7)} 46%, ${withAlpha(ink, 0.8)} 100%)`,
          }}
        />
      ) : (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: Math.min(enterProgress(t, cue.t0, timing.slowS, timing.ease), exit),
            background: `radial-gradient(ellipse at 50% 55%, ${withAlpha(
              ink,
              0.44,
            )} 0%, ${withAlpha(ink, 0.16)} 55%, rgba(0,0,0,0) 85%)`,
          }}
        />
      )}
      {/* Accent geometry: corner block + hairline ticks */}
      <div
        style={{
          position: "absolute",
          left: marginX,
          top: design.layout.safe_top + 36,
          width: 96,
          height: 12,
          borderRadius: 999,
          background: accent,
          transform: `scaleX(${enterProgress(t, cue.t0 + 0.04, timing.slowS, timing.ease).toFixed(
            4,
          )})`,
          transformOrigin: "0% 50%",
          opacity: exit,
        }}
      />
      <div
        style={{
          position: "absolute",
          right: -120,
          bottom: isBehind ? 380 : 180,
          width: 360,
          height: 360,
          borderRadius: 96,
          background: accent,
          opacity: isBehind ? 0.14 : 0.12,
          transform: `rotate(${(18 + drift * 6).toFixed(2)}deg) scale(${(
            0.9 +
            0.1 * enterProgress(t, cue.t0 + 0.06, timing.slowS, timing.ease)
          ).toFixed(4)})`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: marginX,
          right: marginX,
          top: centerY,
          transform: `translate3d(0, -50%, 0) translate3d(0, ${(
            (1 - enter) * 34 -
            drift * (isBehind ? 14 : 20) +
            (1 - exit) * -18
          ).toFixed(2)}px, 0) scale(${(1 + drift * (isBehind ? 0.025 : 0.035)).toFixed(4)})`,
          transformOrigin: "50% 50%",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          opacity: exit,
        }}
      >
        {content}
      </div>
    </div>
  );
};
