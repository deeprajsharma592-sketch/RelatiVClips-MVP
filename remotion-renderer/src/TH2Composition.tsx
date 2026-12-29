import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  OffthreadVideo,
  Video,
  useCurrentFrame,
  useRemotionEnvironment,
  useVideoConfig,
} from "remotion";
import { STAGE_H, STAGE_W, clamp } from "./edit-math";
import { resolveMotionDesign, useMotionFonts } from "./templates";
import type { RelatiVEditProps } from "./types";

export interface TH2Run {
  first: number;
  last: number;
  t0: number;
  t1: number;
  layout:
    | "aroll"
    | "cobalt_plate"
    | "cobalt_card"
    | "cobalt_line"
    | "bw_broll"
    | "warm_broll"
    | "painting"
    | "dark_grid_graph"
    | "quote_card"
    | "podcast_split";
  hero_word: string;
  support_words: string;
  asset?: string | null;
  why?: string;
}

export interface TH2Plan {
  style: "TH2";
  palette?: Record<string, string>;
  typography?: Record<string, unknown>;
  runs: TH2Run[];
  words?: Array<{ text: string; start: number; end: number }>;
}

const fonts = resolveMotionDesign(undefined);

function activeRun(runs: TH2Run[], t: number): TH2Run {
  for (const run of runs) {
    if (t >= run.t0 && t < run.t1) return run;
  }
  return runs[runs.length - 1];
}

