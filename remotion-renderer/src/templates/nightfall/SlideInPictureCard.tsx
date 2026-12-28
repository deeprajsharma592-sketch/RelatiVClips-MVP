import React from "react";
import type { CSSProperties } from "react";
import { Img } from "remotion";
import type { ResolvedMotionDesign } from "../tokens";
import { withAlpha } from "../tokens";
import { clamp01 } from "../motion-math";
import { floatY, nfText, nightfallPalette } from "./theme";

/**
 * Buttery-smooth picture card used for floating source-video stills and asset
 * cards. One eased transform per element (translate3d + rotate + scale),
 * no layout reflow, image preloaded by Remotion <Img>, subtle idle float.
 */
function outExpo(p: number): number {
  const x = clamp01(p);
  return x >= 1 ? 1 : 1 - Math.pow(2, -10 * x);
}

export const SlideInPictureCard: React.FC<{
  design: ResolvedMotionDesign;
  src: string;
  t: number;
  start?: number;
  left: number;
  top: number;
  width: number;
  height: number;
  rotateY?: number;
  rotateX?: number;
  rotateZ?: number;
  translateZ?: number;
  fromX?: number;
  fromY?: number;
  duration?: number;
  phase?: number;
  floatAmp?: number;
  label?: string;
  radius?: number;
  style?: CSSProperties;
}> = ({
  design,
  src,
  t,
  start = 0,
  left,
  top,
  width,
  height,
  rotateY = 0,
  rotateX = 0,
  rotateZ = 0,
  translateZ = 0,
  fromX = 0,
  fromY = 28,
  duration = 0.62,
  phase = 0,
  floatAmp = 6,
  label,
  radius = 26,
  style,
}) => {
  const p = nightfallPalette(design);
  const raw = clamp01((t - start) / Math.max(0.12, duration));
  if (raw <= 0) return null;
  const e = outExpo(raw);
  const opacity = clamp01(raw * 2.2);
  const x = (1 - e) * fromX;
  const y = (1 - e) * fromY;
  const z = (1 - e) * -60;
  const ry = rotateY + (1 - e) * -14;
  const rx = rotateX + (1 - e) * -6;
  const rz = rotateZ + (1 - e) * -4;
  const scale = 0.9 + 0.1 * e;
  const blur = (1 - e) * 7;
  const drift = floatY(t, phase, floatAmp, 0.8);
  const driftRot = Math.sin(t * 0.52 + phase) * 0.8;

  return (
    <div
      data-nightfall-picture-card
      style={{
        position: "absolute",
        left,
        top,
        width,
        height,
        perspective: 1200,
        pointerEvents: "none",
        zIndex: 3,
        ...style,
      }}
    >
      <div
        style={{
          width: "100%",
          height: "100%",
          borderRadius: radius,
          overflow: "hidden",
          position: "relative",
          background: "linear-gradient(150deg, #18244E 0%, #0A1026 100%)",
          border: "1px solid rgba(255,255,255,0.17)",
          boxShadow: `0 26px 60px rgba(0,0,0,0.55), 0 0 0 1px rgba(111,139,255,0.08), inset 0 1px 0 rgba(255,255,255,0.14)`,
          transformOrigin: "50% 55%",
          transform: `translate3d(${x.toFixed(2)}px, ${(y + drift).toFixed(2)}px, ${(translateZ + z).toFixed(2)}px) rotateY(${(
            ry + driftRot
          ).toFixed(2)}deg) rotateX(${rx.toFixed(2)}deg) rotateZ(${(rz + driftRot * 0.4).toFixed(
            2,
          )}deg) scale(${scale.toFixed(4)})`,
          opacity,
          filter: blur > 0.15 ? `blur(${blur.toFixed(2)}px)` : undefined,
          willChange: "transform, opacity, filter",
        }}
      >
        <Img
          src={src}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            display: "block",
          }}
        />
        {/* soft grade + glass border sheen */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(7,11,26,0.02) 0%, rgba(7,11,26,0) 52%, rgba(7,11,26,0.62) 100%)",
            pointerEvents: "none",
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(120deg, rgba(255,255,255,0.16) 0%, rgba(255,255,255,0) 28%, rgba(255,255,255,0) 78%, rgba(111,139,255,0.12) 100%)",
            pointerEvents: "none",
          }}
        />
        {label ? (
          <div
            style={{
              position: "absolute",
              left: 12,
              bottom: 11,
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "5px 10px",
              borderRadius: 999,
              background: "rgba(7,11,26,0.62)",
              border: `1px solid rgba(255,255,255,0.16)`,
              ...nfText(design),
              fontSize: 12,
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              color: withAlpha(p.ink, 0.86),
            }}
          >
            <span style={{ width: 5, height: 5, borderRadius: 999, background: p.accent }} />
            {label}
          </div>
        ) : null}
      </div>
    </div>
  );
};
