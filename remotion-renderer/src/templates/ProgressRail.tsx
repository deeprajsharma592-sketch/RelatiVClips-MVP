import React from "react";
import type { EditMotionCue } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import { cueAccent, cueTiming, enterProgress, exitAlpha, textFontCss, withAlpha } from "./tokens";
import { clamp, slotText } from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallProgressRail } from "./nightfall/NightfallCompactOverlays";

interface ParsedProgress {
  ratio: number;
  steps: number | null;
  current: number | null;
}

function parseProgress(label: string): ParsedProgress {
  const of = /(\d+)\s*(?:of|\/|out of)\s*(\d+)/i.exec(label);
  if (of) {
    const current = Math.max(0, Number(of[1]));
    const steps = Math.max(1, Number(of[2]));
    return { ratio: clamp(current / steps, 0, 1), steps, current };
  }
  const pct = /(\d+(?:\.\d+)?)\s*(?:%|percent)/i.exec(label);
  if (pct) {
    return { ratio: clamp(Number(pct[1]) / 100, 0, 1), steps: null, current: null };
  }
  return { ratio: 1, steps: null, current: null };
}

/**
 * `progress_rail` — top-lane chapter/step progress rail. Parses literal
 * "step 3 of 5" or "42%" labels; renders tick nodes or a continuous accent
 * fill without inventing numbers.
 */
export const ProgressRail: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
}> = ({ cue, design, t }) => {
  if (isNightfallDesign(design)) {
    return <NightfallProgressRail cue={cue} design={design} t={t} />;
  }
  const slots = cue.slots || {};
  const label = slotText(slots, ["label", "title", "text", "step", "value"]);
  if (!label) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.surface;

  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const parsed = parseProgress(label);
  const fill = enterProgress(t, cue.t0 + 0.06, timing.slowS, timing.ease) * parsed.ratio;
  const labelEnter = enterProgress(t, cue.t0 + 0.04, timing.fastS, timing.ease);

  return (
    <div
      data-motion-template="progress_rail"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        right: design.layout.margin_x,
        top: Math.max(72, design.layout.safe_top - 12),
        zIndex: 25,
        pointerEvents: "none",
        opacity: alpha,
        transform: `translate3d(0, ${((1 - enter) * -22 + (1 - exit) * -12).toFixed(2)}px, 0)`,
      }}
    >
      <div
        style={{
          boxSizing: "border-box",
          width: "100%",
          display: "flex",
          alignItems: "center",
          gap: 18,
          padding: "13px 20px 13px 24px",
          borderRadius: 999,
          background: withAlpha(ink, 0.82),
          border: "1.5px solid rgba(255, 255, 255, 0.14)",
          boxShadow: "0 16px 36px rgba(0,0,0,0.36)",
        }}
      >
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            flex: "0 0 auto",
            fontFamily: textFontCss(design),
            fontWeight: 800,
            fontSize: Math.round(design.type.overline * 0.96),
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            lineHeight: 1.1,
            color: paper,
            opacity: labelEnter,
            whiteSpace: "nowrap",
          }}
        >
          <span
            style={{
              width: 9,
              height: 9,
              borderRadius: 999,
              background: accent,
              display: "inline-block",
            }}
          />
          {label}
        </span>
        <div
          style={{
            position: "relative",
            flex: 1,
            height: 12,
            minWidth: 80,
          }}
        >
          <div
            style={{
              position: "absolute",
              inset: 0,
              borderRadius: 999,
              background: "rgba(255,255,255,0.16)",
            }}
          />
          <div
            style={{
              position: "absolute",
              inset: 0,
              borderRadius: 999,
              background: accent,
              transform: `scaleX(${fill.toFixed(4)})`,
              transformOrigin: "0% 50%",
            }}
          />
          {parsed.steps && parsed.steps >= 2 && parsed.steps <= 10 ? (
            <div
              style={{
                position: "absolute",
                inset: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              {Array.from({ length: parsed.steps }).map((_, idx) => {
                const isCurrent = parsed.current !== null && idx === parsed.current - 1;
                const isPast = parsed.current !== null && idx < parsed.current - 1;
                return (
                  <span
                    key={`tick-${idx}`}
                    style={{
                      width: isCurrent ? 18 : 12,
                      height: isCurrent ? 18 : 12,
                      borderRadius: 999,
                      background: isCurrent ? accent : isPast ? accent : withAlpha(paper, 0.34),
                      border: isCurrent ? `3px solid ${ink}` : "none",
                      boxSizing: "border-box",
                      transform: `scale(${isCurrent ? 0.82 + 0.18 * labelEnter : 1})`,
                    }}
                  />
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
