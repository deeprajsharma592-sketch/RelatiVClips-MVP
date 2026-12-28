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
import { clamp01, revealTimeFor, slotText } from "../motion-math";
import { NightfallBackdrop } from "./NightfallBackdrop";
import {
  DotGrid,
  EyebrowPill,
  GlassSheen,
  IndexTicks,
  MaskedLines,
  MicroIcon,
} from "./MicroUI";
import {
  floatY,
  glassCardStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  titleCaseCopy,
  wrapHeadline,
} from "./theme";

function fallbackItemLabel(cue: EditMotionCue, slotNames: readonly string[]): string {
  const items = Array.isArray(cue.items) ? cue.items : [];
  for (const name of slotNames) {
    const match = items.find(
      (item) =>
        item && typeof item.slot === "string" && item.slot.toLowerCase() === name.toLowerCase(),
    );
    if (match && typeof match.label === "string" && match.label.trim()) return match.label.trim();
  }
  return "";
}

/**
 * Nightfall `comparison_fullscreen`: opaque navy scene with top overline, ~46px
 * title, two compact glass state cards (muted Before / gold After) with
 * word-anchored value reveals, animated divider/arrow, floating micro chips.
 * No live video is ever visible behind the scene.
 */
export const NightfallComparison: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const rawTitle = slotText(slots, ["title", "headline", "heading", "question"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const leftLabel = slotText(slots, ["left_label", "left_kicker", "left_overline", "before_label"]);
  const rightLabel = slotText(slots, ["right_label", "right_kicker", "right_overline", "after_label"]);
  const leftValue =
    slotText(slots, ["left_value", "left", "before", "left_text"]) ||
    fallbackItemLabel(cue, ["left", "left_value"]);
  const rightValue =
    slotText(slots, ["right_value", "right", "after", "right_text"]) ||
    fallbackItemLabel(cue, ["right", "right_value"]);
  if (!rawTitle && !leftValue && !rightValue && !leftLabel && !rightLabel) return null;
  const title = titleCaseCopy(rawTitle);

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const hasLeft = Boolean(leftValue || leftLabel);
  const hasRight = Boolean(rightValue || rightLabel);
  const leftT = Math.max(
    cue.t0,
    revealTimeFor(cue, ["left_value", "left_label", "left", "left_card"], cue.t0 + 0.08),
  );
  const rightT = Math.max(
    cue.t0,
    revealTimeFor(
      cue,
      ["right_value", "right_label", "right", "right_card"],
      cue.t0 + Math.max(0.3, timing.staggerS * 2.5),
    ),
  );

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(sceneEnter, exit);
  if (alpha <= 0.0005) return null;

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const contentWidth = W - marginX * 2;

  const titleStart = cue.t0 + 0.06;
  let titleSize = 46;
  let titleLines = title ? wrapHeadline(title, titleSize, contentWidth - 40, "balanced") : [];
  while (titleLines.length > 3 && titleSize > 38) {
    titleSize -= 2;
    titleLines = wrapHeadline(title, titleSize, contentWidth - 40, "balanced");
  }

  const cardsTop = 512;
  const cardH = 372;
  const cardGap = 32;
  const both = hasLeft && hasRight;
  const cardW = both ? (contentWidth - cardGap) / 2 : contentWidth;
  const cardPadX = both ? 28 : 40;
  const innerW = cardW - cardPadX * 2;

  const leftP = enterProgress(t, leftT, timing.inS, timing.ease);
  const leftFade = enterProgress(t, leftT, Math.max(0.1, timing.fastS * 0.75), timing.ease);
  const rightP = enterProgress(t, rightT, timing.inS, timing.ease);
  const rightFade = enterProgress(t, rightT, Math.max(0.1, timing.fastS * 0.75), timing.ease);
  const rightSpring = springPop(t, rightT, fps, { damping: 12, stiffness: 160, mass: 0.75 });
  const rightFocus = hasRight ? enterProgress(t, rightT, timing.inS, timing.ease) : 0;
  const leftAccent = !hasRight;
  const arrowT = hasRight ? rightT : leftT;
  const arrowEnter = enterProgress(t, arrowT, 0.16, timing.ease);
  const arrowSpring = springPop(t, arrowT, fps, { damping: 12, stiffness: 170, mass: 0.72 });
  const dividerProgress = enterProgress(t, cue.t0 + 0.18, timing.slowS, timing.ease);
  const kickerEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const footerEnter = enterProgress(t, cue.t0 + 0.5, timing.inS, timing.ease);
  const chipIn = enterProgress(t, cue.t0 + 0.56, timing.inS, timing.ease);

  const leftTag = titleCaseCopy(leftLabel) || "Before";
  const rightTag = titleCaseCopy(rightLabel) || "After";
  const leftOverline = (slotText(slots, ["left_overline", "left_kicker"]) || "Without it").toUpperCase();
  const rightOverline = (slotText(slots, ["right_overline", "right_kicker"]) || "With it").toUpperCase();

  const renderCard = (
    side: "left" | "right",
    tag: string,
    overline: string,
    value: string,
    revealT: number,
    fade: number,
    extraTransform: string,
    cardStyle: React.CSSProperties,
  ) => {
    if (!tag && !value) return null;
    const isRevealed = t >= revealT - 0.001;
    const isRight = side === "right";
    const valueText = titleCaseCopy(value) || tag;
    return (
      <div
        key={`nf-compare-${side}`}
        data-compare-side={side}
        data-reveal-slot={`${side}_value`}
        style={{
          position: "relative",
          flex: both ? "1 1 0" : "1 1 100%",
          minWidth: 0,
          height: cardH,
          boxSizing: "border-box",
          borderRadius: 30,
          padding: `26px ${cardPadX}px 24px`,
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
          opacity: isRevealed ? fade : 0,
          transform: extraTransform,
          transformOrigin: "50% 50%",
          ...cardStyle,
        }}
      >
        <GlassSheen accent={isRight ? p.accent : p.accent2} width="46%" style={{ left: "8%" }} />
        {/* Tag row */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "6px 13px 6px 7px",
              borderRadius: 999,
              background: isRight
                ? `linear-gradient(120deg, ${p.accent} 0%, #FFB547 100%)`
                : "rgba(255,255,255,0.07)",
              border: isRight ? "1px solid rgba(255,255,255,0.26)" : "1px solid rgba(255,255,255,0.12)",
              color: isRight ? p.onAccent : "rgba(226,233,255,0.78)",
              ...overlineStyle(design, isRight ? p.onAccent : "rgba(226,233,255,0.78)"),
              fontSize: 17,
              letterSpacing: "0.1em",
              boxShadow: isRight ? `0 8px 20px ${withAlpha(p.accent, 0.28)}` : undefined,
            }}
          >
            <span
              style={{
                width: 24,
                height: 24,
                borderRadius: 999,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                background: isRight ? "rgba(10,15,31,0.14)" : "rgba(255,255,255,0.08)",
                color: isRight ? p.onAccent : "#FF9B9B",
              }}
            >
              <MicroIcon name={isRight ? "check" : "x"} size={13} />
            </span>
            {tag}
          </span>
          <span
            style={{
              ...nfText(design),
              fontSize: 14,
              letterSpacing: "0.14em",
              color: isRight ? withAlpha(p.accent, 0.85) : "rgba(196,207,244,0.5)",
            }}
          >
            {isRight ? "02" : "01"}
          </span>
        </div>

        {/* Small overline */}
        <div
          style={{
            marginTop: 20,
            ...overlineStyle(design, isRight ? "rgba(255, 226, 170, 0.86)" : "rgba(196, 207, 244, 0.62)"),
            fontSize: 17,
            letterSpacing: "0.15em",
          }}
        >
          {overline}
        </div>

        {/* Value */}
        <div style={{ flex: 1, display: "flex", alignItems: "center", marginTop: 6 }}>
          <ValueRevealWithDesign
            design={design}
            value={valueText}
            size={isRight ? 46 : 44}
            maxWidth={innerW}
            t={t}
            start={revealT + 0.08}
            ease={timing.ease}
            style={{ color: isRight ? "#FFF8E9" : "rgba(214, 222, 246, 0.82)" }}
          />
        </div>

        {/* Micro footer row */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {[0, 1, 2].map((i) => (
              <span
                key={`compare-dot-${side}-${i}`}
                style={{
                  width: i === 0 ? 22 : 8,
                  height: 4,
                  borderRadius: 999,
                  background: isRight
                    ? i === 0
                      ? p.accent
                      : withAlpha(p.accent, 0.34)
                    : i === 0
                      ? "rgba(196,207,244,0.5)"
                      : "rgba(196,207,244,0.16)",
                }}
              />
            ))}
          </div>
          <span
            style={{
              ...nfText(design),
              fontSize: 14,
              letterSpacing: "0.12em",
              color: isRight ? withAlpha(p.accent, 0.7) : "rgba(196,207,244,0.45)",
            }}
          >
            {isRight ? "IS" : "NOT"}
          </span>
        </div>
      </div>
    );
  };

  return (
    <AbsoluteFill
      data-motion-template="comparison_fullscreen"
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
            (1 - exit) * 0.015
          ).toFixed(4)})`,
          transformOrigin: "50% 46%",
        }}
      >
        {/* Overline row */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 134,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: kickerEnter,
            transform: `translate3d(0, ${((1 - kickerEnter) * -12).toFixed(2)}px, 0)`,
          }}
        >
          <EyebrowPill design={design} label={(kicker || "Before / After").toUpperCase()} icon="layers" tone="glass" />
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.14em", color: "rgba(196,207,244,0.55)" }}>
              02 — 04
            </span>
            <IndexTicks count={4} active={1} accent={accent} inactive="rgba(244,246,255,0.2)" />
          </div>
        </div>

        {/* Title */}
        {titleLines.length ? (
          <div style={{ position: "absolute", left: marginX, top: 206, width: contentWidth }}>
            <MaskedLines
              t={t}
              start={titleStart}
              stagger={Math.max(0.05, timing.staggerS * 0.8)}
              duration={Math.max(0.3, timing.inS)}
              ease={timing.ease}
              lines={titleLines}
              style={{
                ...nfDisplay(design),
                fontSize: titleSize,
                lineHeight: 1.1,
                color: p.ink,
                textShadow: "0 10px 34px rgba(2,5,18,0.5)",
              }}
            />
          </div>
        ) : null}

        {/* Decorative dot grid */}
        <DotGrid
          cols={6}
          rows={3}
          gap={14}
          opacity={0.38 * kickerEnter}
          style={{ position: "absolute", right: marginX + 4, top: 330 }}
        />

        {/* State cards */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: cardsTop,
            width: contentWidth,
            height: cardH,
            display: "flex",
            gap: cardGap,
            alignItems: "stretch",
            zIndex: 2,
          }}
        >
          {renderCard(
            "left",
            leftTag,
            leftOverline,
            leftValue,
            leftT,
            leftFade,
            `translate3d(${((1 - leftP) * -(cardW + 140)).toFixed(2)}px, 0, 0) rotate(${(
              (1 - leftP) * -2.2
            ).toFixed(2)}deg) scale(${((0.94 + 0.06 * leftP) * (1 - 0.025 * rightFocus)).toFixed(4)})`,
            leftAccent
              ? {
                  background: `linear-gradient(160deg, ${withAlpha(p.accent, 0.22)} 0%, rgba(17,26,54,0.86) 55%)`,
                  border: `1px solid ${withAlpha(p.accent, 0.42)}`,
                  boxShadow: `0 34px 80px rgba(0,0,0,0.5), 0 0 60px ${withAlpha(p.accent, 0.16)}`,
                }
              : {
                  background:
                    "linear-gradient(160deg, rgba(24, 31, 60, 0.82) 0%, rgba(10, 15, 36, 0.8) 100%)",
                  border: "1px solid rgba(255,255,255,0.09)",
                  boxShadow: "0 32px 74px rgba(0,0,0,0.48), inset 0 1px 0 rgba(255,255,255,0.08)",
                },
          )}
          {renderCard(
            "right",
            rightTag,
            rightOverline,
            rightValue,
            rightT,
            rightFade,
            `translate3d(${((1 - rightP) * (cardW + 140)).toFixed(2)}px, 0, 0) rotate(${(
              (1 - rightP) * 2.2
            ).toFixed(2)}deg) scale(${(
              0.9 +
              0.1 * Math.min(1.06, rightSpring) +
              0.015 * rightFocus
            ).toFixed(4)})`,
            {
              background: `linear-gradient(160deg, ${withAlpha(p.accent, 0.22)} 0%, rgba(24, 31, 62, 0.86) 42%, rgba(14, 21, 50, 0.86) 72%, ${withAlpha(
                p.accent2,
                0.2,
              )} 100%)`,
              border: `1px solid ${withAlpha(p.accent, 0.44)}`,
              boxShadow: `0 36px 84px rgba(0,0,0,0.52), 0 0 70px ${withAlpha(p.accent, 0.18)}, inset 0 1px 0 rgba(255,255,255,0.18)`,
            },
          )}
        </div>

        {/* Divider + arrow */}
        {both ? (
          <>
            <div
              style={{
                position: "absolute",
                left: W / 2 - 1,
                top: cardsTop + 16,
                width: 2,
                height: cardH - 32,
                borderRadius: 999,
                background:
                  "linear-gradient(180deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.18) 22%, rgba(255,255,255,0.18) 78%, rgba(255,255,255,0) 100%)",
                zIndex: 3,
                transform: `scaleY(${dividerProgress.toFixed(4)})`,
                transformOrigin: "50% 50%",
              }}
            />
            <div
              style={{
                position: "absolute",
                left: W / 2,
                top: cardsTop + cardH / 2,
                width: 56,
                height: 56,
                borderRadius: 999,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                background: "linear-gradient(160deg, #1A2452 0%, #0A1026 100%)",
                border: "1px solid rgba(255,255,255,0.18)",
                boxShadow: `0 16px 34px rgba(0,0,0,0.5), 0 0 26px ${withAlpha(p.accent, 0.28)}, inset 0 1px 0 rgba(255,255,255,0.18)`,
                color: p.accent,
                zIndex: 4,
                opacity: arrowEnter,
                transform: `translate3d(-50%, -50%, 0) scale(${Math.max(
                  0,
                  0.2 + 0.8 * arrowSpring,
                ).toFixed(4)}) rotate(${((1 - arrowEnter) * -24).toFixed(2)}deg)`,
              }}
            >
              <MicroIcon name="arrow" size={22} />
            </div>
          </>
        ) : null}

        {/* Floating micro chips */}
        <div
          style={{
            position: "absolute",
            left: 96,
            top: 986,
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "10px 16px 10px 10px",
            ...glassCardStyle(999),
            ...overlineStyle(design, "rgba(226,233,255,0.76)"),
            fontSize: 16,
            letterSpacing: "0.13em",
            opacity: chipIn * 0.9,
            transform: `translate3d(0, ${(floatY(t, 0.6, 6) + (1 - chipIn) * 18).toFixed(2)}px, 0)`,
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
              background: withAlpha(p.accent2, 0.24),
              color: "#D6DEFF",
            }}
          >
            <MicroIcon name="bolt" size={13} />
          </span>
          One small shift
        </div>
        <div
          style={{
            position: "absolute",
            right: 92,
            top: 1064,
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "10px 16px 10px 10px",
            ...glassCardStyle(999),
            ...overlineStyle(design, "rgba(255, 228, 178, 0.86)"),
            fontSize: 16,
            letterSpacing: "0.13em",
            opacity: chipIn * 0.92,
            transform: `translate3d(0, ${(floatY(t, 2.1, 6) + (1 - chipIn) * 18).toFixed(2)}px, 0)`,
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
              background: withAlpha(p.accent, 0.24),
              color: p.accent,
            }}
          >
            <MicroIcon name="spark" size={13} />
          </span>
          A clearer outcome
        </div>
        <DotGrid
          cols={5}
          rows={3}
          gap={14}
          color={withAlpha(p.accent2, 0.55)}
          opacity={0.4 * footerEnter}
          style={{ position: "absolute", left: 104, top: 1178 }}
        />

        {/* Micro footer */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 1344,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: footerEnter * 0.9,
          }}
        >
          <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.16em", color: "rgba(196,207,244,0.55)" }}>
            STATE A → STATE B
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ width: 110, height: 1, background: "rgba(255,255,255,0.14)" }} />
            <span style={{ width: 7, height: 7, borderRadius: 999, background: p.accent, boxShadow: `0 0 8px ${p.accent}` }} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

/**
 * ValueReveal wrapper that receives the resolved design so the typography is
 * always the design's Inter ExtraBold display face.
 */
const ValueRevealWithDesign: React.FC<{
  design: ResolvedMotionDesign;
  value: string;
  size: number;
  maxWidth: number;
  t: number;
  start: number;
  ease: (p: number) => number;
  style?: React.CSSProperties;
}> = ({ design, value, size, maxWidth, t, start, ease, style }) => {
  let fontSize = size;
  let lines = wrapHeadline(value, fontSize, maxWidth, "balanced");
  while (lines.length > 3 && fontSize > 32) {
    fontSize -= 2;
    lines = wrapHeadline(value, fontSize, maxWidth, "balanced");
  }
  let wordIndex = 0;
  const lineData = lines.map((line) => {
    const words = line.split(/\s+/).filter(Boolean);
    const base = wordIndex;
    wordIndex += words.length;
    return { line, words, base };
  });
  return (
    <div
      style={{
        ...nfDisplay(design),
        ...style,
        fontSize,
        lineHeight: 1.12,
        maxWidth: "100%",
      }}
    >
      {lineData.map(({ line, words, base }, lineIdx) => (
        <div
          key={`value-line-${lineIdx}-${line}`}
          style={{ display: "flex", flexWrap: "nowrap", columnGap: "0.22em", alignItems: "baseline" }}
        >
          {words.map((word, idx) => {
            const p = ease(clamp01((t - (start + (base + idx) * 0.055)) / 0.32));
            return (
              <span
                key={`value-word-${lineIdx}-${idx}-${word}`}
                style={{
                  display: "inline-flex",
                  overflow: "hidden",
                  paddingBottom: "0.1em",
                  marginBottom: "-0.1em",
                }}
              >
                <span
                  style={{
                    display: "inline-block",
                    transform: `translate3d(0, ${((1 - p) * 116).toFixed(2)}%, 0)`,
                    opacity: p <= 0.001 ? 0 : clamp01(p * 1.6),
                    whiteSpace: "pre",
                  }}
                >
                  {word}
                </span>
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

