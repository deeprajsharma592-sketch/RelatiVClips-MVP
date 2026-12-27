import React from "react";
import type { EditCaption } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import { easeFunction, enterProgress, exitAlpha, textFontCss } from "./tokens";
import { clamp, safeNumber } from "./motion-math";

/**
 * `caption_kinetic` — the upgraded continuous caption lane.
 *
 * Captions are always visible from their first word (no hide-until-spoken
 * word reveal), sit on a dark rounded plate in a fixed lane, show 2–4 bold
 * Inter ExtraBold words, and highlight the active/emphasis word with the
 * accent colour plus a smooth 1.06 pop.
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
  const span = Math.max(0.05, end - start);
  const exitS = Math.min(design.motion.exit_ms / 1000, Math.max(0.04, span * 0.28));
  const enterS = Math.min(0.26, Math.max(0.1, design.motion.base_ms / 1000));
  const outEase = easeFunction(design, "outExpo");
  const exitEase = easeFunction(design, "inCubic");
  const enter = enterProgress(t, start, enterS, outEase);
  const exit = exitAlpha(t, end, exitS, exitEase);
  const alpha = Math.min(enter, exit);
  const yPct = clamp(
    safeNumber(caption.y_pct, design.caption.y_pct ?? design.layout.caption_center_y_pct),
    20,
    92,
  );
  const accent = design.caption.accent || design.colors.accent;
  const plateOn = design.caption.plate !== false;
  const baseColor = design.colors.surface;
  const emphasisSet = new Set<number>(
    Array.isArray(caption.emphasis) ? caption.emphasis.map((value) => Number(value)) : [],
  );

  const translateY = (1 - enter) * 26 + (1 - exit) * -10;
  const scale = 0.955 + 0.045 * enter;

  return (
    <div
      data-motion-template="caption_kinetic"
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
        style={{
          display: "inline-flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "baseline",
          gap: "4px 18px",
          maxWidth: design.layout.width - design.layout.margin_x * 2,
          padding: plateOn ? "22px 34px 24px" : "6px 10px",
          borderRadius: plateOn ? 28 : 0,
          background: plateOn ? "rgba(10, 10, 14, 0.86)" : "transparent",
          border: plateOn ? "1.5px solid rgba(255, 255, 255, 0.14)" : "none",
          boxShadow: plateOn
            ? "0 22px 54px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.08)"
            : undefined,
          boxSizing: "border-box",
          textAlign: "center",
          opacity: alpha,
          transform: `translate3d(0, ${translateY.toFixed(2)}px, 0) scale(${scale.toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {caption.words.map((word, wIdx) => {
          const wStart = safeNumber(word.t0, start);
          const wEnd = Math.max(wStart + 0.02, safeNumber(word.t1, wStart + 0.15));
          const popIn = enterProgress(t, wStart - 0.02, 0.09, outEase);
          const popOut = 1 - enterProgress(t, wEnd - 0.01, 0.08, outEase);
          const pulse = clamp(popIn * popOut, 0, 1);
          const isActive = t >= wStart - 0.02 && t <= wEnd + 0.05;
          const isEmphasis = emphasisSet.has(wIdx);
          const wordScale = 1 + 0.06 * pulse;
          return (
            <span
              key={`kw-${wIdx}-${word.w}`}
              style={{
                display: "inline-block",
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: design.type.caption,
                lineHeight: 1.06,
                letterSpacing: "-0.022em",
                color: isActive || isEmphasis ? accent : baseColor,
                textShadow: "0 3px 12px rgba(0,0,0,0.35)",
                transform: `scale(${wordScale.toFixed(4)})`,
                transformOrigin: "50% 60%",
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
