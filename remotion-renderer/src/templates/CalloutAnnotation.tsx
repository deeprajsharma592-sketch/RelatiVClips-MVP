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
import { clamp01, fitDisplayFontSize, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallCalloutAnnotation } from "./nightfall/NightfallCompactOverlays";

/** Deterministic hand-drawn ellipse-ish marker ring. */
const RING_PATH =
  "M14 64 C10 30 56 10 122 9 C186 8 228 28 229 58 C230 90 184 110 118 111 C54 112 12 94 14 64 C15 52 22 42 30 36";

const ARROW_PATH = "M12 10 C64 16 112 44 138 92 M138 92 L106 84 M138 92 L132 60";

/**
 * `callout_annotation` — RelatiV editorial callout shapes: marker ring,
 * underline swipe, curved arrow and paper tag. Handles both a short callout
 * label (`gfx_callout_arrow`) and a labelled focus note (`gfx_screen_magnifier`).
 */
export const CalloutAnnotation: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallCalloutAnnotation cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const label = slotText(slots, ["label", "title", "text", "headline", "name", "value"]);
  const detail = slotText(slots, ["detail", "subtitle", "body", "description", "caption"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]);
  if (!label && !detail) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.paper;
  const surface = design.colors.surface;
  const muted = design.colors.muted;
  const onAccent = design.colors.on_accent;

  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const anchor = String(cue.anchor || "").toLowerCase();
  const anchorPct = anchor === "top" || anchor === "top_lane" ? 28 : anchor === "bottom" ? 50 : 39;
  const W = design.layout.width;
  const marginX = design.layout.margin_x;

  const spring = springPop(t, cue.t0 + 0.02, fps, { damping: 12, stiffness: 170, mass: 0.7 });
  const ringDraw = enterProgress(t, cue.t0 + 0.06, timing.slowS, timing.ease);
  const underline = enterProgress(t, cue.t0 + 0.12, timing.slowS, timing.ease);
  const arrowDraw = enterProgress(t, cue.t0 + 0.14, timing.slowS, timing.ease);
  const greenDot = springPop(t, cue.t0 + 0.2, fps, { damping: 11, stiffness: 200, mass: 0.6 });
  const kickerP = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);

  if (detail) {
    const cardWidth = Math.min(W - marginX * 2, 820);
    const labelSize = fitDisplayFontSize(label || detail, cardWidth - 104, 82, 42);
    const terms = label.split(/\s+/).filter(Boolean);
    return (
      <div
        data-motion-template="callout_annotation"
        data-variant="focus"
        style={{
          position: "absolute",
          inset: 0,
          zIndex: 25,
          pointerEvents: "none",
          opacity: alpha,
        }}
      >
        <div
          style={{
            position: "absolute",
            left: (W - cardWidth) / 2,
            top: `${anchorPct}%`,
            width: cardWidth,
            transform: `translate3d(0, -50%, 0) translate3d(0, ${(
              (1 - enter) * 38 +
              (1 - exit) * -16
            ).toFixed(2)}px, 0) scale(${(0.93 + 0.07 * enter).toFixed(4)})`,
            transformOrigin: "50% 50%",
          }}
        >
          {/* Focus corner brackets */}
          {(
            [
              { top: -14, left: -14, borderTop: `6px solid ${accent}`, borderLeft: `6px solid ${accent}` },
              { top: -14, right: -14, borderTop: `6px solid ${accent}`, borderRight: `6px solid ${accent}` },
              { bottom: -14, left: -14, borderBottom: `6px solid ${accent}`, borderLeft: `6px solid ${accent}` },
              { bottom: -14, right: -14, borderBottom: `6px solid ${accent}`, borderRight: `6px solid ${accent}` },
            ] as React.CSSProperties[]
          ).map((corner, idx) => (
            <div
              key={`bracket-${idx}`}
              style={{
                position: "absolute",
                width: 34,
                height: 34,
                ...corner,
                opacity: arrowDraw,
                transform: `scale(${(0.6 + 0.4 * ringDraw).toFixed(4)})`,
              }}
            />
          ))}
          <div
            style={{
              position: "relative",
              boxSizing: "border-box",
              width: "100%",
              padding: "40px 46px 42px 52px",
              borderRadius: 26,
              background: surface,
              color: ink,
              border: `1.5px solid ${withAlpha(ink, 0.1)}`,
              boxShadow: "0 30px 74px rgba(0,0,0,0.45)",
              overflow: "hidden",
            }}
          >
            <div
              style={{
                position: "absolute",
                left: 0,
                top: 0,
                bottom: 0,
                width: 14,
                background: accent,
                transform: `scaleY(${enterProgress(t, cue.t0 + 0.05, timing.slowS, timing.ease).toFixed(
                  4,
                )})`,
                transformOrigin: "50% 0%",
              }}
            />
            {kicker ? (
              <div
                style={{
                  fontFamily: textFontCss(design),
                  fontWeight: 800,
                  fontSize: design.type.overline,
                  letterSpacing: "0.15em",
                  textTransform: "uppercase",
                  color: muted,
                  lineHeight: 1.1,
                  marginBottom: 12,
                  opacity: kickerP,
                }}
              >
                {kicker}
              </div>
            ) : null}
            <div
              style={{
                position: "relative",
                display: "inline-block",
                fontFamily: displayFontCss(design),
                fontWeight: 400,
                fontSize: labelSize,
                lineHeight: 0.98,
                letterSpacing: "0.01em",
                textTransform: "uppercase",
                color: ink,
              }}
            >
              <div
                style={{
                  position: "absolute",
                  left: -8,
                  right: -8,
                  bottom: "0.04em",
                  height: "0.32em",
                  background: accent,
                  borderRadius: 6,
                  transform: `scaleX(${underline.toFixed(4)}) rotate(-0.8deg)`,
                  transformOrigin: "0% 50%",
                  zIndex: 0,
                }}
              />
              <div style={{ position: "relative", zIndex: 1, display: "flex", flexWrap: "wrap", columnGap: "0.2em", rowGap: "0.02em" }}>
                {terms.map((term, idx) => {
                  const p = enterProgress(
                    t,
                    cue.t0 + 0.06 + idx * Math.max(0.04, timing.staggerS * 0.6),
                    timing.inS,
                    timing.ease,
                  );
                  return (
                    <span
                      key={`callout-word-${idx}-${term}`}
                      style={{
                        display: "inline-block",
                        overflow: "hidden",
                        paddingBottom: "0.08em",
                        marginBottom: "-0.08em",
                      }}
                    >
                      <span
                        style={{
                          display: "inline-block",
                          transform: `translate3d(0, ${((1 - p) * 112).toFixed(2)}%, 0)`,
                          opacity: clamp01(p * 1.6),
                        }}
                      >
                        {term}
                      </span>
                    </span>
                  );
                })}
              </div>
            </div>
            {detail ? (
              <div
                style={{
                  marginTop: 18,
                  fontFamily: textFontCss(design),
                  fontWeight: 800,
                  fontSize: Math.round(design.type.body * 0.66),
                  lineHeight: 1.18,
                  letterSpacing: "-0.01em",
                  color: ink,
                  opacity: enterProgress(t, cue.t0 + 0.2, timing.inS, timing.ease) * 0.78,
                  transform: `translate3d(0, ${(
                    (1 - enterProgress(t, cue.t0 + 0.2, timing.inS, timing.ease)) *
                    16
                  ).toFixed(2)}px, 0)`,
                }}
              >
                {detail}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  // Short marker callout tag with ring + arrow.
  const tagFont = fitDisplayFontSize(label, Math.min(W - marginX * 2 - 120, 720), 86, 46);
  const tagWidth = Math.min(W - marginX * 2 - 80, Math.max(300, Math.round(label.length * tagFont * 0.54 + 110)));
  const tagLeft = Math.max(marginX, Math.round((W - tagWidth) / 2) - 34);
  return (
    <div
      data-motion-template="callout_annotation"
      data-variant="marker"
      style={{
        position: "absolute",
        inset: 0,
        zIndex: 25,
        pointerEvents: "none",
        opacity: alpha,
      }}
    >
      <div
        style={{
          position: "absolute",
          left: tagLeft,
          top: `${anchorPct}%`,
          width: tagWidth,
          transform: `translate3d(0, -50%, 0) translate3d(0, ${(
            (1 - enter) * 30 +
            (1 - exit) * -14
          ).toFixed(2)}px, 0) rotate(${(-2 + (1 - clamp01(spring)) * -3).toFixed(2)}deg) scale(${(
            0.9 +
            0.1 * Math.min(1.04, spring)
          ).toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {/* Hand-drawn marker ring clipped in from left */}
        <div
          style={{
            position: "absolute",
            left: -26,
            right: -26,
            top: -24,
            bottom: -24,
            clipPath: `inset(0 ${((1 - ringDraw) * 100).toFixed(2)}% 0 0)`,
          }}
        >
          <svg width="100%" height="100%" viewBox="0 0 244 122" preserveAspectRatio="none" aria-hidden>
            <path
              d={RING_PATH}
              fill="none"
              stroke={accent}
              strokeWidth="7"
              strokeLinecap="round"
              strokeLinejoin="round"
              opacity="0.95"
            />
          </svg>
        </div>
        <div
          style={{
            position: "relative",
            display: "inline-flex",
            alignItems: "center",
            gap: 18,
            padding: "22px 30px 23px 26px",
            borderRadius: 18,
            background: paper,
            color: ink,
            border: `1.5px solid ${withAlpha(ink, 0.1)}`,
            boxShadow: "0 26px 58px rgba(0,0,0,0.43)",
          }}
        >
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              width: 44,
              height: 44,
              flex: "0 0 auto",
              borderRadius: 12,
              background: accent,
              color: onAccent,
              fontFamily: textFontCss(design),
              fontWeight: 800,
              fontSize: 22,
              transform: `scale(${(0.6 + 0.4 * greenDot).toFixed(4)})`,
            }}
          >
            <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden>
              <path
                d="M5 12 H19 M19 12 L13 6 M19 12 L13 18"
                fill="none"
                stroke={onAccent}
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
          <span
            style={{
              fontFamily: displayFontCss(design),
              fontWeight: 400,
              fontSize: tagFont,
              lineHeight: 0.98,
              letterSpacing: "0.01em",
              textTransform: "uppercase",
              whiteSpace: "nowrap",
              position: "relative",
            }}
          >
            <span
              style={{
                position: "absolute",
                left: -4,
                right: -4,
                bottom: "0.02em",
                height: "0.3em",
                borderRadius: 4,
                background: accent,
                transform: `scaleX(${underline.toFixed(4)})`,
                transformOrigin: "0% 50%",
                zIndex: 0,
              }}
            />
            <span style={{ position: "relative", zIndex: 1 }}>{label}</span>
          </span>
        </div>
        {/* Curved pointer arrow + anchor dot */}
        <div
          style={{
            position: "absolute",
            left: tagWidth - 54,
            top: "78%",
            width: 164,
            height: 122,
            clipPath: `inset(0 ${((1 - arrowDraw) * 100).toFixed(2)}% 0 0)`,
          }}
        >
          <svg width="164" height="122" viewBox="0 0 150 112" aria-hidden>
            <path
              d={ARROW_PATH}
              fill="none"
              stroke={accent}
              strokeWidth="7"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>
        <div
          style={{
            position: "absolute",
            left: tagWidth + 72,
            top: "calc(78% + 78px)",
            width: 26,
            height: 26,
            borderRadius: 999,
            background: accent,
            border: `4px solid ${ink}`,
            transform: `translate(-50%, -50%) scale(${Math.max(0, greenDot).toFixed(4)})`,
            boxShadow: "0 6px 18px rgba(0,0,0,0.35)",
          }}
        />
      </div>
    </div>
  );
};
