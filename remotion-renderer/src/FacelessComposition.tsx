import {
  PhotoScene,
  SceneChoiceCard,
  SceneOverlayBadge,
  computePhotoCamera,
  stagedPhoto,
  type PhotoChoiceCard,
  type PhotoCrop,
  type PhotoFocus,
  type PhotoOverlay,
  type PhotoStyleMode,
} from "./PhotoScene";
import { EditorialCollage } from "./EditorialCollage";
import React from "react";
import {
  AbsoluteFill,
  Audio,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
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
  asset?: string;
  why?: string;
  crop?: PhotoCrop;
  focus?: PhotoFocus;
  overlay?: PhotoOverlay;
  choice_card?: PhotoChoiceCard;
  is_punch_in?: boolean;
}

export interface FacelessPlan {
  style: "FACELESS";
  mode:
    | "noir_thriller"
    | "cutaway_explainer"
    | "map_explainer"
    | "parallax_story"
    | "3d_explainer"
    | "editorial_collage"
    | "roblox_story";
  language: string;
  typography?: { language?: string; fonts?: string[]; rtl?: boolean };
  palette?: Record<string, string>;
  visual_bible?: Record<string, unknown>;
  keyframes?: Array<Record<string, unknown>>;
  choice_card?: PhotoChoiceCard;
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

export function resolvePhotoStyleMode(
  mode: FacelessPlan["mode"],
): PhotoStyleMode {
  if (mode === "editorial_collage") return "editorial_collage";
  if (mode === "cutaway_explainer" || mode === "3d_explainer") {
    return "cutaway_explainer";
  }
  return "noir_thriller";
}

function defaultPaletteForMode(
  mode: FacelessPlan["mode"],
): Record<string, string> {
  if (mode === "noir_thriller" || mode === "roblox_story" || mode === "parallax_story") {
    return {
      bg: "#0F1524",
      secondary: "#05070D",
      accent: "#E6392F",
      highlight: "#FFE537",
      text: "#FFFFFF",
    };
  }
  if (mode === "cutaway_explainer" || mode === "3d_explainer") {
    return {
      bg: "#1B2A42",
      secondary: "#0B1220",
      accent: "#38BDF8",
      highlight: "#FFE537",
      text: "#FFFFFF",
    };
  }
  return {
    bg: "#0B5CC8",
    secondary: "#062B3A",
    accent: "#E6392F",
    highlight: "#C9F24D",
    text: "#FFFFFF",
  };
}

function activeWordIndex(
  words: Array<{ text: string; start: number; end: number }>,
  t: number,
): number {
  for (let i = 0; i < words.length; i += 1) {
    const word = words[i];
    if (t >= word.start && t < word.end) return i;
  }
  let fallback = -1;
  for (let i = 0; i < words.length; i += 1) {
    if (t >= words[i].start) fallback = i;
  }
  return fallback;
}

export const FacelessComposition: React.FC<
  RelatiVEditProps & { plan: FacelessPlan }
> = ({ plan, brollUrls, sourceSrc, muted = false }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  useMotionFonts(fonts, true);

  const t = frame / Math.max(1, fps);
  const run = activeRun(plan.runs, t);
  const p = clamp((t - run.t0) / Math.max(0.1, run.t1 - run.t0), 0, 1);

  const photo = stagedPhoto(run.asset, brollUrls);
  const index = plan.runs.indexOf(run);
  const isFinalRun = index === plan.runs.length - 1;
  const fallbackPalette = defaultPaletteForMode(plan.mode);
  const palette = {
    ...fallbackPalette,
    ...(plan.palette || {}),
  };
  const rtl = Boolean(plan.typography?.rtl);
  const fontStack = (
    plan.typography?.fonts || ["Inter", "Noto Sans", "sans-serif"]
  ).join(", ");
  const photoStyleMode = resolvePhotoStyleMode(plan.mode);
  const cameraMove = run.is_punch_in ? "punch_in" : run.camera_move;
  const runChoiceCard =
    run.choice_card ?? (isFinalRun ? plan.choice_card : undefined);

  // Continuous living camera motion (pure 2D; never static)
  const camera = computePhotoCamera(p, run.crop, run.focus, cameraMove);
  const panX =
    run.camera_move === "pan_track" || run.camera_move === "pan_right"
      ? (p - 0.5) * 44
      : run.camera_move === "pan_left"
        ? (0.5 - p) * 44
        : Math.sin(t * 0.7) * 14;
  const panY =
    run.camera_move === "crane_pull" || run.camera_move === "drift_up"
      ? -p * 30
      : Math.cos(t * 0.5) * 10;

  const runWords = plan.words.slice(run.first, run.last + 1);
  const captionText = runWords.map((w) => w.text).join(" ");
  const currentWordIdx = activeWordIndex(runWords, t);
  const isEditorial = plan.mode === "editorial_collage";
  const showGrid =
    plan.mode === "map_explainer" ||
    plan.mode === "cutaway_explainer" ||
    plan.mode === "3d_explainer";
  const isNoirCard =
    photoStyleMode === "noir_thriller" && plan.mode !== "map_explainer";

  return (
    <AbsoluteFill
      dir={rtl ? "rtl" : "ltr"}
      data-faceless-mode={plan.mode}
      data-faceless-language={plan.language}
      style={{
        width: STAGE_W,
        height: STAGE_H,
        transformOrigin: "top left",
        transform: `scale(${width / STAGE_W}, ${height / STAGE_H})`,
        backgroundColor: palette.bg,
        color: palette.text,
        fontFamily: fontStack,
        overflow: "hidden",
      }}
    >
      {sourceSrc && <Audio src={sourceSrc} muted={muted} />}

      {photo ? (
        <PhotoScene
          src={photo}
          index={index}
          p={p}
          label={run.hero_label}
          paper={isEditorial}
          styleMode={photoStyleMode}
          crop={run.crop}
          focus={run.focus}
          cameraMove={cameraMove}
          overlay={run.overlay}
          choiceCard={runChoiceCard}
          accentColor={palette.accent}
          highlightColor={palette.highlight}
        />
      ) : isEditorial ? (
        <>
          <EditorialCollage
            run={run}
            p={p}
            text={captionText}
            index={index}
          />
          {run.overlay && (
            <SceneOverlayBadge
              overlay={run.overlay}
              p={p}
              accentColor={palette.accent}
              highlightColor={palette.highlight}
              paper
            />
          )}
          {runChoiceCard && (
            <SceneChoiceCard
              choiceCard={runChoiceCard}
              p={p}
              accentColor={palette.accent}
              highlightColor={palette.highlight}
              paper
            />
          )}
        </>
      ) : (
        <>
          {/* Pure-2D illustrated graphic background */}
          <AbsoluteFill
            data-faceless-card="2d"
            style={{
              background: `radial-gradient(circle at 50% 42%, ${palette.bg} 0%, ${palette.secondary} 100%)`,
              transformOrigin: `${(camera.originX * 100).toFixed(2)}% ${(camera.originY * 100).toFixed(2)}%`,
              transform: `scale(${Math.max(1.02, Math.min(1.18, camera.scale)).toFixed(4)}) translate3d(${panX.toFixed(1)}px, ${panY.toFixed(1)}px, 0)`,
            }}
          >
            {showGrid && (
              <div
                style={{
                  position: "absolute",
                  inset: -80,
                  backgroundImage:
                    "linear-gradient(rgba(255,255,255,0.08) 1.5px, transparent 1.5px), linear-gradient(90deg, rgba(255,255,255,0.08) 1.5px, transparent 1.5px)",
                  backgroundSize: "54px 54px",
                }}
              />
            )}
            {isNoirCard && (
              <div
                style={{
                  position: "absolute",
                  inset: -120,
                  backgroundImage:
                    "repeating-linear-gradient(-28deg, rgba(255,255,255,0.03) 0px, rgba(255,255,255,0.03) 2px, transparent 2px, transparent 26px)",
                }}
              />
            )}
          </AbsoluteFill>

          {/* Subtle vignette + grain */}
          <AbsoluteFill
            style={{
              background: isNoirCard
                ? "radial-gradient(ellipse at 50% 42%, transparent 36%, rgba(3,4,9,0.72) 100%)"
                : "radial-gradient(ellipse at 50% 44%, transparent 48%, rgba(4,10,22,0.52) 100%)",
            }}
          />
          <AbsoluteFill
            style={{
              backgroundImage:
                'url("' +
                staticFile("assets/motion/textures/grain_noise_256.png") +
                '")',
              opacity: isNoirCard ? 0.24 : 0.16,
              mixBlendMode: "overlay",
            }}
          />

          {/* Pure-2D Midground Focal Card */}
          <div
            style={{
              position: "absolute",
              left: 88,
              right: 88,
              top: runChoiceCard ? 260 : 380,
              height: runChoiceCard ? 580 : 760,
              borderRadius: isNoirCard ? 18 : 28,
              border: `3px solid ${isNoirCard ? "rgba(255,255,255,0.18)" : "rgba(255,255,255,0.22)"}`,
              background: isNoirCard
                ? "linear-gradient(160deg, rgba(16,22,36,0.78) 0%, rgba(6,8,14,0.88) 100%)"
                : "rgba(8, 14, 28, 0.42)",
              boxShadow: "0 24px 70px rgba(0,0,0,0.38)",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              padding: 48,
              transform: `translate3d(${(panX * 0.4).toFixed(1)}px, ${(panY * 0.4).toFixed(1)}px, 0)`,
            }}
          >
            <div
              aria-hidden
              style={{
                width: 110,
                height: 8,
                marginBottom: 28,
                backgroundColor: palette.accent,
                transform: `scaleX(${clamp(p * 4, 0, 1)})`,
              }}
            />

            <div
              data-riv-title=""
              style={{
                fontSize: runChoiceCard ? 72 : 84,
                fontWeight: 900,
                lineHeight: 1.04,
                textAlign: "center",
                color: palette.text,
                borderRadius: 12,
                transform: `scale(${(0.95 + 0.05 * clamp(p * 3, 0, 1)).toFixed(4)})`,
              }}
            >
              {run.hero_label}
            </div>
          </div>

          {run.overlay && (
            <SceneOverlayBadge
              overlay={run.overlay}
              p={p}
              accentColor={palette.accent}
              highlightColor={palette.highlight}
            />
          )}

          {runChoiceCard && (
            <SceneChoiceCard
              choiceCard={runChoiceCard}
              p={p}
              accentColor={palette.accent}
              highlightColor={palette.highlight}
            />
          )}
        </>
      )}

      {/* Lower-center safe-zone captions with active-word highlight (RTL-safe) */}
      <div
        dir={rtl ? "rtl" : "ltr"}
        data-faceless-captions=""
        style={{
          position: "absolute",
          left: 86,
          right: 86,
          top: 1330,
          textAlign: "center",
          fontSize: 54,
          fontWeight: 800,
          lineHeight: 1.24,
          color: isEditorial ? "#141519" : "#FFFFFF",
          textShadow: isEditorial ? "none" : "0 4px 16px rgba(0,0,0,0.85)",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          columnGap: 14,
          rowGap: 8,
        }}
      >
        {runWords.map((word, wordIdx) => {
          const isActive = wordIdx === currentWordIdx;
          if (isEditorial) {
            return (
              <span
                key={`${run.first + wordIdx}-${word.start}`}
                data-active-word={isActive ? "true" : undefined}
                style={{
                  display: "inline-block",
                  padding: isActive ? "2px 12px" : "2px 0",
                  borderRadius: 8,
                  backgroundColor: isActive ? "#FFE537" : "transparent",
                  color: isActive ? "#2546D8" : "#141519",
                  boxShadow: isActive ? "0 4px 0 #141519" : "none",
                  transform: isActive ? "scale(1.05)" : "scale(1)",
                }}
              >
                {word.text}
              </span>
            );
          }

          return (
            <span
              key={`${run.first + wordIdx}-${word.start}`}
              data-active-word={isActive ? "true" : undefined}
              style={{
                display: "inline-block",
                padding: isActive ? "2px 12px" : "2px 0",
                borderRadius: 10,
                backgroundColor: isActive
                  ? "rgba(8, 12, 22, 0.72)"
                  : "transparent",
                color: isActive ? palette.highlight : "#FFFFFF",
                borderBottom: isActive
                  ? `5px solid ${palette.highlight}`
                  : "5px solid transparent",
                transform: isActive ? "scale(1.06)" : "scale(1)",
              }}
            >
              {word.text}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
