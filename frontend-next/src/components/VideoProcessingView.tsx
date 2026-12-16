"use client";

import React, { useState } from "react";
import { motion } from "framer-motion";
import { Clock, Video } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import { formatEstimatedDuration } from "@/lib/timeEstimate";

interface VideoProcessingViewProps {
  thumbnailUrl?: string | null;
  progress?: number;
  videoTitle?: string | null;
  estimatedRemainingSeconds?: number | null;
  estimatedTotalSeconds?: number | null;
  elapsedSeconds?: number;
  clipsRequested?: number | null;
  clipsReady?: number;
  stepName?: string | null;
}

const TOTAL_CROSSES = 28;

function resolveThumbnailSrc(value?: string | null): string | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  const path = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  return path.startsWith("/api/proxy/") ? path : apiPath(path);
}

export default function VideoProcessingView({
  thumbnailUrl,
  progress = 25,
  videoTitle,
  estimatedRemainingSeconds,
  estimatedTotalSeconds,
  elapsedSeconds = 0,
  clipsRequested,
  clipsReady = 0,
  stepName,
}: VideoProcessingViewProps) {
  const resolvedInput = resolveThumbnailSrc(thumbnailUrl);
  // Fallback image handler (YouTube maxresdefault fallback to hqdefault)
  const [fallbackState, setFallbackState] = useState<{ src: string; mode: "hq" | "none" } | null>(null);
  const imgSrc =
    !resolvedInput
      ? null
      : fallbackState?.src === resolvedInput
      ? fallbackState.mode === "hq"
        ? resolvedInput.replace("maxresdefault.jpg", "hqdefault.jpg")
        : null
      : resolvedInput;

  const handleImageError = () => {
    if (!resolvedInput) return;
    if (imgSrc?.includes("maxresdefault.jpg")) {
      setFallbackState({ src: resolvedInput, mode: "hq" });
      return;
    }
    setFallbackState({ src: resolvedInput, mode: "none" });
  };

  // Cross lines count calculation (strictly non-percentage)
  // Increases smoothly based on progress or elapsed seconds
  const simulatedRatio = Math.min(0.96, Math.max(0.08, (progress || 15) / 100));
  const activeCrosses = Math.min(
    TOTAL_CROSSES,
    Math.max(2, Math.floor(simulatedRatio * TOTAL_CROSSES))
  );

  const hasRemaining = typeof estimatedRemainingSeconds === "number" && estimatedRemainingSeconds > 0;
  const hasTotal = typeof estimatedTotalSeconds === "number" && estimatedTotalSeconds > 0;
  const estimate = hasRemaining ? estimatedRemainingSeconds : estimatedTotalSeconds;
  const clipLabel =
    typeof clipsRequested === "number" && clipsRequested > 0
      ? `${clipsReady}/${clipsRequested} ${clipsRequested === 1 ? "clip" : "clips"}`
      : null;

  return (
    <div className="w-full pb-6 sm:pb-9 font-sans select-none">
      <p role="status" className="mb-2 text-sm font-medium text-[#141519]">
        {clipsReady > 0
          ? clipsReady === 1 ? "First clip ready to preview" : `${clipsReady} clips ready to preview`
          : "Estimated processing time · Free 2–4 min · Premium 5–12 min. Longer videos can take more time."}
      </p>
      {typeof estimate === "number" && estimate > 0 && (
        <div
          data-testid="processing-time-estimate"
          className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-[#2546D8] tabular-nums sm:mb-5"
        >
          <span className="inline-flex items-center gap-2 text-[15px] font-semibold sm:text-lg">
            <Clock className="size-4 shrink-0 sm:size-5" aria-hidden="true" />
            <span>
              Est. {formatEstimatedDuration(estimate)}
              {hasRemaining && " left"}
            </span>
          </span>
          <span className="text-xs font-medium sm:text-sm">
            {[hasTotal && hasRemaining && elapsedSeconds > 0 && `${formatEstimatedDuration(elapsedSeconds)} elapsed`, clipLabel]
              .filter(Boolean).join(" · ")}
          </span>
        </div>
      )}
      {/* ── Centerpiece: Submitted Video Thumbnail in 16:9 Frame ── */}
      <div className="relative aspect-video w-full max-w-2xl mx-auto rounded-2xl overflow-hidden border border-[#141519]/15 bg-[#0B0C10] shadow-[0_18px_48px_rgba(20,21,25,0.22)] group">
        {/* Background Image / Slate */}
        {imgSrc ? (
          <img
            src={imgSrc}
            alt={videoTitle || "Submitted video thumbnail"}
            onError={handleImageError}
            className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-102"
          />
        ) : (
          <div className="w-full h-full bg-gradient-to-br from-zinc-950 via-[#0B0C10] to-black flex items-center justify-center">
            {/* Subtle Studio Grid lines */}
            <div className="absolute inset-0 bg-[radial-gradient(#27272a_1px,transparent_1px)] [background-size:20px_20px] opacity-40 pointer-events-none" />
            <div className="flex flex-col items-center gap-2 text-zinc-500 z-10">
              <div className="w-12 h-12 rounded-xl bg-white/5 border border-white/10 flex items-center justify-center">
                <Video className="w-5 h-5 text-zinc-400" />
              </div>
              <span className="text-[11px] font-mono tracking-wider uppercase text-zinc-400">
                Analyzing Video Stream
              </span>
            </div>
          </div>
        )}

        {/* Cinematic dark vignette for text and HUD readability */}
        <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/20 to-black/60 pointer-events-none" />

        {/* ── Processing step inside thumbnail ── */}
        <div className="absolute top-3.5 left-3.5 right-3.5 z-30 pointer-events-none flex items-center">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-black/80 backdrop-blur-md border border-white/15 text-white shadow-lg max-w-full">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
            <span className="text-[10px] sm:text-[11px] font-mono tracking-wider text-zinc-200 font-medium uppercase truncate">
              {stepName || "Processing"}
            </span>
          </div>
        </div>

        {/* Viewfinder Technical Corner Brackets */}
        <div className="absolute inset-3 pointer-events-none z-20 opacity-40">
          <div className="absolute top-0 left-0 w-3 h-3 border-t-2 border-l-2 border-white/80" />
          <div className="absolute top-0 right-0 w-3 h-3 border-t-2 border-r-2 border-white/80" />
          <div className="absolute bottom-0 left-0 w-3 h-3 border-b-2 border-l-2 border-white/80" />
          <div className="absolute bottom-0 right-0 w-3 h-3 border-b-2 border-r-2 border-white/80" />
        </div>

        {/* Rule-of-Thirds Crosshairs across the Thumbnail */}
        <div className="absolute inset-0 pointer-events-none z-20 flex items-center justify-center opacity-30">
          <div className="relative w-2/3 h-2/3">
            <span className="absolute top-0 left-0 -translate-x-1/2 -translate-y-1/2 text-white/50 text-[10px] font-mono">
              +
            </span>
            <span className="absolute top-0 right-0 translate-x-1/2 -translate-y-1/2 text-white/50 text-[10px] font-mono">
              +
            </span>
            <span className="absolute bottom-0 left-0 -translate-x-1/2 translate-y-1/2 text-white/50 text-[10px] font-mono">
              +
            </span>
            <span className="absolute bottom-0 right-0 translate-x-1/2 translate-y-1/2 text-white/50 text-[10px] font-mono">
              +
            </span>
            <span className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 text-emerald-400/70 text-xs font-mono">
              +
            </span>
          </div>
        </div>

        {/* Smooth Laser Scan Sweep across the Frame */}
        <motion.div
          className="absolute inset-y-0 w-24 bg-gradient-to-r from-transparent via-emerald-400/15 to-transparent pointer-events-none z-20"
          animate={{ x: ["-100%", "650%"] }}
          transition={{ duration: 3.2, repeat: Infinity, ease: "linear" }}
        />

        {/* ── CROSS LAYOUT: SMALL CROSS LINES INCREASING WITH TIME ── */}
        <div className="absolute bottom-3 left-3 right-3 z-30 pointer-events-none">
          <div className="p-2 sm:p-2.5 rounded-xl bg-black/80 backdrop-blur-md border border-white/10 shadow-xl">
            {/* Array of Small Cross Lines (+) filling up over time */}
            <div className="flex items-center justify-between gap-1 w-full overflow-hidden px-1">
              {Array.from({ length: TOTAL_CROSSES }).map((_, i) => {
                const isActive = i < activeCrosses;
                const isLeading = i === activeCrosses - 1;

                return (
                  <span
                    key={i}
                    className={`font-mono text-[11px] sm:text-xs select-none transition-all duration-300 ${
                      isActive
                        ? isLeading
                          ? "text-white font-extrabold scale-125 animate-pulse drop-shadow-[0_0_10px_rgba(255,255,255,1)]"
                          : "text-emerald-400 font-bold drop-shadow-[0_0_6px_rgba(52,211,153,0.7)]"
                        : "text-white/20 font-normal"
                    }`}
                  >
                    +
                  </span>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
