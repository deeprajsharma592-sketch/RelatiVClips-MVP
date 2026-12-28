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
  textFontCss,
  withAlpha,
} from "./tokens";
import { clamp01, fitDisplayFontSize, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallSceneTransition } from "./nightfall/NightfallSceneTransition";

/**
 * `scene_transition` — in-between beat bumper and full-frame paper/ink wipe.
 * The panel sweeps in from the left, holds a designed title card and sweeps
 * out to the right, with an accent strip trailing the paper edge.
 */
export const SceneTransition: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps?: number;
}> = ({ cue, design, t, fps = 30 }) => {
  if (isNightfallDesign(design)) {
    return <NightfallSceneTransition cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const title = slotText(slots, ["title", "headline", "text", "label", "kicker"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]);

  const timing = cueTiming(design, cue);
  const duration = Math.max(0.05, cue.t1 - cue.t0);
  const inS = Math.min(0.3, duration * 0.42);
  const outS = Math.min(0.28, duration * 0.42);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;
  const paperBase = design.colors.paper;
  const onAccent = design.colors.on_accent;

  const toneSource = [String(cue.variant || ""), slotText(slots, ["surface", "tone", "theme"])]
    .join(" ")
    .toLowerCase();
  const dark = /dark|\bink\b/.test(toneSource) && !/paper|light/.test(toneSource);
  const bg = dark ? ink : paperBase;
  const fg = dark ? paper : ink;

  const enterP = enterProgress(t, cue.t0, inS, timing.ease);
  const exitP = exitAlpha(t, cue.t1, outS, timing.exitEase);
  if (t >= cue.t1 || (t <= cue.t0 && enterP <= 0)) return null;

  const entering = t < cue.t0 + inS;
  const xPct = entering ? -112 * (1 - enterP) : 112 * (1 - exitP);
  if (Math.abs(xPct) >= 111.5) return null;

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2 - 80;
  const words = title.split(/\s+/).filter(Boolean);
  const titleFont = fitDisplayFontSize(
    title || "RELATIV",
    innerWidth,
    Math.round(design.type.display * 0.94),
    56,
  );
  const contentStart = cue.t0 + Math.min(inS * 0.55, 0.16);
  const barP = enterProgress(t, contentStart, timing.slowS, timing.ease);
  const kickerP = enterProgress(t, contentStart + 0.02, timing.fastS, timing.ease);

  return (
    <AbsoluteFill
      data-motion-template="scene_transition"
      style={{
        zIndex: 26,
        pointerEvents: "none",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(${xPct.toFixed(3)}%, 0, 0)`,
          willChange: "transform",
        }}
      >
        {/* Trailing accent strip attached to the panel's left edge */}
        <div
          style={{
            position: "absolute",
            left: -150,
            top: 0,
            width: 150,
            height: H,
            background: accent,
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: bg,
            boxShadow: "0 0 80px rgba(0,0,0,0.35)",
            overflow: "hidden",
          }}
        >
          {/* Paper grid / rules */}
          <div
            style={{
              position: "absolute",
              inset: 0,
              opacity: dark ? 0.16 : 0.5,
              backgroundImage: `repeating-linear-gradient(0deg, ${withAlpha(
                fg,
                0.09,
              )} 0px, ${withAlpha(fg, 0.09)} 2px, transparent 2px, transparent 54px), repeating-linear-gradient(90deg, ${withAlpha(
                fg,
                0.06,
              )} 0px, ${withAlpha(fg, 0.06)} 2px, transparent 2px, transparent 54px)`,
            }}
          />
          <div
            style={{
              position: "absolute",
              left: 0,
              top: 0,
              bottom: 0,
              width: 64,
              background: accent,
            }}
          />
          <div
            style={{
              position: "absolute",
              right: -170,
              bottom: -140,
              width: 520,
              height: 520,
              borderRadius: 120,
              background: accent,
              opacity: dark ? 0.2 : 0.28,
              transform: `rotate(${(18 + enterP * 10).toFixed(2)}deg)`,
            }}
          />
          <div
            style={{
              position: "absolute",
              left: marginX + 34,
              right: marginX,
              top: design.layout.safe_top + 70,
              height: 3,
              background: withAlpha(fg, 0.14),
              transform: `scaleX(${barP.toFixed(4)})`,
              transformOrigin: "0% 50%",
            }}
          />
          <div
            style={{
              position: "absolute",
              left: marginX + 34,
              right: marginX,
              top: 0,
              bottom: 0,
              paddingBottom: 260,
              boxSizing: "border-box",
              display: "flex",
              flexDirection: "column",
              alignItems: "flex-start",
              justifyContent: "center",
            }}
          >
            {kicker ? (
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 10,
                  padding: "10px 22px 11px",
                  borderRadius: 999,
                  background: accent,
                  color: onAccent,
                  fontFamily: textFontCss(design),
                  fontWeight: 800,
                  fontSize: design.type.overline,
                  letterSpacing: "0.14em",
                  textTransform: "uppercase",
                  lineHeight: 1.05,
                  opacity: kickerP,
                  transform: `translate3d(0, ${((1 - kickerP) * 14).toFixed(2)}px, 0)`,
                  marginBottom: 26,
                }}
              >
                {kicker}
              </div>
            ) : null}
            {title ? (
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "flex-end",
                  columnGap: "0.2em",
                  rowGap: "0.02em",
                  fontFamily: displayFontCss(design),
                  fontWeight: 400,
                  fontSize: titleFont,
                  lineHeight: 0.92,
                  letterSpacing: "0.01em",
                  textTransform: "uppercase",
                  color: fg,
                }}
              >
                {words.map((word, idx) => {
                  const p = enterProgress(
                    t,
                    contentStart + 0.04 + idx * Math.max(0.045, timing.staggerS * 0.7),
                    Math.max(0.16, Math.min(timing.inS, inS)),
                    timing.ease,
                  );
                  return (
                    <span
                      key={`transition-word-${idx}-${word}`}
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
            <div
              style={{
                width: 150,
                height: 12,
                borderRadius: 999,
                background: accent,
                marginTop: 30,
                transform: `scaleX(${barP.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            />
          </div>
          {/* Bottom-left marker ticks */}
          <div
            style={{
              position: "absolute",
              left: marginX + 34,
              bottom: 150,
              display: "flex",
              gap: 10,
            }}
          >
            {Array.from({ length: 4 }).map((_, idx) => (
              <span
                key={`transition-tick-${idx}`}
                style={{
                  width: idx === 0 ? 42 : 16,
                  height: 8,
                  borderRadius: 999,
                  background: idx === 0 ? accent : withAlpha(fg, 0.22),
                }}
              />
            ))}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
