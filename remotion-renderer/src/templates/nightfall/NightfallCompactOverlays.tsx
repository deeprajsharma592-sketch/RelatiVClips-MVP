import React from "react";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import {
  cueAccent,
  cueTiming,
  enterProgress,
  exitAlpha,
  withAlpha,
} from "../tokens";
import { clamp, clamp01, parseNumericValue, slotText } from "../motion-math";
import { GlassSheen, IndexTicks, MaskedLines, MicroIcon, MicroTag } from "./MicroUI";
import {
  glassCardStyle,
  nfDisplay,
  nfNumeric,
  nfText,
  nightfallPalette,
  overlineStyle,
  wrapHeadline,
} from "./theme";

function useCompactTop(design: ResolvedMotionDesign): number {
  return Math.max(104, design.layout.safe_top + 8);
}

/** Compact glass wrapper with enter/exit motion for top-zone overlays. */
const CompactCard: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  enter: number;
  exit: number;
  alpha: number;
  maxWidth: number;
  padding: string;
  accent: string;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ design, t: _t, enter, exit, alpha, maxWidth, padding, accent, children, style }) => {
  const p = nightfallPalette(design);
  return (
    <div
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        top: useCompactTop(design),
        zIndex: 25,
        pointerEvents: "none",
        maxWidth,
        opacity: alpha,
      }}
    >
      <div
        style={{
          ...glassCardStyle(28),
          position: "relative",
          display: "inline-flex",
          flexDirection: "column",
          alignItems: "flex-start",
          maxWidth,
          padding,
          overflow: "hidden",
          transform: `translate3d(0, ${((1 - enter) * 24 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
            0.95 +
            0.05 * enter
          ).toFixed(4)})`,
          transformOrigin: "0% 50%",
          ...style,
        }}
      >
        <GlassSheen accent={accent} width="36%" style={{ left: "6%" }} />
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 18,
            bottom: 18,
            width: 3,
            borderRadius: 999,
            background: `linear-gradient(180deg, ${accent}, ${withAlpha(p.accent2, 0.55)})`,
          }}
        />
        {children}
      </div>
    </div>
  );
};

/** Nightfall `callout_annotation`: compact top-zone glass card with marker/focus accents. */
export const NightfallCalloutAnnotation: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps?: number;
}> = ({ cue, design, t }) => {
  const slots = cue.slots || {};
  const label = slotText(slots, ["label", "title", "text", "headline", "name", "value"]);
  const detail = slotText(slots, ["detail", "subtitle", "body", "description", "caption"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]);
  if (!label && !detail) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const cardMaxWidth = 620;
  const innerWidth = cardMaxWidth - 74;
  const labelText = label || detail;
  let size = labelText.length > 30 ? 38 : 42;
  let lines = wrapHeadline(labelText, size, innerWidth, "balanced");
  while (lines.length > 2 && size > 30) {
    size -= 2;
    lines = wrapHeadline(labelText, size, innerWidth, "balanced");
  }
  const underline = enterProgress(t, cue.t0 + 0.1, timing.slowS, timing.ease);
  const detailEnter = enterProgress(t, cue.t0 + 0.18, timing.inS, timing.ease);

  return (
    <div
      data-motion-template="callout_annotation"
      data-anchor="nightfall_inset"
      style={{ position: "absolute", inset: 0, zIndex: 25, pointerEvents: "none" }}
    >
      <CompactCard
        design={design}
        t={t}
        enter={enter}
        exit={exit}
        alpha={alpha}
        maxWidth={cardMaxWidth}
        padding="24px 32px 26px 34px"
        accent={accent}
      >
        {detail ? (
          <>
            <span
              aria-hidden
              style={{
                position: "absolute",
                right: 12,
                top: 12,
                width: 16,
                height: 16,
                borderTop: `2px solid ${withAlpha(p.accent2, 0.7)}`,
                borderRight: `2px solid ${withAlpha(p.accent2, 0.7)}`,
                borderTopRightRadius: 4,
                opacity: underline * 0.85,
              }}
            />
            <span
              aria-hidden
              style={{
                position: "absolute",
                right: 12,
                bottom: 12,
                width: 16,
                height: 16,
                borderBottom: `2px solid ${withAlpha(accent, 0.65)}`,
                borderRight: `2px solid ${withAlpha(accent, 0.65)}`,
                borderBottomRightRadius: 4,
                opacity: underline * 0.85,
              }}
            />
          </>
        ) : null}
        {kicker || !detail ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              marginBottom: 10,
              opacity: enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease),
            }}
          >
            <span
              style={{
                width: 24,
                height: 24,
                borderRadius: 8,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                background: withAlpha(p.accent2, 0.22),
                border: `1px solid ${withAlpha(p.accent2, 0.4)}`,
                color: "#D6DEFF",
              }}
            >
              <MicroIcon name={detail ? "ring" : "bolt"} size={13} />
            </span>
            <span style={{ ...overlineStyle(design, "rgba(196, 207, 244, 0.72)"), fontSize: 17, letterSpacing: "0.15em" }}>
              {(kicker || "Callout").toUpperCase()}
            </span>
          </div>
        ) : null}
        <div style={{ position: "relative" }}>
          <div
            style={{
              position: "absolute",
              left: -4,
              bottom: 1,
              width: "calc(100% + 8px)",
              height: "0.32em",
              borderRadius: 4,
              background: `linear-gradient(90deg, ${withAlpha(accent, 0.3)}, ${withAlpha(p.accent2, 0.22)})`,
              transform: `scaleX(${underline.toFixed(4)})`,
              transformOrigin: "0% 50%",
            }}
          />
          <MaskedLines
            t={t}
            start={cue.t0 + 0.05}
            stagger={Math.max(0.05, timing.staggerS * 0.65)}
            duration={Math.max(0.26, timing.inS)}
            ease={timing.ease}
            lines={lines}
            style={{
              position: "relative",
              ...nfDisplay(design),
              fontSize: size,
              lineHeight: 1.1,
              color: p.ink,
            }}
          />
        </div>
        {detail ? (
          <div
            style={{
              marginTop: 12,
              ...nfText(design),
              fontSize: 23,
              lineHeight: 1.3,
              color: p.muted,
              opacity: detailEnter,
              transform: `translate3d(0, ${((1 - detailEnter) * 10).toFixed(2)}px, 0)`,
              maxWidth: innerWidth,
            }}
          >
            {detail}
          </div>
        ) : null}
        {label && detail ? (
          <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 8, opacity: detailEnter * 0.7 }}>
            <IndexTicks count={4} active={1} accent={accent} inactive="rgba(244,246,255,0.18)" />
            <span style={{ ...nfText(design), fontSize: 14, letterSpacing: "0.14em", color: "rgba(196,207,244,0.6)" }}>
              ANNOTATION
            </span>
          </div>
        ) : null}
      </CompactCard>
    </div>
  );
};

