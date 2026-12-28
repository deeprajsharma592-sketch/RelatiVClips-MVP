import React from "react";
import { AbsoluteFill, Audio, useCurrentFrame, useVideoConfig } from "remotion";
import { STAGE_H, STAGE_W, clamp } from "./edit-math";
import { resolveMotionDesign, useMotionFonts } from "./templates";
import type { RelatiVEditProps } from "./types";

export interface FacelessRun {
  first: number;
  last: number;
  t0: number;
  t1: number;
  scene_kind: string;
  camera_move: string;
  palette: string;
  hero_label: string;
  why?: string;
}

export interface FacelessPlan {
  style: "FACELESS";
  mode: "map_explainer" | "parallax_story" | "3d_explainer" | "editorial_collage" | "roblox_story";
  language: string;
  typography?: { language?: string; fonts?: string[]; rtl?: boolean };
  palette?: Record<string, string>;
  words: Array<{ text: string; start: number; end: number }>;
  runs: FacelessRun[];
}

const fonts = resolveMotionDesign(undefined);

function activeRun(runs: FacelessRun[], t: number): FacelessRun {
  for (const r of runs) {
    if (t >= r.t0 && t < r.t1) return r;
  }
  return runs[runs.length - 1];
}

export const FacelessComposition: React.FC<RelatiVEditProps & { plan: FacelessPlan }> = ({
  plan,
  sourceSrc,
  muted = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  useMotionFonts(fonts, true);

  const t = frame / Math.max(1, fps);
  const run = activeRun(plan.runs, t);
  const p = clamp((t - run.t0) / Math.max(0.1, run.t1 - run.t0), 0, 1);

  const palette = plan.palette || {
    bg: "#0B5CC8",
    secondary: "#062B3A",
    accent: "#E6392F",
    highlight: "#C9F24D",
    text: "#FFFFFF",
  };
  const rtl = Boolean(plan.typography?.rtl);
  const fontStack = (plan.typography?.fonts || ["Inter", "Noto Sans", "sans-serif"]).join(", ");

  // Continuous living camera motion (3-7% push + drift; never static)
  const zoom = 1 + 0.06 * p;
  const panX = run.camera_move === "pan_track" ? (p - 0.5) * 44 : Math.sin(t * 0.7) * 14;
  const panY = run.camera_move === "crane_pull" ? -p * 30 : Math.cos(t * 0.5) * 10;

  const captionWords = plan.words
    .slice(run.first, run.last + 1)
    .map((w) => w.text)
    .join(" ");

  return (
    <AbsoluteFill
      data-faceless-mode={plan.mode}
      data-faceless-language={plan.language}
      style={{
        width: STAGE_W,
        height: STAGE_H,
        backgroundColor: palette.bg,
        color: palette.text,
        fontFamily: fontStack,
        overflow: "hidden",
      }}
    >
      {sourceSrc && <Audio src={sourceSrc} muted={muted} />}

      {/* Background Depth Layer */}
      <AbsoluteFill
        style={{
          background:
            plan.mode === "editorial_collage"
              ? `linear-gradient(155deg, ${palette.bg} 0%, #EFECE3 100%)`
              : `radial-gradient(circle at 50% 42%, ${palette.bg} 0%, ${palette.secondary} 100%)`,
          transform: `scale(${zoom.toFixed(4)}) translate3d(${panX.toFixed(1)}px, ${panY.toFixed(1)}px, 0)`,
        }}
      >
        {/* Mode-specific tactical grid / desk / horizon lines */}
        {(plan.mode === "map_explainer" || plan.mode === "3d_explainer" || plan.mode === "editorial_collage") && (
          <div
            style={{
              position: "absolute",
              inset: -80,
              backgroundImage:
                plan.mode === "editorial_collage"
                  ? "radial-gradient(rgba(20,21,25,0.12) 1.5px, transparent 1.6px)"
                  : "linear-gradient(rgba(255,255,255,0.08) 1.5px, transparent 1.5px), linear-gradient(90deg, rgba(255,255,255,0.08) 1.5px, transparent 1.5px)",
              backgroundSize: "54px 54px",
            }}
          />
        )}
      </AbsoluteFill>

      {/* Midground Mode Focal Stage */}
      <div
        style={{
          position: "absolute",
          left: 88,
          right: 88,
          top: 380,
          height: 760,
          borderRadius: 28,
          border: `3px solid ${plan.mode === "editorial_collage" ? "#141519" : "rgba(255,255,255,0.2)"}`,
          background:
            plan.mode === "editorial_collage"
              ? "rgba(255,255,255,0.85)"
              : "rgba(8, 14, 28, 0.42)",
          boxShadow: "0 24px 70px rgba(0,0,0,0.32)",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          padding: 48,
          transform: `translate3d(${(panX * 0.4).toFixed(1)}px, ${(panY * 0.4).toFixed(1)}px, 0)`,
        }}
      >
        <div
          style={{
            padding: "8px 20px",
            borderRadius: 999,
            backgroundColor: palette.accent,
            color: plan.mode === "editorial_collage" ? "#141519" : "#FFFFFF",
            fontSize: 24,
            fontWeight: 800,
            letterSpacing: "0.06em",
            textTransform: "uppercase",
            marginBottom: 28,
          }}
        >
          {run.scene_kind.replace(/_/g, " ")}
        </div>

        {/* Hero Visual Anchor / Highlighter / Route / Stamp */}
        <div
          style={{
            fontSize: 84,
            fontWeight: 900,
            lineHeight: 1.04,
            textAlign: "center",
            padding: plan.mode === "editorial_collage" ? "10px 24px" : 0,
            backgroundColor: plan.mode === "editorial_collage" ? palette.highlight : "transparent",
            color: plan.mode === "editorial_collage" ? "#FFFFFF" : palette.text,
            borderRadius: 12,
            transform: `scale(${(0.95 + 0.05 * clamp(p * 3, 0, 1)).toFixed(4)})`,
          }}
        >
          {run.hero_label}
        </div>
      </div>

      {/* Lower-center safe-zone captions (with RTL support) */}
      <div
        dir={rtl ? "rtl" : "ltr"}
        style={{
          position: "absolute",
          left: 86,
          right: 86,
          top: 1330,
          textAlign: "center",
          fontSize: 54,
          fontWeight: 800,
          lineHeight: 1.15,
          color: plan.mode === "editorial_collage" ? "#141519" : "#FFFFFF",
          textShadow: plan.mode === "editorial_collage" ? "none" : "0 4px 16px rgba(0,0,0,0.8)",
        }}
      >
        {captionWords}
      </div>
    </AbsoluteFill>
  );
};
