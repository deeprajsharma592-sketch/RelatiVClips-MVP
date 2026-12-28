import React from "react";
import { graphicMagnifierLayout, resolvedCues } from "./graphics/cues";
export { graphicMagnifierLayout, type GraphicMagnifierLayout } from "./graphics/cues";
import type { EditDocumentInput, EditGraphicCue } from "./types";

/**
 * Catalog overlay cues rendered above the person and below captions.
 *
 * Geometry (box), reveal times and motion timings are code-owned values on each
 * cue. This layer only evaluates the entrance/settle/exit envelopes — it never
 * invents placement or timing.
 */

const clamp01 = (value: number) => Math.max(0, Math.min(1, value));



const easeOutCubic = (p: number) => 1 - Math.pow(1 - p, 3);

const easeOutBack = (p: number) => {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
};

const ACCENTS: Record<string, string> = {
  p1: "#FFE600",
  p2: "#4FD1C5",
  p3: "#E7B84B",
  hormozi: "#FFE600",
};

export function graphicAccent(styleId?: string): string {
  return ACCENTS[styleId || "p3"] || "#E7B84B";
}

export function activeGraphics(doc: EditDocumentInput, t: number): EditGraphicCue[] {
  const cues = resolvedCues(doc);
  if (!Array.isArray(cues)) return [];
  return cues.filter(
    (cue) => cue && typeof cue.spec_id === "string" && t >= cue.t0 && t < cue.t1,
  );
}

export type GraphicTreatment = "quiet" | "expressive";



/** Quiet/expressive treatment for explanatory primitives (default expressive). */
export function graphicTreatment(cue: EditGraphicCue): GraphicTreatment {
  const raw =
    cue.treatment ??
    (cue.motion as { treatment?: string } | undefined)?.treatment ??
    (cue as { variant?: string }).variant;
  return String(raw || "").toLowerCase() === "quiet" ? "quiet" : "expressive";
}

function graphicRevealTime(cue: EditGraphicCue, slots: readonly string[]): number {
  const reveals = cue.reveals || [];
  for (const slot of slots) {
    const match = reveals.find((item) => item.slot === slot);
    if (match) return match.t;
  }
  return cue.t0;
}

export function graphicPanelState(
  cue: EditGraphicCue,
  t: number,
): { opacity: number; y: number; scale: number } {
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const outS = Math.max(0.06, (cue.motion?.out_ms ?? 180) / 1000);
  const local = t - cue.t0;
  const enterP = clamp01(local / inS);
  const exitP = clamp01((cue.t1 - t) / outS);
  const quiet = graphicTreatment(cue) === "quiet";
  const bounce = !quiet && cue.spec_id === "gfx_kinetic_stat";
  const eased = bounce ? easeOutBack(enterP) : easeOutCubic(enterP);
  return {
    opacity: Math.min(easeOutCubic(enterP), exitP),
    y: bounce ? 0 : (1 - easeOutCubic(enterP)) * (quiet ? 6 : 14),
    scale: bounce ? 0.92 + 0.08 * eased : 1,
  };
}

export function graphicItemState(
  cue: EditGraphicCue,
  slot: string,
  t: number,
): { visible: boolean; opacity: number; x: number } {
  const reveal = (cue.reveals || []).find((item) => item.slot === slot);
  const revealT = reveal ? reveal.t : cue.t0;
  const quiet = graphicTreatment(cue) === "quiet";
  const distance = quiet ? 10 : 26;
  if (t < revealT - 0.001) return { visible: false, opacity: 0, x: -distance };
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = cue.motion?.still ? 1 : easeOutCubic(clamp01((t - revealT) / inS));
  return { visible: true, opacity: p, x: (1 - p) * -distance };
}