/** Nightfall `identity_plate`: compact glass nameplate in the top zone. */
export const NightfallIdentityPlate: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
}> = ({ cue, design, t }) => {
  const slots = cue.slots || {};
  const name = slotText(slots, ["name", "title", "headline", "text", "label"]);
  const role = slotText(slots, ["role", "subtitle", "detail", "description", "caption"]);
  if (!name) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const roleEnter = enterProgress(t, cue.t0 + 0.12, timing.inS, timing.ease);
  const cardMaxWidth = 560;
  const nameSize = name.length > 22 ? 34 : 40;
  const initial = name.trim().slice(0, 1).toUpperCase();

  return (
    <div
      data-motion-template="identity_plate"
      data-anchor="nightfall_inset"
      style={{ position: "absolute", inset: 0, zIndex: 25, pointerEvents: "none" }}
    >
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          top: useCompactTop(design),
          maxWidth: cardMaxWidth,
          opacity: alpha,
        }}
      >
        <div
          style={{
            ...glassCardStyle(26),
            position: "relative",
            display: "inline-flex",
            alignItems: "center",
            gap: 16,
            maxWidth: cardMaxWidth,
            padding: "14px 24px 14px 16px",
            overflow: "hidden",
            transform: `translate3d(0, ${((1 - enter) * 22 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
              0.95 +
              0.05 * enter
            ).toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        >
          <GlassSheen accent={accent} width="34%" style={{ left: "4%" }} />
          <span
            style={{
              width: 52,
              height: 52,
              borderRadius: 16,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: `linear-gradient(150deg, #8FA4FF 0%, ${p.accent2} 58%, #3C4ED0 100%)`,
              border: "1px solid rgba(255,255,255,0.24)",
              boxShadow: `0 10px 22px ${withAlpha(p.accent2, 0.38)}, inset 0 1px 0 rgba(255,255,255,0.4)`,
              ...nfDisplay(design),
              fontSize: 26,
              color: "#FFFFFF",
              letterSpacing: "-0.02em",
            }}
          >
            {initial}
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
            <MaskedLines
              t={t}
              start={cue.t0 + 0.04}
              stagger={0.05}
              duration={Math.max(0.24, timing.inS)}
              ease={timing.ease}
              lines={[name]}
              style={{
                ...nfDisplay(design),
                fontSize: nameSize,
                lineHeight: 1.08,
                color: p.ink,
                whiteSpace: "nowrap",
              }}
            />
            {role ? (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  ...overlineStyle(design, "rgba(196, 207, 244, 0.72)"),
                  fontSize: 18,
                  letterSpacing: "0.14em",
                  opacity: roleEnter * 0.95,
                  transform: `translate3d(0, ${((1 - roleEnter) * 8).toFixed(2)}px, 0)`,
                }}
              >
                <span style={{ width: 7, height: 7, borderRadius: 999, background: accent, boxShadow: `0 0 8px ${withAlpha(accent, 0.8)}` }} />
                {role}
              </div>
            ) : null}
          </div>
          <span
            style={{
              marginLeft: 10,
              width: 28,
              height: 28,
              borderRadius: 999,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(accent, 0.16),
              border: `1px solid ${withAlpha(accent, 0.34)}`,
              color: accent,
              opacity: roleEnter,
            }}
          >
            <MicroIcon name="spark" size={13} />
          </span>
        </div>
      </div>
    </div>
  );
};

