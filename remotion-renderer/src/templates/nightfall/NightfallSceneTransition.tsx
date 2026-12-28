import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import {
  cueAccent,
  cueTiming,
  enterProgress,
  exitAlpha,
  withAlpha,
} from "../tokens";
import { slotText } from "../motion-math";
import { NightfallBackdrop } from "./NightfallBackdrop";
import { DotGrid, EyebrowPill, IndexTicks, MaskedLines, MicroIcon } from "./MicroUI";
import {
  glassChipStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  titleCaseCopy,
  wrapHeadline,
} from "./theme";

/**
 * Nightfall `scene_transition`: full-frame opaque navy panel wiping in from
 * the left with a trailing blue/gold edge, holding an overline pill + ~52px
 * title + accent rule + micro index chips, then wiping out to the right.
 */
export const NightfallSceneTransition: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]);
  const rawTitle = slotText(slots, ["title", "headline", "text", "label", "kicker"]);
  const title = titleCaseCopy(rawTitle);
  const index = slotText(slots, ["number", "index", "step"]);

  const timing = cueTiming(design, cue);
  const duration = Math.max(0.05, cue.t1 - cue.t0);
  const inS = Math.min(0.3, duration * 0.42);
  const outS = Math.min(0.28, duration * 0.42);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const enterP = enterProgress(t, cue.t0, inS, timing.ease);
  const exitP = exitAlpha(t, cue.t1, outS, timing.exitEase);
  if (t >= cue.t1 || (t <= cue.t0 && enterP <= 0)) return null;
  const entering = t < cue.t0 + inS;
  const xPct = entering ? -112 * (1 - enterP) : 112 * (1 - exitP);
  if (Math.abs(xPct) >= 111.5) return null;

  const W = design.layout.width;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;
  let titleSize = title.length <= 16 ? 56 : title.length <= 30 ? 52 : 46;
  let lines = title ? wrapHeadline(title, titleSize, innerWidth - 20, "balanced") : [];
  while (lines.length > 3 && titleSize > 40) {
    titleSize -= 2;
    lines = wrapHeadline(title, titleSize, innerWidth - 20, "balanced");
  }

  const contentStart = cue.t0 + Math.min(inS * 0.55, 0.16);
  const barP = enterProgress(t, contentStart, timing.slowS, timing.ease);
  const kickerP = enterProgress(t, contentStart + 0.02, timing.fastS, timing.ease);
  const chipP = enterProgress(t, contentStart + 0.14, timing.inS, timing.ease);

  return (
    <AbsoluteFill
      data-motion-template="scene_transition"
      data-anchor="nightfall_scene"
      style={{ zIndex: 26, pointerEvents: "none", overflow: "hidden" }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(${xPct.toFixed(3)}%, 0, 0)`,
          willChange: "transform",
          boxShadow: "0 0 90px rgba(0,0,0,0.5)",
        }}
      >
        {/* Trailing accent edge attached to panel left */}
        <div
          style={{
            position: "absolute",
            left: -34,
            top: 0,
            width: 34,
            height: "100%",
            background: `linear-gradient(90deg, rgba(111,139,255,0) 0%, ${withAlpha(
              p.accent2,
              0.65,
            )} 52%, ${accent} 100%)`,
            filter: "blur(1px)",
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            overflow: "hidden",
            background: p.paper,
          }}
        >
          <NightfallBackdrop design={design} t={t} frame={Math.round(t * fps)} variant="scene" />

          {/* Faint outlined arrow glyph in background */}
          <div
            style={{
              position: "absolute",
              right: -40,
              bottom: 250,
              width: 420,
              height: 420,
              opacity: 0.16,
              transform: `rotate(${(14 + (1 - enterP) * 10).toFixed(2)}deg)`,
            }}
          >
            <svg width="420" height="420" viewBox="0 0 100 100" aria-hidden>
              <path
                d="M22 78 L78 22 M78 22 L34 22 M78 22 L78 66"
                fill="none"
                stroke={p.accent2}
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>

          {/* Top overline */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              right: marginX,
              top: 136,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              opacity: kickerP,
              transform: `translate3d(0, ${((1 - kickerP) * 14).toFixed(2)}px, 0)`,
            }}
          >
            <EyebrowPill
              design={design}
              label={(kicker || (index ? `Part ${index}` : "Next")).toUpperCase()}
              icon="arrow"
              tone="blue"
            />
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              {index ? (
                <span style={{ ...nfText(design), fontSize: 16, color: "rgba(226,233,255,0.78)" }}>{index}</span>
              ) : null}
              <IndexTicks count={4} active={1} accent={accent} inactive="rgba(244,246,255,0.2)" />
            </div>
          </div>

          {/* Center lockup */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              right: marginX,
              top: "46%",
              transform: `translate3d(0, -50%, 0) translate3d(${((1 - enterP) * 40).toFixed(2)}px, 0, 0)`,
            }}
          >
            {lines.length ? (
              <MaskedLines
                t={t}
                start={contentStart + 0.04}
                stagger={Math.max(0.055, timing.staggerS * 0.8)}
                duration={Math.max(0.24, Math.min(timing.inS, inS + 0.08))}
                ease={timing.ease}
                lines={lines}
                style={{
                  ...nfDisplay(design),
                  fontSize: titleSize,
                  lineHeight: 1.08,
                  color: p.ink,
                  textShadow: "0 12px 40px rgba(2,5,18,0.5)",
                }}
              />
            ) : null}
            <div
              style={{
                marginTop: 26,
                display: "flex",
                alignItems: "center",
                gap: 12,
                transform: `scaleX(${barP.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            >
              <span
                style={{
                  width: 150,
                  height: 4,
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${accent}, ${p.accent2})`,
                  boxShadow: `0 0 16px ${withAlpha(accent, 0.4)}`,
                }}
              />
              <span style={{ width: 8, height: 8, borderRadius: 999, background: accent }} />
            </div>
            <div
              style={{
                marginTop: 30,
                display: "flex",
                alignItems: "center",
                gap: 10,
                opacity: chipP,
                transform: `translate3d(0, ${((1 - chipP) * 12).toFixed(2)}px, 0)`,
              }}
            >
              {["Setup", "Shift", "Payoff"].map((word, idx) => (
                <span
                  key={`transition-chip-${word}`}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 7,
                    padding: "8px 13px",
                    ...glassChipStyle(999),
                    ...overlineStyle(
                      design,
                      idx === 1 ? "rgba(255, 228, 178, 0.88)" : "rgba(214, 223, 252, 0.7)",
                    ),
                    fontSize: 15,
                    letterSpacing: "0.13em",
                    background:
                      idx === 1
                        ? withAlpha(p.accent2, 0.18)
                        : "linear-gradient(150deg, rgba(24, 34, 72, 0.72) 0%, rgba(11, 17, 40, 0.62) 100%)",
                  }}
                >
                  <span
                    style={{
                      width: 5,
                      height: 5,
                      borderRadius: 999,
                      background: idx === 1 ? accent : "rgba(244,246,255,0.35)",
                    }}
                  />
                  {word}
                </span>
              ))}
            </div>
          </div>

          <DotGrid
            cols={6}
            rows={3}
            gap={14}
            opacity={0.36 * chipP}
            style={{ position: "absolute", right: marginX + 6, top: 250 }}
          />

          {/* Bottom micro row */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              right: marginX,
              top: 1356,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              opacity: 0.85 * kickerP,
            }}
          >
            <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.16em", color: "rgba(196,207,244,0.55)" }}>
              NEXT · {String(Math.max(1, lines.length)).padStart(2, "0")}
            </span>
            <div style={{ display: "flex", alignItems: "center", gap: 8, color: accent }}>
              <MicroIcon name="arrow" size={16} />
              <span style={{ width: 64, height: 1, background: "rgba(255,255,255,0.16)" }} />
            </div>
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