export function graphicCompareState(
  cue: EditGraphicCue,
  t: number,
): {
  treatment: GraphicTreatment;
  leftOpacity: number;
  leftX: number;
  rightOpacity: number;
  rightX: number;
  dividerOpacity: number;
  highlight: number;
} {
  const treatment = graphicTreatment(cue);
  const quiet = treatment === "quiet";
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const revealState = (slots: readonly string[], direction: number) => {
    const revealT = graphicRevealTime(cue, slots);
    if (t < revealT - 0.001) return { opacity: 0, x: direction * (quiet ? 8 : 26) };
    const p = cue.motion?.still ? 1 : easeOutCubic(clamp01((t - revealT) / inS));
    return { opacity: p, x: (1 - p) * direction * (quiet ? 8 : 26) };
  };
  const left = revealState(["left_label", "left_value"], -1);
  const right = revealState(["right_label", "right_value"], 1);
  const dividerOpacity = Math.min(left.opacity, right.opacity);
  return {
    treatment,
    leftOpacity: left.opacity,
    leftX: left.x,
    rightOpacity: right.opacity,
    rightX: right.x,
    dividerOpacity,
    highlight: (quiet ? 0.35 : 1) * right.opacity,
  };
}

export function graphicPathSteps(
  cue: EditGraphicCue,
): { title: string; steps: Array<{ slot: string; label: string; index: number }> } {
  const slots = cue.slots || {};
  const steps: Array<{ slot: string; label: string; index: number }> = [];
  for (let index = 1; index <= 4; index += 1) {
    const slot = `item_${index}`;
    const label = String(slots[slot] || "").trim();
    if (label) steps.push({ slot, label, index });
  }
  return { title: String(slots.title || "").trim(), steps };
}

export function graphicStepState(
  cue: EditGraphicCue,
  slot: string,
  t: number,
): { visible: boolean; opacity: number; x: number; y: number; scale: number; complete: boolean } {
  const quiet = graphicTreatment(cue) === "quiet";
  const revealT = graphicRevealTime(cue, [slot]);
  if (t < revealT - 0.001) {
    return {
      visible: false,
      opacity: 0,
      x: quiet ? 0 : -18,
      y: quiet ? 6 : 18,
      scale: quiet ? 1 : 0.96,
      complete: false,
    };
  }
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = cue.motion?.still ? 1 : easeOutCubic(clamp01((t - revealT) / inS));
  return {
    visible: true,
    opacity: p,
    x: quiet ? 0 : (1 - p) * -18,
    y: (1 - p) * (quiet ? 6 : 18),
    scale: quiet ? 1 : 0.96 + 0.04 * p,
    complete: p >= 0.999,
  };
}

export function graphicMagnifierState(
  cue: EditGraphicCue,
  t: number,
): { treatment: GraphicTreatment; lensScale: number; lensOpacity: number; leaderOpacity: number } {
  const treatment = graphicTreatment(cue);
  const quiet = treatment === "quiet";
  const inS = Math.max(0.08, (cue.motion?.in_ms ?? 240) / 1000);
  const p = cue.motion?.still ? 1 : easeOutCubic(clamp01((t - cue.t0) / inS));
  return {
    treatment,
    lensScale: 1 + (quiet ? 0.02 : 0.12) * (1 - p),
    lensOpacity: p,
    leaderOpacity: p,
  };
}

