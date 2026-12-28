import React from "react";
import { AbsoluteFill } from "remotion";
import type { ResolvedMotionDesign } from "./tokens";
import { withAlpha } from "./tokens";

/**
 * Faceless / audio-led base canvas: paper gradient, slow dot-grid drift and
 * RelatiV accent geometry using only the resolved tokens. It sits under the
 * camera stage and full-screen explainer scenes; when a B-roll source exists
 * the video panels simply cover it.
 */
export const FacelessCanvas: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  frame: number;
}> = ({ design, t, frame }) => {
  const { paper, surface, ink, accent } = design.colors;
  const step = 54;
  const driftX = -((Math.max(0, t) * 7) % step);
  const driftY = -((Math.max(0, t) * 4) % step);
  const W = design.layout.width;
  const H = design.layout.height;
  const breathe = 1 + 0.02 * Math.sin(Math.max(0, t) * 0.22);
  return (
    <AbsoluteFill
      data-motion-faceless-canvas
      style={{
        zIndex: 0,
        pointerEvents: "none",
        overflow: "hidden",
        background: `linear-gradient(145deg, ${surface} 0%, ${paper} 58%, #EDE6D7 100%)`,
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: -step,
          transform: `translate3d(${driftX.toFixed(2)}px, ${driftY.toFixed(2)}px, 0)`,
          backgroundImage: `radial-gradient(${withAlpha(ink, 0.16)} 1.7px, transparent 1.8px)`,
          backgroundSize: `${step}px ${step}px`,
          opacity: 0.8,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          top: design.layout.safe_top + 26,
          width: 96,
          height: 12,
          borderRadius: 999,
          background: accent,
        }}
      />
      <div
        style={{
          position: "absolute",
          right: -180,
          bottom: -150,
          width: 560,
          height: 560,
          borderRadius: 140,
          background: accent,
          opacity: 0.2,
          transform: `rotate(${(18 + Math.max(0, frame) * 0.03).toFixed(2)}deg) scale(${breathe.toFixed(
            4,
          )})`,
          transformOrigin: "50% 50%",
        }}
      />
      <div
        style={{
          position: "absolute",
          right: -110,
          top: 280,
          width: 300,
          height: 300,
          borderRadius: 999,
          border: `12px solid ${withAlpha(ink, 0.08)}`,
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(ellipse at 50% 42%, rgba(255,255,255,0.28) 0%, rgba(255,255,255,0) 58%, ${withAlpha(
            ink,
            0.1,
          )} 100%)`,
        }}
      />
      {/* Subtle paper edge rules */}
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          right: design.layout.margin_x,
          top: design.layout.safe_top,
          height: 2,
          background: withAlpha(ink, 0.1),
        }}
      />
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          right: design.layout.margin_x,
          bottom: Math.max(64, design.layout.safe_bottom - 100),
          height: 2,
          background: withAlpha(ink, 0.1),
        }}
      />
    </AbsoluteFill>
  );
};