export const TH2Composition: React.FC<RelatiVEditProps & { plan: TH2Plan }> = ({
  plan,
  sourceSrc,
  posterSrc,
  brollUrls,
  muted = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const env = useRemotionEnvironment();
  const MediaVideo = env.isRendering ? OffthreadVideo : Video;
  useMotionFonts(fonts, true);

  const t = frame / Math.max(1, fps);
  const run = activeRun(plan.runs, t);
  const span = Math.max(0.1, run.t1 - run.t0);
  const p = clamp((t - run.t0) / span, 0, 1);

  const layout = run.layout;
  const isCobalt =
    layout === "cobalt_plate" ||
    layout === "cobalt_card" ||
    layout === "cobalt_line" ||
    layout === "quote_card";
  const isGraph = layout === "dark_grid_graph";
  const isVideo =
    layout === "aroll" ||
    layout === "bw_broll" ||
    layout === "warm_broll" ||
    layout === "painting" ||
    layout === "podcast_split";

  // Only play staged assets. Never interpret a model-supplied ID as a URL.
  const cutaway = run.asset && brollUrls && Object.hasOwn(brollUrls, run.asset) &&
    ["bw_broll", "warm_broll", "painting"].includes(layout)
    ? brollUrls[run.asset] : undefined;
  const videoFilter =
    layout === "bw_broll"
      ? "grayscale(1) contrast(1.22) brightness(0.92)"
      : layout === "warm_broll" || layout === "painting"
        ? "sepia(0.28) saturate(1.18) contrast(1.06)"
        : "none";

  return (
    <AbsoluteFill
      data-th2-layout={layout}
      style={{
        width: STAGE_W,
        height: STAGE_H,
        transformOrigin: "top left",
        transform: `scale(${width / STAGE_W}, ${height / STAGE_H})`,
        backgroundColor: "#00229A",
        fontFamily: "Inter, system-ui, sans-serif",
        overflow: "hidden",
      }}
    >
      {/* Always keep source audio synced cleanly when not muted */}
      {sourceSrc && (!isVideo || cutaway) && <Audio src={sourceSrc} muted={muted} />}

      {/* Video / A-roll / Treated B-roll layer */}
      {isVideo && (sourceSrc || cutaway) && (
        <AbsoluteFill style={{ filter: videoFilter }}>
          {cutaway ? (
            <Sequence from={Math.round(run.t0 * fps)}>
              {/\.(image|png|jpe?g|webp|avif)(?:$|[?#])/i.test(cutaway)
                ? <Img src={cutaway} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                : <MediaVideo src={cutaway} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />}
            </Sequence>
          ) : layout === "podcast_split" ? (
            <>
              <div style={{ position: "absolute", inset: "0 0 652px", overflow: "hidden" }}>
                <MediaVideo
                  src={sourceSrc}
                  muted={muted}
                  style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: "50% 25%" }}
                />
              </div>
              <div
                style={{
                  position: "absolute",
                  inset: "1268px 0 0",
                  overflow: "hidden",
                  borderTop: "3px solid rgba(255,255,255,0.22)",
                }}
              >
                <MediaVideo
                  src={sourceSrc}
                  muted
                  style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: "50% 60%" }}
                />
              </div>
            </>
          ) : (
            <MediaVideo
              src={sourceSrc}
              muted={muted}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                objectPosition: "50% 30%",
                transform: layout === "warm_broll" || layout === "painting" ? `scale(${(1 + 0.05 * p).toFixed(4)})` : undefined,
              }}
            />
          )}
          <AbsoluteFill
            style={{
              background:
                "radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 45%, rgba(8,10,14,0.68) 100%)",
              pointerEvents: "none",
            }}
          />
        </AbsoluteFill>
      )}

      {!sourceSrc && !cutaway && posterSrc && isVideo && (
        <Img src={posterSrc} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
      )}

      {/* Electric Cobalt Paper Plate (#004BF2 -> #00229A radial vignette) */}
      {isCobalt && (
        <AbsoluteFill
          style={{
            background: "radial-gradient(circle at 50% 46%, #004BF2 0%, #003BEE 55%, #00229A 100%)",
          }}
        >
          {layout === "cobalt_line" && (
            <svg width={STAGE_W} height={STAGE_H} style={{ position: "absolute", inset: 0 }}>
              <line
                x1={110}
                y1={960}
                x2={110 + 860 * clamp(p * 1.4, 0, 1)}
                y2={960}
                stroke="#EDECF0"
                strokeWidth={5}
                strokeLinecap="round"
              />
              <circle cx={110 + 860 * clamp(p * 1.4, 0, 1)} cy={960} r={11} fill="#FFFFFF" />
            </svg>
          )}
          {layout === "cobalt_card" && (
            <div
              style={{
                position: "absolute",
                left: 173,
                top: 538,
                width: 734,
                height: 734,
                borderRadius: 18,
                background: "linear-gradient(145deg, #E6E8E8 0%, #D1D1D1 100%)",
                boxShadow: "0 24px 60px rgba(0, 10, 45, 0.45)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <div
                style={{
                  width: 340,
                  height: 340,
                  borderRadius: "50%",
                  border: "4px dashed #010408",
                  opacity: 0.72,
                }}
              />
            </div>
          )}
        </AbsoluteFill>
      )}

      {/* Dark Grid Graph */}
      {isGraph && (
        <AbsoluteFill
          style={{
            backgroundColor: "#0B0F17",
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.08) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
          }}
        >
          <svg width={STAGE_W} height={STAGE_H} style={{ position: "absolute", inset: 0 }}>
            <polyline
              fill="none"
              stroke="#3B82F6"
              strokeWidth={7}
              points="140,1260 360,1140 580,980 820,760 940,660"
              strokeDasharray="1200"
              strokeDashoffset={1200 * (1 - clamp(p * 1.25, 0, 1))}
            />
            <circle
              cx={140 + 800 * clamp(p * 1.25, 0, 1)}
              cy={1260 - 600 * clamp(p * 1.25, 0, 1)}
              r={16}
              fill="#60A5FA"
            />
          </svg>
        </AbsoluteFill>
      )}

      {/* Hierarchical Gap-Filled Captions (Inter + Playfair Display, safe x 8..86%) */}
      <div
        style={{
          position: "absolute",
          left: 86,
          right: 150,
          top:
            layout === "aroll"
              ? 1310
              : layout === "podcast_split"
                ? 1125
                : layout === "cobalt_card"
                  ? 1320
                  : 420,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          textAlign: "center",
          textShadow: "0 4px 18px rgba(0,0,0,0.45)",
        }}
      >
        {run.support_words && (
          <div
            style={{
              fontFamily: "Inter, sans-serif",
              fontWeight: 500,
              fontSize: layout === "aroll" || layout === "podcast_split" ? 42 : 44,
              lineHeight: 1.12,
              letterSpacing: "-0.01em",
              color: "#EDECF0",
              marginBottom: -4,
            }}
          >
            {run.support_words}
          </div>
        )}
        <div data-riv-title=""
          style={{
            fontFamily: "Playfair Display, Georgia, serif",
            fontStyle: layout === "aroll" ? "italic" : "normal",
            fontWeight: 600,
            fontSize: layout === "aroll" || layout === "podcast_split" ? 78 : 112,
            lineHeight: 0.96,
            letterSpacing: "-0.03em",
            color: "#FDFDFD",
          }}
        >
          {layout === "quote_card" ? `“${run.hero_word}”` : run.hero_word}
        </div>
      </div>
    </AbsoluteFill>
  );
};
