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
import { NightfallIdentityPlate } from "./nightfall/NightfallCompactOverlays";

/**
 * `identity_plate` — RelatiV paper nameplate for lower thirds and name tags.
 * Accent rail slide-in, masked name reveal and a quiet role line above the
 * caption lane.
 */
export const IdentityPlate: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
}> = ({ cue, design, t }) => {
  if (isNightfallDesign(design)) {
    return <NightfallIdentityPlate cue={cue} design={design} t={t} />;
  }
  const slots = cue.slots || {};
  const name = slotText(slots, ["name", "title", "headline", "text", "label"]);
  const role = slotText(slots, ["role", "subtitle", "detail", "description", "caption"]);
  if (!name) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;
  const muted = design.colors.muted;
  const onAccent = design.colors.on_accent;

  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const compact = !role;
  const anchor = String(cue.anchor || "").toLowerCase();
  const anchorPct =
    anchor === "top" || anchor === "top_lane" ? 24 : anchor === "bottom" ? 67 : 67;
  const W = design.layout.width;
  const marginX = design.layout.margin_x;
  const maxPlateWidth = W - marginX * 2;
  const nameSize = compact
    ? fitDisplayFontSize(name, Math.min(maxPlateWidth - 150, 600), 62, 40)
    : fitDisplayFontSize(name, Math.min(maxPlateWidth - 150, 720), 76, 44);
  const roleP = enterProgress(t, cue.t0 + 0.12, timing.inS, timing.ease);
  const railP = enterProgress(t, cue.t0 + 0.04, timing.slowS, timing.ease);
  const underlineP = enterProgress(t, cue.t0 + 0.16, timing.slowS, timing.ease);

  return (
    <div
      data-motion-template="identity_plate"
      style={{
        position: "absolute",
        left: marginX,
        right: marginX,
        top: `${anchorPct}%`,
        transform: "translate3d(0, -50%, 0)",
        zIndex: 25,
        pointerEvents: "none",
        opacity: alpha,
      }}
    >
      <div
        style={{
          position: "relative",
          display: "inline-flex",
          alignItems: "stretch",
          maxWidth: maxPlateWidth,
          boxSizing: "border-box",
          borderRadius: compact ? 999 : 24,
          background: paper,
          color: ink,
          border: `1.5px solid ${withAlpha(ink, 0.1)}`,
          boxShadow: "0 26px 60px rgba(0,0,0,0.44)",
          overflow: "hidden",
          transform: `translate3d(${((1 - enter) * -46 + (1 - exit) * -18).toFixed(2)}px, 0, 0) scale(${(
            0.95 +
            0.05 * enter
          ).toFixed(4)})`,
          transformOrigin: "0% 50%",
        }}
      >
        <div
          style={{
            width: compact ? 16 : 18,
            flex: "0 0 auto",
            background: accent,
            transform: `scaleY(${railP.toFixed(4)})`,
            transformOrigin: "50% 0%",
          }}
        />
        <div
          style={{
            padding: compact ? "16px 30px 17px 22px" : "22px 34px 24px 26px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            gap: 6,
            minWidth: 0,
          }}
        >
          <div
            style={{
              position: "relative",
              fontFamily: displayFontCss(design),
              fontWeight: 400,
              fontSize: nameSize,
              lineHeight: 0.98,
              letterSpacing: "0.012em",
              textTransform: "uppercase",
              color: ink,
              whiteSpace: "nowrap",
              overflow: "hidden",
              paddingBottom: "0.06em",
            }}
          >
            <div
              style={{
                position: "absolute",
                left: -4,
                right: -4,
                bottom: "0.06em",
                height: "0.24em",
                borderRadius: 4,
                background: accent,
                transform: `scaleX(${underlineP.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            />
            <span
              style={{
                position: "relative",
                display: "inline-block",
                transform: `translate3d(0, ${((1 - clamp01(enter * 1.25)) * 110).toFixed(
                  2,
                )}%, 0)`,
              }}
            >
              {name}
            </span>
          </div>
          {role ? (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.label * 1.02),
                letterSpacing: "0.06em",
                textTransform: "uppercase",
                lineHeight: 1.15,
                color: muted,
                opacity: roleP,
                transform: `translate3d(0, ${((1 - roleP) * 12).toFixed(2)}px, 0)`,
              }}
            >
              <span
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: 999,
                  background: accent,
                  display: "inline-block",
                  flex: "0 0 auto",
                }}
              />
              {role}
            </div>
          ) : null}
        </div>
        {compact ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              paddingRight: 16,
              color: onAccent,
            }}
          >
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: 999,
                background: accent,
                display: "inline-block",
              }}
            />
          </div>
        ) : null}
      </div>
    </div>
  );
};
