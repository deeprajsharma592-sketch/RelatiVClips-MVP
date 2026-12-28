import React from "react";
import type { EditCaption } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import {
  displayFontCss,
  easeFunction,
  enterProgress,
  exitAlpha,
  isNightfallDesign,
  textFontCss,
  withAlpha,
} from "./tokens";
import { clamp, safeNumber } from "./motion-math";
import { activeCaptionChunk, splitCaptionChunks } from "./caption-math";

/**
 * `caption_kinetic` v4 — refined continuous caption lane.
 *
 * Nightfall defaults: Inter ExtraBold 58px, 2–3 words per chunk (max 2 lines),
 * centered at caption y_pct (82%), compact dark translucent rounded plate that
 * hugs its words (never a forced full-width bar), active word accent pop 1.05,
 * muted upcoming words, smooth enter/exit and continuous coverage from first
 * word to last. Respects the captions layer toggle (`show`).
 */

function captionBounds(caption: EditCaption): { start: number; end: number } {
  const words = Array.isArray(caption.words) ? caption.words : [];
  const first = words.length ? safeNumber(words[0].t0, caption.t0) : caption.t0;
  const last = words.length ? safeNumber(words[words.length - 1].t1, caption.t1) : caption.t1;
  const start = Math.min(safeNumber(caption.t0, first), first);
  const end = Math.max(safeNumber(caption.t1, last), last);
  return { start, end: Math.max(end, start + 0.05) };
}

export const CaptionKinetic: React.FC<{
  captions: EditCaption[];
  design: ResolvedMotionDesign;
  t: number;
  show: boolean;
}> = ({ captions, design, t, show }) => {
  if (!show) return null;
  const active = (captions || [])
    .filter((caption) => {
      if (!caption || !Array.isArray(caption.words) || caption.words.length === 0) return false;
      const { start, end } = captionBounds(caption);
      return t >= start - 0.001 && t < end + 0.001;
    })
    .sort((a, b) => captionBounds(a).start - captionBounds(b).start);
  if (active.length === 0) return null;

  // One plate at a time: the most recently started caption group owns the lane.
  const caption = active[active.length - 1];
  const { start, end } = captionBounds(caption);
  const maxWords = clamp(Math.round(design.caption.max_words || 3), 1, 6);
  const chunks = splitCaptionChunks(caption.words, maxWords, start, end);
  if (chunks.length === 0) return null;
  const chunk = activeCaptionChunk(chunks, t) || chunks[0];
  const span = Math.max(0.05, chunk.end - chunk.start);

  const isNightfall = isNightfallDesign(design);
  const outEase = easeFunction(design, "outExpo");
  const exitEase = easeFunction(design, "inCubic");
  const enterS = Math.min(0.2, Math.max(0.1, design.motion.base_ms / 1000 * 0.7));
  const exitS = Math.min(
    Math.max(0.08, design.motion.exit_ms / 1000),
    Math.max(0.05, span * 0.34),
  );
  const enter = enterProgress(t, chunk.start, enterS, outEase);
  const exit = exitAlpha(t, chunk.end, exitS, exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const yPct = clamp(
    safeNumber(caption.y_pct, design.caption.y_pct ?? design.layout.caption_center_y_pct),
    20,
    92,
  );
  const accent = design.caption.accent || design.colors.accent;
  const ink = design.colors.ink || "#F4F6FF";
  const onLightPaper = !isNightfall;
  const plateOn = design.caption.plate !== false;
  const baseColor = onLightPaper ? design.colors.surface : ink;
  const emphasisSet = new Set<number>(
    Array.isArray(caption.emphasis) ? caption.emphasis.map((value) => Number(value)) : [],
  );

  const fontSize = design.caption.font_size || design.type.caption || 58;
  const maxPlateWidth = Math.min(design.layout.width - design.layout.margin_x * 2, isNightfall ? 860 : design.layout.width - design.layout.margin_x * 2);
  const translateY = (1 - enter) * 16 + (1 - exit) * -8;
  const plateScale = 0.965 + 0.035 * enter - (1 - exit) * 0.01;

  const fontFamily = isNightfall ? displayFontCss(design) : textFontCss(design);
  const fontWeight = isNightfall ? 400 : 800;

  return (
    <div
      data-motion-template="caption_kinetic"
      data-nightfall={isNightfall ? "true" : "false"}
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        right: design.layout.margin_x,
        top: `${yPct}%`,
        transform: "translateY(-50%)",
        zIndex: 30,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <div
        data-caption-plate
        style={{
          display: "inline-flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "baseline",
          gap: "4px 14px",
          maxWidth: maxPlateWidth,
          padding: plateOn ? "16px 28px 18px" : "6px 10px",
          borderRadius: plateOn ? 24 : 0,
          background: plateOn
            ? "linear-gradient(180deg, rgba(7, 11, 26, 0.82) 0%, rgba(10, 16, 36, 0.74) 100%)"
            : "transparent",
          border: plateOn ? "1px solid rgba(255, 255, 255, 0.11)" : "none",
          boxShadow: plateOn
            ? "0 22px 50px rgba(0, 0, 0, 0.46), inset 0 1px 0 rgba(255, 255, 255, 0.08)"
            : undefined,
          backdropFilter: plateOn ? "blur(14px) saturate(1.2)" : undefined,
          WebkitBackdropFilter: plateOn ? "blur(14px) saturate(1.2)" : undefined,
          boxSizing: "border-box",
          textAlign: "center",
          opacity: alpha,
          transform: `translate3d(0, ${translateY.toFixed(2)}px, 0) scale(${plateScale.toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {chunk.words.map((word, localIdx) => {
          const origIdx = chunk.indices[localIdx] ?? localIdx;
          const wStart = safeNumber(word.t0, chunk.start);
          const wEnd = Math.max(wStart + 0.02, safeNumber(word.t1, wStart + 0.15));
          const popIn = enterProgress(t, wStart - 0.02, 0.09, outEase);
          const popOut = 1 - enterProgress(t, wEnd - 0.01, 0.08, outEase);
          const pulse = clamp(popIn * popOut, 0, 1);
          const isActive = t >= wStart - 0.02 && t <= wEnd + 0.05;
          const isEmphasis = emphasisSet.has(origIdx);
          const isFuture = t < wStart - 0.02;
          const highlight = isActive || isEmphasis;
          const wordColor = highlight
            ? accent
            : isFuture
              ? withAlpha(baseColor, isNightfall ? 0.5 : 0.55)
              : withAlpha(baseColor, isNightfall ? 0.88 : 0.95);
          const wordScale = 1 + 0.05 * pulse + (isEmphasis && !isActive ? 0.015 : 0);
          return (
            <span
              key={`kw-${origIdx}-${word.w}`}
              style={{
                display: "inline-block",
                fontFamily,
                fontWeight,
                fontSize,
                lineHeight: 1.08,
                letterSpacing: isNightfall ? "-0.03em" : "-0.022em",
                color: wordColor,
                textShadow: highlight
                  ? `0 4px 18px ${withAlpha(accent, 0.28)}`
                  : "0 3px 12px rgba(0,0,0,0.35)",
                transform: `scale(${wordScale.toFixed(4)})`,
                transformOrigin: "50% 62%",
                whiteSpace: "pre",
              }}
            >
              {word.w}
            </span>
          );
        })}
      </div>
    </div>
  );
};
