import React from "react";
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Video,
  useCurrentFrame,
  useRemotionEnvironment,
  useVideoConfig,
} from "remotion";
import { STAGE_H, STAGE_W, clamp } from "./edit-math";
import { resolveMotionDesign, useMotionFonts } from "./templates";
import type { RelatiVEditProps } from "./types";

export interface TH3Beat {
  at: number;
  t: number;
  kind: string;
  key: string;
  action: string;
  labels: string[];
  asset?: string | null;
}

export interface TH3Run {
  first: number;
  last: number;
  t0: number;
  t1: number;
  layout: "aroll" | "bw" | "blue" | "flat_blue" | "flat_white";
  title: string;
  why?: string;
  beats: TH3Beat[];
}

export interface TH3Plan {
  style: "TH3";
  title: string;
  runs: TH3Run[];
  words?: Array<{ text: string; start: number; end: number }>;
}

const fonts = resolveMotionDesign(undefined);

function activeRun(runs: TH3Run[], t: number): TH3Run {
  for (const r of runs) {
    if (t >= r.t0 && t < r.t1) return r;
  }
  return runs[runs.length - 1];
}

export const TH3Composition: React.FC<RelatiVEditProps & { plan: TH3Plan }> = ({
  plan,
  sourceSrc,
  muted = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const env = useRemotionEnvironment();
  const MediaVideo = env.isRendering ? OffthreadVideo : Video;
  useMotionFonts(fonts, true);

  const t = frame / Math.max(1, fps);
  const run = activeRun(plan.runs, t);
  const p = clamp((t - run.t0) / Math.max(0.1, run.t1 - run.t0), 0, 1);
  const layout = run.layout;
  const isSpeaker = layout === "aroll" || layout === "bw";

  // The last revealed beat in each channel stays until replaced or cleared.
  const visible = run.beats.filter((beat) => beat.t <= t && beat.action !== "hold").reverse();
  const latest = (match: (beat: TH3Beat) => boolean) => {
    const beat = visible.find(match);
    return beat?.action === "clear" ? undefined : beat;
  };
  const captionBeat = latest((b) => b.kind === "captions" || b.kind === "kinetic_word");
  const uiBeat = latest(
    (b) => b.kind === "ui_popup" || b.kind === "step_diamonds" || b.kind === "chapter_lockup" || b.kind === "counter_ring",
  );

  return (
    <AbsoluteFill
      data-th3-layout={layout}
      style={{
        width: STAGE_W,
        height: STAGE_H,
        transformOrigin: "top left",
        transform: `scale(${width / STAGE_W}, ${height / STAGE_H})`,
        backgroundColor: layout === "flat_white" ? "#FFFFFF" : layout === "flat_blue" ? "#2A78C8" : "#0C2955",
        fontFamily: "Inter, system-ui, sans-serif",
        overflow: "hidden",
      }}
    >
      {sourceSrc && !isSpeaker && <Audio src={sourceSrc} muted={muted} />}

      {isSpeaker && sourceSrc && (
        <AbsoluteFill style={{ filter: layout === "bw" ? "grayscale(1) contrast(1.2)" : "none" }}>
          <MediaVideo
            src={sourceSrc}
            muted={muted}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              objectPosition: "50% 30%",
              transform: layout === "bw" ? `scale(${(1.04 + 0.05 * p).toFixed(4)})` : undefined,
            }}
          />
          {/* Lower-third darken + blur scrim */}
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: 0,
              height: 640,
              background: "linear-gradient(180deg, rgba(8,10,14,0) 0%, rgba(8,10,14,0.72) 48%, rgba(8,10,14,0.88) 100%)",
            }}
          />
        </AbsoluteFill>
      )}

      {/* Blueprint blue full-screen scene */}
      {layout === "blue" && (
        <AbsoluteFill
          style={{
            background: "linear-gradient(160deg, #1B5299 0%, #0C2955 100%)",
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.06) 1px, transparent 1px)",
            backgroundSize: "64px 64px",
          }}
        >
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: "radial-gradient(circle at 25% 20%, rgba(96,165,250,0.22) 0%, transparent 55%)",
            }}
          />
          <div
            style={{
              position: "absolute",
              left: 96,
              right: 96,
              top: 760,
              textAlign: "center",
              color: "#FFFFFF",
            }}
          >
            <div style={{ fontSize: 40, opacity: 0.78, marginBottom: 14, fontWeight: 500 }}>
              {plan.title}
            </div>
            <div data-riv-title="" style={{ fontSize: 88, fontWeight: 800, letterSpacing: "-0.03em", lineHeight: 1.02 }}>
              {run.title}
            </div>
          </div>
        </AbsoluteFill>
      )}

      {/* Flat kinetic words */}
      {(layout === "flat_blue" || layout === "flat_white") && (
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", padding: 80 }}>
          <div data-riv-title=""
            style={{
              fontFamily: layout === "flat_white" ? "Playfair Display, Georgia, serif" : "Inter, sans-serif",
              fontStyle: layout === "flat_white" ? "italic" : "normal",
              fontWeight: 800,
              fontSize: 112,
              lineHeight: 0.98,
              textAlign: "center",
              color: layout === "flat_white" ? "#2A78C8" : "#FFFFFF",
              transform: `scale(${(0.92 + 0.08 * clamp(p * 3, 0, 1)).toFixed(4)})`,
            }}
          >
            {(captionBeat?.labels || [run.title]).join(" ")}
          </div>
        </AbsoluteFill>
      )}

      {/* Blue diamond listicle / glass popup when present on A-roll */}
      {isSpeaker && uiBeat && (
        <div
          style={{
            position: "absolute",
            left: 96,
            right: 96,
            top: 220,
            padding: "24px 32px",
            borderRadius: 22,
            background: "rgba(18, 24, 38, 0.78)",
            border: "1px solid rgba(147, 197, 253, 0.35)",
            color: "#FFFFFF",
            display: "flex",
            alignItems: "center",
            gap: 20,
          }}
        >
          <div
            style={{
              width: 44,
              height: 44,
              borderRadius: 10,
              background: "linear-gradient(135deg, #3B82F6 0%, #6366F1 100%)",
              transform: "rotate(45deg)",
              flexShrink: 0,
            }}
          />
          <div style={{ fontSize: 36, fontWeight: 700 }}>{(uiBeat.labels || [run.title]).join(" · ")}</div>
        </div>
      )}

      {/* Two-font A-roll captions */}
      {isSpeaker && (
        <div
          style={{
            position: "absolute",
            left: 96,
            right: 96,
            top: 1320,
            textAlign: "center",
            color: "#FFFFFF",
          }}
        >
          <div style={{ fontSize: 44, fontWeight: 600, opacity: 0.9 }}>{run.title}</div>
          {captionBeat?.labels?.length ? (
            <div data-riv-title=""
              style={{
                fontFamily: "Playfair Display, Georgia, serif",
                fontStyle: "italic",
                fontSize: 78,
                fontWeight: 600,
                lineHeight: 1.0,
                marginTop: 6,
              }}
            >
              {captionBeat.labels.join(" ")}
            </div>
          ) : null}
        </div>
      )}
    </AbsoluteFill>
  );
};
