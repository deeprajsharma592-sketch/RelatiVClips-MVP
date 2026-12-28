import React from "react";
import { AbsoluteFill } from "remotion";
import type { ResolvedMotionDesign } from "./tokens";

const GRAIN_SVG =
  "<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'>" +
  "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.86' numOctaves='2' stitchTiles='stitch'/>" +
  "<feColorMatrix type='saturate' values='0'/></filter>" +
  "<rect width='100%' height='100%' filter='url(%23n)'/></svg>";
const GRAIN_URL = `url("data:image/svg+xml,${encodeURIComponent(GRAIN_SVG)}")`;

/** Subtle film finish: vignette + deterministic per-frame grain over the footage. */
export const GradeOverlay: React.FC<{
  design: ResolvedMotionDesign;
  frame: number;
}> = ({ design, frame }) => {
  const { vignette, grain } = design.grade;
  if (vignette <= 0 && grain <= 0) return null;
  const step = Math.floor(frame);
  const offsetX = (step * 53) % 180;
  const offsetY = (step * 97) % 180;
  return (
    <AbsoluteFill
      data-motion-grade-overlay
      style={{
        zIndex: 15,
        pointerEvents: "none",
        overflow: "hidden",
      }}
    >
      {vignette > 0 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 44%, rgba(8,8,12,${Math.min(
              0.85,
              vignette * 1.45,
            ).toFixed(3)}) 100%)`,
          }}
        />
      ) : null}
      {grain > 0 ? (
        <div
          style={{
            position: "absolute",
            inset: -180,
            backgroundImage: GRAIN_URL,
            backgroundSize: "180px 180px",
            backgroundPosition: `${offsetX}px ${offsetY}px`,
            opacity: Math.min(0.22, grain * 2.1),
            mixBlendMode: "overlay",
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};
