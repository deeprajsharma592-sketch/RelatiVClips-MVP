import React from "react";
import { AbsoluteFill } from "remotion";
import type { ResolvedMotionDesign } from "./tokens";
import { isNightfallDesign, openingFlashAlphaAt, withAlpha } from "./tokens";

/** Full-frame opening flash: white/paper core with an accent rim, ~4 frames. */
export const OpeningEffect: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
}> = ({ design, t }) => {
  const alpha = openingFlashAlphaAt(design, t);
  if (alpha <= 0.001) return null;
  const nightfall = isNightfallDesign(design);
  return (
    <AbsoluteFill
      data-motion-opening-flash
      style={{
        zIndex: 60,
        pointerEvents: "none",
        opacity: alpha,
        background: nightfall
          ? `radial-gradient(circle at 50% 42%, ${withAlpha("#DCE4FF", 0.95)} 0%, ${withAlpha(
              design.colors.accent2,
              0.85,
            )} 26%, ${design.colors.paper} 72%)`
          : `radial-gradient(circle at 50% 42%, ${design.colors.surface} 0%, ${design.colors.paper} 46%, ${design.colors.accent} 135%)`,
      }}
    />
  );
};
