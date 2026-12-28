import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import {
  cueAccent,
  cueTiming,
  enterProgress,
  exitAlpha,
  springPop,
  withAlpha,
} from "../tokens";
import { clamp01, slotText } from "../motion-math";
import { NightfallBackdrop } from "./NightfallBackdrop";
import {
  BrandMark,
  DotGrid,
  EyebrowPill,
  GlassSheen,
  IndexTicks,
  MaskedLines,
  MicroIcon,
} from "./MicroUI";
import {
  breatheScale,
  floatY,
  glassCardStyle,
  glassChipStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  titleCaseCopy,
  wrapHeadline,
} from "./theme";

/**
 * Nightfall `end_card_cta`: opaque navy closing scene with brand mark tile,
 * 56–60px title, 30px subtitle, accent pill CTA, tiny footer, floating micro
 * chips and glow/grid.
 */
export const NightfallEndCard: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const rawTitle = slotText(slots, ["title", "headline", "heading", "text", "value"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "description", "tagline"]);
  const cta = slotText(slots, ["cta", "cta_text", "cta_label", "button", "action", "link"]);
  const ctaSub = slotText(slots, ["cta_sub", "url", "handle", "site", "website", "footer"]);
  if (!rawTitle && !subtitle && !cta && !kicker) return null;
  const title = titleCaseCopy(rawTitle);

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.14, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(sceneEnter, exit);
  if (alpha <= 0.0005) return null;

  const W = design.layout.width;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;

  let titleSize = title.length <= 18 ? 60 : title.length <= 34 ? 56 : 52;
  let titleLines = title ? wrapHeadline(title, titleSize, innerWidth - 80, "balanced") : [];
  while (titleLines.length > 3 && titleSize > 44) {
    titleSize -= 2;
    titleLines = wrapHeadline(title, titleSize, innerWidth - 80, "balanced");
  }

  const titleStart = cue.t0 + 0.1;
  const wordsEnd = titleStart + Math.max(0, titleLines.length - 1) * 0.075 + 0.36;
  const subtitleEnter = enterProgress(t, wordsEnd - 0.08, timing.inS, timing.ease);
  const ruleP = enterProgress(t, wordsEnd - 0.16, timing.slowS, timing.ease);
  const ctaStart = wordsEnd + 0.08;
  const ctaEnter = enterProgress(t, ctaStart, 0.16, timing.ease);
  const ctaSpring = springPop(t, ctaStart, fps, { damping: 11, stiffness: 165, mass: 0.7 });
  const ctaSubEnter = enterProgress(t, ctaStart + 0.12, timing.inS, timing.ease);
  const kickerEnter = enterProgress(t, cue.t0 + 0.03, timing.fastS, timing.ease);
  const markEnter = springPop(t, cue.t0 + 0.04, fps, { damping: 12, stiffness: 180, mass: 0.7 });
  const footerEnter = enterProgress(t, cue.t0 + 0.5, timing.inS, timing.ease);
  const chipEnter = enterProgress(t, cue.t0 + 0.44, timing.inS, timing.ease);
  const ctaPulse = breatheScale(t, 0.4, 0.018, 0.75);

  return (
    <AbsoluteFill
      data-motion-template="end_card_cta"
      data-anchor="nightfall_scene"
      style={{ zIndex: 25, pointerEvents: "none", overflow: "hidden", opacity: alpha }}
    >
      <NightfallBackdrop design={design} t={t} frame={Math.round(t * fps)} variant="scene" />
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(0, ${((1 - exit) * -16).toFixed(2)}px, 0) scale(${(
            1 -
            (1 - exit) * 0.016
          ).toFixed(4)})`,
          transformOrigin: "50% 46%",
        }}
      >
        {/* Top row */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 132,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: kickerEnter,
          }}
        >
          <EyebrowPill design={design} label={(kicker || "One last thing").toUpperCase()} icon="spark" tone="gold" />
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.14em", color: "rgba(196,207,244,0.55)" }}>
              04 — 04
            </span>
            <IndexTicks count={4} active={3} accent={accent} inactive="rgba(244,246,255,0.2)" />
          </div>
        </div>

        {/* Main centered lockup */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            padding: "120px 56px 190px",
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            textAlign: "center",
          }}
        >
          <div
            style={{
              transform: `scale(${Math.max(0, markEnter).toFixed(4)}) rotate(${((1 - clamp01(markEnter)) * -8).toFixed(2)}deg)`,
              marginBottom: 34,
            }}
          >
            <BrandMark design={design} size={92} />
          </div>

          {titleLines.length ? (
            <MaskedLines
              t={t}
              start={titleStart}
              stagger={Math.max(0.055, timing.staggerS * 0.85)}
              duration={Math.max(0.3, timing.inS)}
              ease={timing.ease}
              lines={titleLines}
              align="center"
              style={{
                ...nfDisplay(design),
                fontSize: titleSize,
                lineHeight: 1.08,
                color: p.ink,
                maxWidth: innerWidth - 40,
                textShadow: "0 12px 40px rgba(2,5,18,0.5)",
              }}
            />
          ) : null}

          {title ? (
            <div
              style={{
                marginTop: 26,
                width: 148,
                height: 3,
                borderRadius: 999,
                background: `linear-gradient(90deg, ${withAlpha(accent, 0)} 0%, ${accent} 30%, ${p.accent2} 70%, ${withAlpha(p.accent2, 0)} 100%)`,
                transform: `scaleX(${ruleP.toFixed(4)})`,
                transformOrigin: "50% 50%",
                boxShadow: `0 0 14px ${withAlpha(accent, 0.35)}`,
              }}
            />
          ) : null}

          {subtitle ? (
            <div
              style={{
                marginTop: 24,
                maxWidth: innerWidth - 140,
                ...nfText(design),
                fontSize: 29,
                lineHeight: 1.32,
                letterSpacing: "-0.014em",
                color: p.muted,
                opacity: subtitleEnter,
                transform: `translate3d(0, ${((1 - subtitleEnter) * 16).toFixed(2)}px, 0)`,
              }}
            >
              {subtitle}
            </div>
          ) : null}

          {cta ? (
            <div
              style={{
                marginTop: 40,
                display: "inline-flex",
                alignItems: "center",
                gap: 14,
                padding: "20px 36px 20px 40px",
                borderRadius: 999,
                background: `linear-gradient(120deg, ${p.accent} 0%, #FFB347 100%)`,
                color: p.onAccent,
                ...nfText(design),
                fontSize: 28,
                letterSpacing: "-0.01em",
                lineHeight: 1.05,
                boxShadow: `0 22px 48px rgba(0,0,0,0.38), 0 0 44px ${withAlpha(p.accent, 0.3)}, inset 0 1px 0 rgba(255,255,255,0.5)`,
                opacity: ctaEnter,
                transform: `scale(${(
                  Math.max(0.2, 0.72 + 0.28 * ctaSpring) * ctaPulse
                ).toFixed(4)})`,
                transformOrigin: "50% 50%",
              }}
            >
              <span>{cta}</span>
              <span
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: 999,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: withAlpha(p.onAccent, 0.12),
                }}
              >
                <MicroIcon name="arrow" size={17} />
              </span>
            </div>
          ) : null}

          {ctaSub ? (
            <div
              style={{
                marginTop: 20,
                display: "inline-flex",
                alignItems: "center",
                gap: 10,
                opacity: ctaSubEnter * 0.86,
                transform: `translate3d(0, ${((1 - ctaSubEnter) * 12).toFixed(2)}px, 0)`,
              }}
            >
              <span
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: 7,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: withAlpha(p.accent2, 0.22),
                  color: "#D6DEFF",
                }}
              >
                <MicroIcon name="spark" size={11} />
              </span>
              <span
                style={{
                  ...overlineStyle(design, "rgba(214, 223, 252, 0.7)"),
                  fontSize: 18,
                  letterSpacing: "0.12em",
                }}
              >
                {ctaSub}
              </span>
            </div>
          ) : null}
        </div>

        {/* Floating micro chips */}
        <div
          style={{
            position: "absolute",
            left: 64,
            top: 388,
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            padding: "13px 16px",
            width: 224,
            ...glassCardStyle(22),
            overflow: "hidden",
            opacity: chipEnter * 0.88,
            transform: `translate3d(0, ${(floatY(t, 0.4, 6) + (1 - chipEnter) * 18).toFixed(2)}px, 0) rotate(-1.6deg)`,
          }}
        >
          <GlassSheen accent={p.accent2} width="42%" style={{ left: "8%" }} />
          <span
            style={{
              width: 34,
              height: 34,
              borderRadius: 11,
              flex: "0 0 auto",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent2, 0.22),
              border: `1px solid ${withAlpha(p.accent2, 0.36)}`,
              color: "#D6DEFF",
            }}
          >
            <MicroIcon name="check" size={15} />
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            <span style={{ ...nfText(design), fontSize: 15, color: "rgba(238,242,255,0.9)", lineHeight: 1.1 }}>
              Ready when you are
            </span>
            <span style={{ width: 104, height: 5, borderRadius: 999, background: "rgba(255,255,255,0.16)" }} />
          </div>
        </div>
        <div
          style={{
            position: "absolute",
            right: 64,
            top: 424,
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "10px 16px 10px 10px",
            ...glassChipStyle(999),
            ...overlineStyle(design, "rgba(255, 228, 178, 0.84)"),
            fontSize: 16,
            letterSpacing: "0.13em",
            opacity: chipEnter * 0.9,
            transform: `translate3d(0, ${(floatY(t, 2.2, 6) + (1 - chipEnter) * 18).toFixed(2)}px, 0) rotate(1.4deg)`,
          }}
        >
          <span
            style={{
              width: 26,
              height: 26,
              borderRadius: 999,
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              background: withAlpha(p.accent, 0.22),
              color: p.accent,
            }}
          >
            <MicroIcon name="spark" size={13} />
          </span>
          Start today
        </div>
        <DotGrid
          cols={5}
          rows={3}
          gap={14}
          opacity={0.36 * chipEnter}
          style={{ position: "absolute", left: 96, top: 1110 }}
        />
        <DotGrid
          cols={5}
          rows={3}
          gap={14}
          opacity={0.36 * chipEnter}
          style={{ position: "absolute", right: 92, top: 1150 }}
        />

        {/* Footer micro */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 1362,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: footerEnter * 0.85,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <BrandMark design={design} size={26} />
            <span style={{ ...overlineStyle(design, "rgba(196,207,244,0.6)"), fontSize: 15, letterSpacing: "0.2em" }}>
              RelatiV Studio
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ width: 90, height: 1, background: "rgba(255,255,255,0.14)" }} />
            <span style={{ width: 7, height: 7, borderRadius: 999, background: p.accent, boxShadow: `0 0 8px ${p.accent}` }} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