function renderCompare(cue: EditGraphicCue, t: number, accent: string, quiet: boolean) {
  const slots = cue.slots || {};
  const state = graphicCompareState(cue, t);
  const title = String(slots.title || "").trim();
  return (
    <>
      {title ? (
        <div
          style={{
            fontSize: 24,
            fontWeight: 700,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            opacity: 0.62,
            lineHeight: 1.1,
          }}
        >
          {title}
        </div>
      ) : null}
      <div style={{ display: "flex", alignItems: "stretch", gap: quiet ? 12 : 18 }}>
        <div
          data-compare-side="left"
          style={{
            flex: 1,
            minWidth: 0,
            padding: quiet ? "12px 14px" : "16px 18px",
            borderRadius: 10,
            background: "rgba(20, 21, 25, 0.06)",
            opacity: state.leftOpacity,
            transform: `translate3d(${state.leftX.toFixed(1)}px, 0, 0)`,
          }}
        >
          <div
            style={{
              fontSize: 18,
              fontWeight: 700,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              opacity: 0.55,
              lineHeight: 1.1,
            }}
          >
            {String(slots.left_label || "").trim()}
          </div>
          <div style={{ fontSize: quiet ? 26 : 30, fontWeight: 800, lineHeight: 1.14, marginTop: 6 }}>
            {String(slots.left_value || "").trim()}
          </div>
        </div>
        <div
          data-compare-divider
          style={{
            alignSelf: "stretch",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: quiet ? 4 : 34,
            borderRadius: 4,
            background: quiet ? "rgba(20, 21, 25, 0.18)" : "transparent",
            color: accent,
            fontSize: 34,
            fontWeight: 900,
            opacity: state.dividerOpacity,
          }}
        >
          {quiet ? "" : "→"}
        </div>
        <div
          data-compare-side="right"
          style={{
            flex: 1,
            minWidth: 0,
            padding: quiet ? "12px 14px" : "16px 18px",
            borderRadius: 10,
            background: "rgba(20, 21, 25, 0.04)",
            boxShadow: `inset 0 0 0 ${quiet ? 1 : 2}px ${accent}`,
            opacity: state.rightOpacity,
            transform: `translate3d(${state.rightX.toFixed(1)}px, 0, 0)`,
          }}
        >
          <div
            style={{
              fontSize: 18,
              fontWeight: 700,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              opacity: 0.55,
              lineHeight: 1.1,
            }}
          >
            {String(slots.right_label || "").trim()}
          </div>
          <div style={{ fontSize: quiet ? 26 : 30, fontWeight: 800, lineHeight: 1.14, marginTop: 6 }}>
            {String(slots.right_value || "").trim()}
          </div>
        </div>
      </div>
    </>
  );
}

function renderPathSteps(cue: EditGraphicCue, t: number, accent: string, quiet: boolean) {
  const { title, steps } = graphicPathSteps(cue);
  return (
    <>
      {title ? (
        <div
          style={{
            fontSize: 24,
            fontWeight: 700,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            opacity: 0.62,
            lineHeight: 1.1,
          }}
        >
          {title}
        </div>
      ) : null}
      <div
        style={{
          position: "relative",
          display: "flex",
          flexDirection: "column",
          gap: quiet ? 10 : 14,
          paddingLeft: quiet ? 4 : 8,
        }}
      >
        {!quiet && steps.length > 1 ? (
          <div
            aria-hidden
            style={{
              position: "absolute",
              left: 16,
              top: 18,
              bottom: 18,
              width: 3,
              borderRadius: 2,
              background: "rgba(20, 21, 25, 0.16)",
            }}
          />
        ) : null}
        {steps.map((step) => {
          const state = graphicStepState(cue, step.slot, t);
          return (
            <div
              key={step.slot}
              data-reveal-slot={step.slot}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 14,
                opacity: state.opacity,
                transform: `translate3d(${state.x.toFixed(1)}px, ${state.y.toFixed(1)}px, 0) scale(${state.scale.toFixed(3)})`,
              }}
            >
              <span
                style={{
                  position: "relative",
                  zIndex: 1,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  width: quiet ? 28 : 36,
                  height: quiet ? 28 : 36,
                  borderRadius: "50%",
                  background: accent,
                  color: "#141519",
                  fontSize: quiet ? 16 : 19,
                  fontWeight: 800,
                  fontVariantNumeric: "tabular-nums",
                  flexShrink: 0,
                }}
              >
                {step.index}
              </span>
              <span style={{ fontSize: quiet ? 30 : 36, fontWeight: 700, lineHeight: 1.16 }}>
                {step.label}
              </span>
            </div>
          );
        })}
      </div>
    </>
  );
}

