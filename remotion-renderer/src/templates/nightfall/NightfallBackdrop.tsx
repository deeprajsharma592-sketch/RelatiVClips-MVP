import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import type { ResolvedMotionDesign } from "../tokens";
import { withAlpha } from "../tokens";
import { nightfallPalette } from "./theme";

const DOTS: Array<{ x: number; y: number; r: number; phase: number; o: number }> = [
  { x: 8, y: 12, r: 1.6, phase: 0.2, o: 0.5 },
  { x: 17, y: 7, r: 1.2, phase: 1.4, o: 0.35 },
  { x: 27, y: 18, r: 1.8, phase: 2.6, o: 0.45 },
  { x: 36, y: 9, r: 1.1, phase: 0.9, o: 0.3 },
  { x: 47, y: 15, r: 1.5, phase: 3.4, o: 0.4 },
  { x: 58, y: 6, r: 1.3, phase: 1.9, o: 0.35 },
  { x: 68, y: 13, r: 1.7, phase: 4.1, o: 0.45 },
  { x: 79, y: 8, r: 1.2, phase: 2.2, o: 0.32 },
  { x: 88, y: 17, r: 1.6, phase: 0.5, o: 0.42 },
  { x: 94, y: 30, r: 1.1, phase: 3.1, o: 0.3 },
  { x: 6, y: 38, r: 1.3, phase: 1.1, o: 0.32 },
  { x: 92, y: 52, r: 1.4, phase: 2.9, o: 0.34 },
  { x: 10, y: 68, r: 1.5, phase: 4.4, o: 0.36 },
  { x: 89, y: 74, r: 1.3, phase: 0.8, o: 0.34 },
  { x: 20, y: 84, r: 1.2, phase: 2.4, o: 0.3 },
  { x: 78, y: 86, r: 1.7, phase: 1.6, o: 0.4 },
  { x: 50, y: 90, r: 1.1, phase: 3.8, o: 0.28 },
  { x: 64, y: 22, r: 1.2, phase: 0.1, o: 0.32 },
];

const GRID_STEP = 72;

/**
 * Nightfall v4 canvas: opaque dark-navy gradient, breathing blue accent2 glow,
 * faint drifting grid, diagonal light beam, dot field, soft vignette. Pure CSS
 * + deterministic motion from `t` (frame / fps) so renders are reproducible.
 */