/** Nightfall `progress_rail`: compact glass progress card in the top zone. */
export const NightfallProgressRail: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
}> = ({ cue, design, t }) => {
  const slots = cue.slots || {};
  const label = slotText(slots, ["label", "title", "text", "step", "value"]);
  if (!label) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const ofMatch = /(\d+)\s*(?:of|\/|out of)\s*(\d+)/i.exec(label);
  const pctMatch = /(\d+(?:\.\d+)?)\s*(?:%|percent)/i.exec(label);
  let ratio = 1;
  let steps: number | null = null;
  let current: number | null = null;
  let readout = "100%";
  if (ofMatch) {
    current = Math.max(0, Number(ofMatch[1]));
    steps = Math.max(1, Number(ofMatch[2]));
    ratio = clamp(current / steps, 0, 1);
    readout = `${String(current).padStart(2, "0")} / ${String(steps).padStart(2, "0")}`;
  } else if (pctMatch) {
    ratio = clamp(Number(pctMatch[1]) / 100, 0, 1);
    readout = `${Math.round(ratio * 100)}%`;
  }
  const fill = enterProgress(t, cue.t0 + 0.08, timing.slowS, timing.ease) * ratio;
  const labelEnter = enterProgress(t, cue.t0 + 0.04, timing.fastS, timing.ease);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow"]) || "Progress";

  return (
    <div
      data-motion-template="progress_rail"
      data-anchor="nightfall_inset"
      style={{ position: "absolute", inset: 0, zIndex: 25, pointerEvents: "none" }}
    >
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          top: useCompactTop(design),
          width: 600,
          maxWidth: design.layout.width - design.layout.margin_x * 2,
          opacity: alpha,
        }}
      >
        <div
          style={{
            ...glassCardStyle(26),
            position: "relative",
            padding: "20px 26px 22px 30px",
            overflow: "hidden",
            transform: `translate3d(0, ${((1 - enter) * 22 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
              0.95 +
              0.05 * enter
            ).toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        >
          <GlassSheen accent={p.accent2} width="36%" style={{ left: "5%" }} />
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 16 }}>
            <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
              <span style={{ ...overlineStyle(design, "rgba(196, 207, 244, 0.65)"), fontSize: 16, letterSpacing: "0.15em", opacity: labelEnter }}>
                {kicker.toUpperCase()}
              </span>
              <span
                style={{
                  ...nfDisplay(design),
                  fontSize: 26,
                  lineHeight: 1.12,
                  color: p.ink,
                  whiteSpace: "nowrap",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  opacity: labelEnter,
                }}
              >
                {label}
              </span>
            </div>
            <span
              style={{
                flex: "0 0 auto",
                padding: "7px 12px",
                borderRadius: 12,
                background: withAlpha(p.accent2, 0.16),
                border: `1px solid ${withAlpha(p.accent2, 0.34)}`,
                ...nfText(design),
                fontSize: 17,
                color: "#DCE4FF",
                fontVariantNumeric: "tabular-nums",
                opacity: labelEnter,
              }}
            >
              {readout}
            </span>
          </div>
          <div style={{ position: "relative", marginTop: 16, height: 10 }}>
            <div style={{ position: "absolute", inset: 0, borderRadius: 999, background: "rgba(255,255,255,0.1)" }} />
            <div
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: 999,
                background: `linear-gradient(90deg, ${p.accent2}, ${accent})`,
                transform: `scaleX(${fill.toFixed(4)})`,
                transformOrigin: "0% 50%",
                boxShadow: `0 0 14px ${withAlpha(p.accent2, 0.45)}`,
              }}
            />
            {steps && steps >= 2 && steps <= 10 ? (
              <div style={{ position: "absolute", inset: 0 }}>
                {Array.from({ length: steps }).map((_, idx) => {
                  const isCurrent = current !== null && idx === current - 1;
                  const isPast = current !== null && idx < current - 1;
                  const posPct = ((idx + 1) / steps) * 100;
                  return (
                    <span
                      key={`nf-tick-${idx}`}
                      style={{
                        position: "absolute",
                        left: `${posPct}%`,
                        top: "50%",
                        width: isCurrent ? 16 : 10,
                        height: isCurrent ? 16 : 10,
                        borderRadius: 999,
                        background: isCurrent ? accent : isPast ? p.accent2 : "rgba(244,246,255,0.24)",
                        border: isCurrent ? `3px solid #0B1230` : "none",
                        boxSizing: "border-box",
                        boxShadow: isCurrent ? `0 0 10px ${withAlpha(accent, 0.6)}` : undefined,
                        transform: `translate(${idx === steps - 1 ? "-100%" : "-50%"}, -50%)`,
                      }}
                    />
                  );
                })}
              </div>
            ) : null}
          </div>
          <div style={{ marginTop: 12, display: "flex", alignItems: "center", justifyContent: "space-between", opacity: 0.65 * labelEnter }}>
            <span style={{ ...nfText(design), fontSize: 14, letterSpacing: "0.14em", color: "rgba(196,207,244,0.62)" }}>
              KEEP GOING
            </span>
            <IndexTicks count={4} active={Math.min(3, Math.round(ratio * 3))} accent={accent} inactive="rgba(244,246,255,0.18)" />
          </div>
        </div>
      </div>
    </div>
  );
};