function renderMagnifier(cue: EditGraphicCue, t: number, accent: string, quiet: boolean, assets?: Record<string, string>) {
  const slots = cue.slots || {};
  const layout = graphicMagnifierLayout(cue);
  const asset = assets && Object.prototype.hasOwnProperty.call(assets, layout.asset) ? assets[layout.asset] : undefined;
  const state = graphicMagnifierState(cue, t);
  const label = String(slots.label || "").trim();
  const detail = String(slots.detail || "").trim();
  const { region } = layout;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: quiet ? 14 : 20, width: "100%" }}>
      <div
        data-magnifier-lens
        data-avoids-control={layout.avoidsControl ? "true" : "false"}
        style={{
          position: "relative",
          flex: "0 0 44%",
          alignSelf: "stretch",
          minHeight: 150,
          borderRadius: 12,
          overflow: "hidden",
          background: "#10131c",
          boxShadow: `inset 0 0 0 ${quiet ? 2 : 4}px ${accent}`,
          opacity: state.lensOpacity,
          transform: `scale(${state.lensScale.toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {asset ? (
          <img
            src={asset}
            alt=""
            style={{
              position: "absolute",
              width: `${100 / region.w}%`,
              height: `${100 / region.h}%`,
              left: `${(-region.x / region.w) * 100}%`,
              top: `${(-region.y / region.h) * 100}%`,
              objectFit: "cover",
              maxWidth: "none",
            }}
          />
        ) : (
          <div
            style={{
              position: "absolute",
              inset: 12,
              border: `2px solid ${accent}`,
              borderRadius: 8,
              opacity: 0.85,
            }}
          >
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: 0,
                bottom: 0,
                width: 2,
                background: accent,
                opacity: 0.6,
              }}
            />
            <div
              style={{
                position: "absolute",
                top: "50%",
                left: 0,
                right: 0,
                height: 2,
                background: accent,
                opacity: 0.6,
              }}
            />
          </div>
        )}
        <span
          style={{
            position: "absolute",
            top: 8,
            left: 10,
            padding: "3px 7px",
            borderRadius: 4,
            background: "rgba(16, 19, 28, 0.78)",
            color: "#FAF8F3",
            fontSize: 13,
            fontWeight: 800,
            letterSpacing: "0.1em",
          }}
        >
          ZOOM
        </span>
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            fontSize: 15,
            fontWeight: 700,
            letterSpacing: "0.12em",
            textTransform: "uppercase",
            opacity: 0.52,
            lineHeight: 1.1,
          }}
        >
          Detail
        </div>
        <div style={{ fontSize: quiet ? 26 : 30, fontWeight: 800, lineHeight: 1.12, marginTop: 6 }}>
          {label}
        </div>
        {detail ? (
          <div
            style={{
              fontSize: quiet ? 21 : 24,
              fontWeight: 600,
              lineHeight: 1.2,
              opacity: quiet ? 0.62 : 0.74,
              marginTop: 6,
            }}
          >
            {detail}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function renderGenericInner(cue: EditGraphicCue, t: number) {
  const slots = cue.slots || {};
  if (cue.spec_id === "gfx_list_reveal") {
    const title = String(slots.title || "").trim();
    const items: Array<{ slot: string; label: string }> = [];
    for (let index = 1; index <= 3; index += 1) {
      const slot = `item_${index}`;
      const label = String(slots[slot] || "").trim();
      if (label) items.push({ slot, label });
    }
    return (
      <>
        {title ? (
          <div
            style={{
              fontSize: 26,
              fontWeight: 700,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              opacity: 0.62,
              lineHeight: 1.1,
            }}
          >
            {title}
          </div>
        ) : null}
        {items.map((item, index) => {
          const state = graphicItemState(cue, item.slot, t);
          return (
            <div
              key={item.slot}
              style={{
                display: "flex",
                alignItems: "baseline",
                gap: 16,
                fontSize: 38,
                fontWeight: 700,
                lineHeight: 1.18,
                opacity: state.opacity,
                transform: `translate3d(${state.x.toFixed(1)}px, 0, 0)`,
              }}
            >
              <span
                style={{
                  fontSize: 24,
                  opacity: 0.45,
                  minWidth: 34,
                  fontVariantNumeric: "tabular-nums",
                }}
              >
                {String(index + 1).padStart(2, "0")}
              </span>
              <span>{item.label}</span>
            </div>
          );
        })}
      </>
    );
  }
  if (cue.spec_id === "gfx_kinetic_stat") {
    return (
      <>
        <div
          style={{
            fontSize: 88,
            fontWeight: 900,
            lineHeight: 0.95,
            letterSpacing: "-0.03em",
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {String(slots.value || "").trim()}
        </div>
        {String(slots.label || "").trim() ? (
          <div style={{ fontSize: 30, fontWeight: 700, lineHeight: 1.15, opacity: 0.78 }}>
            {String(slots.label).trim()}
          </div>
        ) : null}
      </>
    );
  }
  if (cue.spec_id === "gfx_chapter_card") {
    return (
      <>
        {String(slots.number || "").trim() ? (
          <div style={{ fontSize: 26, fontWeight: 800, letterSpacing: "0.14em", opacity: 0.5 }}>
            {String(slots.number).trim()}
          </div>
        ) : null}
        <div style={{ fontSize: 44, fontWeight: 800, lineHeight: 1.08 }}>
          {String(slots.title || "").trim()}
        </div>
        {String(slots.subtitle || "").trim() ? (
          <div style={{ fontSize: 26, fontWeight: 600, lineHeight: 1.2, opacity: 0.7 }}>
            {String(slots.subtitle).trim()}
          </div>
        ) : null}
      </>
    );
  }
  const values = Object.values(slots)
    .map((value) => String(value || "").trim())
    .filter(Boolean)
    .slice(0, 3);
  return (
    <>
      {values[0] ? (
        <div style={{ fontSize: 40, fontWeight: 800, lineHeight: 1.1 }}>{values[0]}</div>
      ) : null}
      {values.slice(1).map((value, index) => (
        <div
          key={`${value}-${index}`}
          style={{ fontSize: 28, fontWeight: 600, lineHeight: 1.2, opacity: 0.75 }}
        >
          {value}
        </div>
      ))}
    </>
  );
}

export const EditGraphicsLayer: React.FC<{
  doc: EditDocumentInput;
  t: number;
  styleId?: string;
  accentColor?: string;
  lowMotion?: boolean;
  assets?: Record<string, string>;
}> = ({ doc, t, styleId, accentColor, lowMotion, assets }) => {
  const cues = activeGraphics(doc, t);
  if (cues.length === 0) return null;
  const accent = accentColor && /^#[0-9a-f]{6}$/i.test(accentColor) ? accentColor : graphicAccent(styleId || doc.style || "p3");
  const [canvasW, canvasH] = doc.size || [1080, 1920];
  return (
    <>
      {cues.map((source) => {
        const cue = lowMotion ? {...source, motion: {...source.motion, still: true}} : source;
        const treatment = graphicTreatment(cue);
        const quiet = treatment === "quiet";
        const magnifier = cue.spec_id === "gfx_screen_magnifier";
        const box = cue.box;
        const panel = lowMotion ? { opacity: 1, scale: 1, y: 0 } : graphicPanelState(cue, t);
        const left = box.x * canvasW;
        const top = box.y * canvasH;
        const width = box.w * canvasW;
        const height = box.h * canvasH;
        return (
          <div
            key={`gfx-${cue.id}-${cue.t0}`}
            data-graphic-spec={cue.spec_id}
            data-treatment={treatment}
            style={{
              position: "absolute",
              left,
              top,
              width,
              height,
              zIndex: 25,
              pointerEvents: "none",
              opacity: panel.opacity,
              transform: `translate3d(0, ${panel.y.toFixed(1)}px, 0) scale(${panel.scale.toFixed(4)})`,
              transformOrigin: "50% 50%",
            }}
          >
            <div
              style={{
                width: "100%",
                height: "auto",
                maxHeight: "100%",
                boxSizing: "border-box",
                display: "flex",
                flexDirection: magnifier ? "row" : "column",
                justifyContent: magnifier ? "center" : "flex-start",
                gap: 14,
                padding: quiet ? "20px 26px" : "28px 34px",
                borderRadius: quiet ? 14 : 18,
                background: "#F8F6F0",
                color: "#141519",
                borderLeft: `${quiet ? 6 : 10}px solid ${accent}`,
                boxShadow: quiet ? "0 10px 28px rgba(0, 0, 0, 0.24)" : "0 18px 48px rgba(0, 0, 0, 0.38)",
                fontFamily: '"Montserrat", "Inter", system-ui, sans-serif',
                overflow: "hidden",
              }}
            >
              {cue.spec_id === "gfx_two_state_compare"
                ? renderCompare(cue, t, accent, quiet)
                : cue.spec_id === "gfx_path_steps"
                  ? renderPathSteps(cue, t, accent, quiet)
                  : cue.spec_id === "gfx_screen_magnifier"
                    ? renderMagnifier(cue, t, accent, quiet, assets)
                    : renderGenericInner(cue, t)}
            </div>
          </div>
        );
      })}
    </>
  );
};