export const NightfallBackdrop: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  frame?: number;
  variant?: "base" | "hero" | "scene" | "inset";
}> = ({ design, t, frame, variant = "base" }) => {
  const p = nightfallPalette(design);
  const time = Math.max(0, t);
  const f = frame ?? Math.round(time * 30);
  const driftX = -((time * 3.5) % GRID_STEP);
  const driftY = -((time * 2.2) % GRID_STEP);
  const glowBreathe = 1 + Math.sin(time * 0.45) * 0.035;
  const glowBreatheB = 1 + Math.cos(time * 0.38 + 1.2) * 0.04;
  const beamShift = Math.sin(time * 0.28) * 26;
  const isScene = variant === "scene";
  const isHero = variant === "hero";
  const isInset = variant === "inset";

  const glowA = isInset
    ? { left: "48%", top: "-6%", size: 980, alpha: 0.34 }
    : isScene
      ? { left: "56%", top: "4%", size: 900, alpha: 0.3 }
      : isHero
        ? { left: "50%", top: "34%", size: 1080, alpha: 0.42 }
        : { left: "62%", top: "10%", size: 980, alpha: 0.34 };
  const glowB = isScene
    ? { left: "-22%", top: "54%", size: 760, alpha: 0.16 }
    : { left: "-18%", top: isInset ? "68%" : "58%", size: 820, alpha: 0.2 };

  return (
    <AbsoluteFill
      data-nightfall-backdrop={variant}
      data-nightfall-frame={f}
      style={{
        overflow: "hidden",
        background: `linear-gradient(176deg, ${p.paper} 0%, #0A1230 52%, ${p.paperDeep} 100%)`,
      }}
    >
      {/* Deep base wash */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(120% 70% at 50% 0%, rgba(26, 40, 92, 0.55) 0%, rgba(7, 11, 26, 0) 62%)`,
        }}
      />

      {/* Blue accent2 glows */}
      <div
        style={{
          position: "absolute",
          left: glowA.left,
          top: glowA.top,
          width: glowA.size,
          height: glowA.size,
          marginLeft: -glowA.size / 2,
          marginTop: -glowA.size / 2,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${withAlpha(
            p.accent2,
            glowA.alpha,
          )} 0%, ${withAlpha(p.accent2, glowA.alpha * 0.42)} 34%, rgba(111,139,255,0) 68%)`,
          transform: `scale(${glowBreathe.toFixed(4)})`,
          willChange: "transform",
        }}
      />
      <div
        style={{
          position: "absolute",
          left: glowB.left,
          top: glowB.top,
          width: glowB.size,
          height: glowB.size,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${withAlpha(
            p.accent2,
            glowB.alpha,
          )} 0%, rgba(111,139,255,0) 66%)`,
          transform: `scale(${glowBreatheB.toFixed(4)})`,
        }}
      />
      {isHero ? (
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "56%",
            width: 760,
            height: 760,
            marginLeft: -380,
            marginTop: -380,
            borderRadius: "50%",
            background: `radial-gradient(circle, ${withAlpha(
              p.accent2,
              0.2,
            )} 0%, rgba(111,139,255,0) 64%)`,
            transform: `scale(${(1 + Math.sin(time * 0.6 + 0.8) * 0.05).toFixed(4)})`,
          }}
        />
      ) : null}

      {/* Faint drifting orthogonal grid */}
      <div
        style={{
          position: "absolute",
          inset: -GRID_STEP,
          transform: `translate3d(${driftX.toFixed(2)}px, ${driftY.toFixed(2)}px, 0)`,
          backgroundImage: `linear-gradient(${withAlpha(p.accent2, 0.075)} 1px, transparent 1px), linear-gradient(90deg, ${withAlpha(
            p.accent2,
            0.075,
          )} 1px, transparent 1px)`,
          backgroundSize: `${GRID_STEP}px ${GRID_STEP}px`,
          maskImage:
            "radial-gradient(ellipse 82% 72% at 50% 42%, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.45) 56%, rgba(0,0,0,0) 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 82% 72% at 50% 42%, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.45) 56%, rgba(0,0,0,0) 100%)",
          opacity: isHero ? 0.9 : 0.72,
        }}
      />

      {/* Motion asset library textures (bundled server-side, hidden ids) */}
      {!isInset ? (
        <Img
          src={staticFile("assets/motion/textures/glow_orb_blue.png")}
          style={{
            position: "absolute",
            left: isScene ? "54%" : "20%",
            top: isScene ? "-10%" : "6%",
            width: isHero ? 980 : 760,
            height: isHero ? 980 : 760,
            objectFit: "contain",
            opacity: isHero ? 0.5 : 0.36,
            mixBlendMode: "screen",
            transform: `translate3d(${(Math.sin(time * 0.33) * 10).toFixed(2)}px, ${(
              Math.cos(time * 0.27) * 8
            ).toFixed(2)}px, 0)`,
            pointerEvents: "none",
          }}
        />
      ) : null}
      <Img
        src={staticFile("assets/motion/textures/light_beam_diagonal.png")}
        style={{
          position: "absolute",
          left: "-8%",
          top: isHero ? "22%" : "30%",
          width: "116%",
          height: "72%",
          objectFit: "cover",
          opacity: isHero ? 0.32 : 0.2,
          mixBlendMode: "screen",
          transform: `translate3d(${(Math.sin(time * 0.26) * 14).toFixed(2)}px, 0, 0)`,
          pointerEvents: "none",
        }}
      />

      {/* Subtle diagonal light beam */}
      <div
        style={{
          position: "absolute",
          left: "34%",
          top: "-14%",
          width: 1180,
          height: 270,
          transform: `translate3d(${beamShift.toFixed(2)}px, 0, 0) rotate(-29deg)`,
          background: `linear-gradient(90deg, rgba(111,139,255,0) 0%, ${withAlpha(
            p.accent2,
            0.16,
          )} 32%, rgba(220, 228, 255, 0.12) 50%, ${withAlpha(p.accent2, 0.12)} 68%, rgba(111,139,255,0) 100%)`,
          filter: "blur(26px)",
          opacity: 0.78 + Math.sin(time * 0.32) * 0.12,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: "58%",
          top: "48%",
          width: 760,
          height: 120,
          transform: `translate3d(${(-beamShift * 0.5).toFixed(2)}px, 0, 0) rotate(-29deg)`,
          background: `linear-gradient(90deg, rgba(255,200,87,0) 0%, ${withAlpha(
            p.accent,
            0.08,
          )} 50%, rgba(255,200,87,0) 100%)`,
          filter: "blur(22px)",
          opacity: 0.7,
        }}
      />

      {/* Deterministic soft star dots */}
      <div style={{ position: "absolute", inset: 0 }}>
        {DOTS.map((dot, i) => {
          const twinkle = 0.55 + 0.45 * Math.sin(time * 0.7 + dot.phase);
          return (
            <div
              key={`nf-dot-${i}`}
              style={{
                position: "absolute",
                left: `${dot.x}%`,
                top: `${dot.y}%`,
                width: dot.r * 2,
                height: dot.r * 2,
                borderRadius: "50%",
                background: i % 3 === 0 ? p.accent : "#CFD9FF",
                opacity: dot.o * twinkle,
                transform: `translate3d(0, ${(Math.cos(time * 0.4 + dot.phase) * 3).toFixed(2)}px, 0)`,
                boxShadow: i % 3 === 0 ? `0 0 8px ${withAlpha(p.accent, 0.6)}` : undefined,
              }}
            />
          );
        })}
      </div>

      {/* Vignette + top edge sheen */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 78% 68% at 50% 44%, rgba(0,0,0,0) 42%, rgba(3,5,14,0.5) 76%, rgba(2,3,10,0.86) 100%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 0,
          height: 3,
          background: `linear-gradient(90deg, rgba(255,255,255,0) 0%, ${withAlpha(
            p.accent2,
            0.4,
          )} 30%, rgba(255,255,255,0.24) 50%, ${withAlpha(p.accent2, 0.4)} 70%, rgba(255,255,255,0) 100%)`,
          opacity: 0.55,
        }}
      />
    </AbsoluteFill>
  );
};