/** Nightfall `brand_sting`: compact glass brand card in the top zone. */
export const NightfallBrandSting: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps?: number;
}> = ({ cue, design, t }) => {
  const slots = cue.slots || {};
  const brand = slotText(slots, ["brand", "title", "name", "text", "label"]);
  const tagline = slotText(slots, ["tagline", "subtitle", "kicker", "overline"]);
  if (!brand) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const tagEnter = enterProgress(t, cue.t0 + 0.12, timing.inS, timing.ease);
  const underline = enterProgress(t, cue.t0 + 0.1, timing.slowS, timing.ease);
  const brandSize = brand.length > 18 ? 32 : 38;
  const brandNumeric = parseNumericValue(brand).numeric;
  const mark = brandNumeric ? nfNumeric(design) : nfDisplay(design);

  return (
    <div
      data-motion-template="brand_sting"
      data-anchor="nightfall_inset"
      style={{ position: "absolute", inset: 0, zIndex: 25, pointerEvents: "none" }}
    >
      <div
        style={{
          position: "absolute",
          left: design.layout.margin_x,
          top: useCompactTop(design),
          maxWidth: 580,
          opacity: alpha,
        }}
      >
        <div
          style={{
            ...glassCardStyle(26),
            position: "relative",
            display: "inline-flex",
            alignItems: "center",
            gap: 16,
            maxWidth: 580,
            padding: "14px 26px 14px 16px",
            overflow: "hidden",
            transform: `translate3d(0, ${((1 - enter) * 22 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
              0.93 +
              0.07 * enter
            ).toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        >
          <GlassSheen accent={accent} width="36%" style={{ left: "4%" }} />
          <span
            style={{
              width: 56,
              height: 56,
              borderRadius: 18,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: `linear-gradient(150deg, ${p.accent} 0%, #FF9D42 100%)`,
              border: "1px solid rgba(255,255,255,0.3)",
              color: p.onAccent,
              boxShadow: `0 12px 24px ${withAlpha(p.accent, 0.32)}, inset 0 1px 0 rgba(255,255,255,0.45)`,
            }}
          >
            <MicroIcon name="play" size={24} />
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
            <span
              style={{
                position: "relative",
                ...mark,
                fontSize: brandSize,
                lineHeight: 1.05,
                letterSpacing: brandNumeric ? "0.02em" : "-0.03em",
                color: p.ink,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {brand}
              <span
                style={{
                  position: "absolute",
                  left: -2,
                  right: -2,
                  bottom: -2,
                  height: 3,
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${accent}, ${p.accent2})`,
                  transform: `scaleX(${underline.toFixed(4)})`,
                  transformOrigin: "0% 50%",
                }}
              />
            </span>
            {tagline ? (
              <span
                style={{
                  ...overlineStyle(design, "rgba(196, 207, 244, 0.72)"),
                  fontSize: 18,
                  letterSpacing: "0.15em",
                  opacity: tagEnter,
                  transform: `translate3d(0, ${((1 - tagEnter) * 8).toFixed(2)}px, 0)`,
                }}
              >
                {tagline}
              </span>
            ) : null}
          </div>
          <span
            style={{
              marginLeft: 8,
              width: 26,
              height: 26,
              borderRadius: 999,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: "rgba(255,255,255,0.07)",
              border: "1px solid rgba(255,255,255,0.12)",
              color: "rgba(226,233,255,0.7)",
              opacity: tagEnter,
            }}
          >
            <MicroIcon name="chevron" size={13} />
          </span>
        </div>
      </div>
    </div>
  );
};

