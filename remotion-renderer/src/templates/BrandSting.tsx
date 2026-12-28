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
import { clamp01, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallBrandSting } from "./nightfall/NightfallCompactOverlays";

/**
 * `brand_sting` — compact RelatiV paper label with an accent play-mark tile,
 * for logo stings and creator/brand sign-offs. Pure token geometry, no assets.
 */
export const BrandSting: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallBrandSting cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const brand = slotText(slots, ["brand", "title", "name", "text", "label"]);
  const tagline = slotText(slots, ["tagline", "subtitle", "kicker", "overline"]);
  if (!brand) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;

  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const anchor = String(cue.anchor || "").toLowerCase();
  const topLane = anchor === "top" || anchor === "top_lane";
  const topPct = topLane
    ? Math.max(design.layout.top_lane_y_pct, 5)
    : anchor === "bottom"
      ? 62
      : 42;
  const markPop = springPop(t, cue.t0 + 0.02, fps, { damping: 11, stiffness: 190, mass: 0.65 });
  const underline = enterProgress(t, cue.t0 + 0.12, timing.slowS, timing.ease);
  const taglineP = enterProgress(t, cue.t0 + 0.14, timing.inS, timing.ease);

  return (
    <div
      data-motion-template="brand_sting"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        right: design.layout.margin_x,
        top: `${topPct}%`,
        transform: "translate3d(0, -50%, 0)",
        zIndex: 25,
        display: "flex",
        justifyContent: topLane ? "flex-start" : "center",
        pointerEvents: "none",
        opacity: alpha,
      }}
    >
      <div
        style={{
          position: "relative",
          display: "inline-flex",
          alignItems: "center",
          gap: 22,
          padding: "18px 28px 18px 20px",
          borderRadius: 22,
          background: paper,
          color: ink,
          border: `1.5px solid ${withAlpha(ink, 0.1)}`,
          boxShadow: "0 24px 56px rgba(0,0,0,0.42)",
          transform: `translate3d(0, ${((1 - enter) * 26 + (1 - exit) * -14).toFixed(
            2,
          )}px, 0) scale(${(0.9 + 0.1 * enter).toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        <div
          style={{
            width: 68,
            height: 68,
            borderRadius: 18,
            background: accent,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            flex: "0 0 auto",
            transform: `scale(${Math.max(0.2, markPop).toFixed(4)}) rotate(${(
              (1 - clamp01(markPop)) * -12
            ).toFixed(2)}deg)`,
            boxShadow: "0 8px 18px rgba(0,0,0,0.18)",
          }}
        >
          <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden>
            <path d="M11 6.5 L27 17 L11 27.5 Z" fill={ink} />
          </svg>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          <div
            style={{
              position: "relative",
              fontFamily: displayFontCss(design),
              fontWeight: 400,
              fontSize: 54,
              lineHeight: 1,
              letterSpacing: "0.015em",
              textTransform: "uppercase",
              color: ink,
              whiteSpace: "nowrap",
            }}
          >
            <span
              style={{
                position: "absolute",
                left: -4,
                right: -4,
                bottom: 0,
                height: 9,
                borderRadius: 999,
                background: accent,
                transform: `scaleX(${underline.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            />
            <span style={{ position: "relative" }}>{brand}</span>
          </div>
          {tagline ? (
            <div
              style={{
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: 24,
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                lineHeight: 1.15,
                color: design.colors.muted,
                opacity: taglineP,
                transform: `translate3d(0, ${((1 - taglineP) * 8).toFixed(2)}px, 0)`,
              }}
            >
              {tagline}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
