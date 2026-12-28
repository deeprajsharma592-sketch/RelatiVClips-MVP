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
import { clamp01, itemEntries, revealTimeFor, type MotionItemEntry, slotText } from "../motion-math";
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
  nfNumeric,
  nfText,
  nightfallPalette,
  overlineStyle,
  titleCaseCopy,
  wrapHeadline,
} from "./theme";

/**
 * Nightfall `fullscreen_scene` (and `chapter_card`): opaque navy scene with
 * overline+index chip, 44–52px title, row cards with small index chips/icons
 * and staggered reveals, subtle grid/glow, micro footer.
 */
export const NightfallFullscreenScene: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const timing = cueTiming(design, cue);
  const number = slotText(slots, ["number", "index", "chapter_number", "step"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const rawTitle = slotText(slots, ["title", "headline", "heading", "text", "value"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "description", "detail", "caption"]);
  const title = titleCaseCopy(rawTitle);

  const headerSlots = new Set([
    "number",
    "index",
    "chapter_number",
    "step",
    "kicker",
    "overline",
    "eyebrow",
    "label",
    "title",
    "headline",
    "heading",
    "text",
    "value",
    "subtitle",
    "sub",
    "body",
    "description",
    "detail",
    "caption",
    "surface",
    "tone",
    "treatment",
  ]);
  let items: MotionItemEntry[] = itemEntries(cue, timing.staggerS).filter(
    (item) => !headerSlots.has(item.slot.toLowerCase()),
  );
  if (items.length === 0) {
    const generic = Object.entries(slots)
      .filter(([key, value]) => !headerSlots.has(key) && typeof value === "string" && value.trim())
      .slice(0, 4);
    items = generic.map(([key, value], i) => ({
      key: `${key}-${i}`,
      slot: key,
      index: i,
      label: String(value).trim(),
      t: revealTimeFor(cue, [key], cue.t0 + 0.14 + i * Math.max(0.05, timing.staggerS)),
      emphasis: false,
    }));
  }
  if (!title && !number && !kicker && !subtitle && items.length === 0) return null;

  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(sceneEnter, exit);
  if (alpha <= 0.0005) return null;

  let titleSize = title.length <= 22 ? 50 : title.length <= 40 ? 48 : 44;
  let titleLines = title ? wrapHeadline(title, titleSize, innerWidth - 10, "balanced") : [];
  while (titleLines.length > 3 && titleSize > 38) {
    titleSize -= 2;
    titleLines = wrapHeadline(title, titleSize, innerWidth - 10, "balanced");
  }
  const titleTop = 206;
  const titleBlock = titleLines.length * Math.round(titleSize * 1.1);
  const subtitleTop = titleTop + titleBlock + 18;
  const listTop = titleTop + titleBlock + (subtitle ? 62 : 0) + 34;

  const n = items.length;
  const rowH = n <= 3 ? 86 : n === 4 ? 78 : n >= 6 ? 62 : 70;
  const rowGap = n <= 3 ? 12 : 10;
  const itemFont = n <= 3 ? 32 : n === 4 ? 30 : 27;
  const chipSize = n <= 3 ? 42 : 36;

  const numberParsed = Number(number);
  const indexActive = Number.isFinite(numberParsed) && numberParsed > 0
    ? Math.max(0, Math.min(3, numberParsed - 1))
    : 0;

  const kickerP = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const titleStart = cue.t0 + 0.06;
  const subtitleP = enterProgress(
    t,
    titleStart + Math.max(1, titleLines.length) * 0.08 + 0.16,
    timing.inS,
    timing.ease,
  );
  const footerP = enterProgress(t, cue.t0 + 0.5, timing.inS, timing.ease);
  const latestIndex = items.reduce((acc, item, idx) => (t >= item.t - 0.0005 ? idx : acc), -1);
  const numberEnter = springPop(t, cue.t0 + 0.03, fps, { damping: 13, stiffness: 170, mass: 0.7 });
  const chipIn = enterProgress(t, cue.t0 + 0.42, timing.inS, timing.ease);

  const totalListH = n > 0 ? n * rowH + (n - 1) * rowGap : 0;

  return (
    <AbsoluteFill
      data-motion-template="fullscreen_scene"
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
            top: 132,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: kickerP,
            transform: `translate3d(0, ${((1 - kickerP) * -12).toFixed(2)}px, 0)`,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            {number ? (
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  minWidth: 58,
                  height: 48,
                  padding: "0 14px",
                  boxSizing: "border-box",
                  borderRadius: 15,
                  background: `linear-gradient(150deg, #8FA4FF 0%, ${p.accent2} 100%)`,
                  color: "#08102A",
                  ...(Number.isFinite(numberParsed) ? nfNumeric(design) : nfDisplay(design)),
                  fontSize: 26,
                  lineHeight: 1,
                  boxShadow: `0 10px 22px ${withAlpha(p.accent2, 0.35)}, inset 0 1px 0 rgba(255,255,255,0.4)`,
                  transform: `scale(${Math.max(0, 0.75 + 0.25 * numberEnter).toFixed(4)})`,
                }}
              >
                {number}
              </span>
            ) : null}
            <EyebrowPill
              design={design}
              label={(kicker || (number ? `Chapter ${number}` : "Key points")).toUpperCase()}
              icon="grid"
              tone="glass"
            />
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.14em", color: "rgba(196,207,244,0.55)" }}>
              0{indexActive + 1} — 04
            </span>
            <IndexTicks count={4} active={indexActive} accent={accent} inactive="rgba(244,246,255,0.2)" />
          </div>
        </div>

        {/* Title */}
        {titleLines.length ? (
          <div style={{ position: "absolute", left: marginX, top: titleTop, width: innerWidth - 10 }}>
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

        {/* Subtitle */}
        {subtitle ? (
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: subtitleTop,
              maxWidth: innerWidth - 80,
              ...nfText(design),
              fontSize: 26,
              lineHeight: 1.3,
              letterSpacing: "-0.012em",
              color: p.muted,
              opacity: subtitleP,
              transform: `translate3d(0, ${((1 - subtitleP) * 14).toFixed(2)}px, 0)`,
            }}
          >
            {subtitle}
          </div>
        ) : null}

        {/* Decorative dot grid top-right of list */}
        <DotGrid
          cols={5}
          rows={3}
          gap={14}
          opacity={0.36 * kickerP}
          style={{ position: "absolute", right: marginX + 4, top: listTop + 6 }}
        />

        {/* Item rows */}
        {n > 0 ? (
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: listTop,
              width: innerWidth,
              display: "flex",
              flexDirection: "column",
              gap: rowGap,
            }}
          >
            {items.map((item, idx) => {
              const isRevealed = t >= item.t - 0.0005;
              const rowEnter = enterProgress(t, item.t, timing.inS, timing.ease);
              const rowFade = enterProgress(t, item.t, Math.max(0.12, timing.fastS * 0.95), timing.ease);
              const pop = springPop(t, item.t, fps, { damping: 13, stiffness: 190, mass: 0.65 });
              const isActive = idx === latestIndex || item.emphasis;
              return (
                <div
                  key={item.key}
                  data-motion-item={item.slot}
                  style={{
                    position: "relative",
                    height: rowH,
                    boxSizing: "border-box",
                    display: "flex",
                    alignItems: "center",
                    gap: 16,
                    padding: "0 20px 0 16px",
                    borderRadius: 22,
                    ...glassCardStyle(22),
                    background: isActive
                      ? `linear-gradient(120deg, ${withAlpha(p.accent2, 0.18)} 0%, rgba(17, 26, 54, 0.72) 100%)`
                      : "linear-gradient(120deg, rgba(20, 28, 60, 0.66) 0%, rgba(10, 15, 36, 0.62) 100%)",
                    border: `1px solid ${
                      isActive ? withAlpha(p.accent2, 0.42) : "rgba(255,255,255,0.085)"
                    }`,
                    boxShadow: isActive
                      ? `0 18px 40px rgba(0,0,0,0.38), 0 0 26px ${withAlpha(p.accent2, 0.16)}, inset 0 1px 0 rgba(255,255,255,0.14)`
                      : "0 16px 36px rgba(0,0,0,0.32), inset 0 1px 0 rgba(255,255,255,0.08)",
                    opacity: isRevealed ? rowFade * exit : 0,
                    transform: `translate3d(${((1 - rowEnter) * -24).toFixed(2)}px, 0, 0)`,
                  }}
                >
                  <span
                    style={{
                      width: chipSize,
                      height: chipSize,
                      flex: "0 0 auto",
                      borderRadius: 12,
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      background: isActive
                        ? `linear-gradient(150deg, #96AAFF 0%, ${p.accent2} 100%)`
                        : "rgba(255,255,255,0.07)",
                      border: isActive ? "none" : "1px solid rgba(255,255,255,0.13)",
                      color: isActive ? "#08102A" : "rgba(226,233,255,0.72)",
                      ...nfText(design),
                      fontSize: n <= 3 ? 16 : 14,
                      fontVariantNumeric: "tabular-nums",
                      boxShadow: isActive
                        ? `0 8px 18px ${withAlpha(p.accent2, 0.42)}, inset 0 1px 0 rgba(255,255,255,0.35)`
                        : undefined,
                      transform: `scale(${(isRevealed ? 0.74 + 0.26 * pop : 0.74).toFixed(4)})`,
                    }}
                  >
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  <span
                    style={{
                      flex: 1,
                      minWidth: 0,
                      ...nfDisplay(design),
                      fontSize: itemFont,
                      lineHeight: 1.12,
                      letterSpacing: "-0.028em",
                      color: isActive ? p.ink : "rgba(226, 233, 255, 0.82)",
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                    }}
                  >
                    {titleCaseCopy(item.label)}
                  </span>
                  <span
                    style={{
                      width: 28,
                      height: 28,
                      borderRadius: 999,
                      flex: "0 0 auto",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      background: isActive ? withAlpha(accent, 0.18) : "rgba(255,255,255,0.05)",
                      border: `1px solid ${
                        isActive ? withAlpha(accent, 0.38) : "rgba(255,255,255,0.09)"
                      }`,
                      color: isActive ? accent : "rgba(196,207,244,0.5)",
                    }}
                  >
                    <MicroIcon name={isActive ? "check" : "chevron"} size={13} />
                  </span>
                </div>
              );
            })}
          </div>
        ) : null}

        {/* Floating micro chip on the right */}
        <div
          style={{
            position: "absolute",
            right: marginX + 6,
            top: Math.max(listTop, 640) + (totalListH ? Math.min(totalListH, 380) + 34 : 0),
            display: "inline-flex",
            alignItems: "center",
            gap: 9,
            padding: "10px 16px 10px 10px",
            ...glassCardStyle(999),
            ...overlineStyle(design, "rgba(226, 233, 255, 0.76)"),
            fontSize: 15,
            letterSpacing: "0.13em",
            opacity: chipIn * 0.85,
            transform: `translate3d(0, ${(floatY(t, 1.2, 6) + (1 - chipIn) * 16).toFixed(2)}px, 0)`,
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
              background: withAlpha(p.accent2, 0.24),
              color: "#D6DEFF",
            }}
          >
            <MicroIcon name="layers" size={12} />
          </span>
          {String(Math.max(1, n)).padStart(2, "0")} steps
        </div>

        {/* Micro footer */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 1352,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: footerP * 0.85,
          }}
        >
          <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.16em", color: "rgba(196,207,244,0.55)" }}>
            SCENE · {String(Math.max(1, n)).padStart(2, "0")} POINTS
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ width: 84, height: 1, background: "rgba(255,255,255,0.14)" }} />
            <span style={{ width: 7, height: 7, borderRadius: 999, background: accent, boxShadow: `0 0 8px ${accent}` }} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

/**
 * Nightfall `behind_head` fullscreen fallback (no accepted matte): opaque
 * navy scene with a tight Inter ExtraBold word, overline pill and accent rule.
 * The matte-gated `behind` mode keeps the legacy in-stage backdrop.
 */
export const NightfallBehindFallback: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  const slots = cue.slots || {};
  const word = slotText(slots, ["word", "headline", "title", "text", "value", "number", "label"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "tag"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "detail", "caption"]);
  if (!word) return null;

  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const p = nightfallPalette(design);
  const enter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const W = design.layout.width;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;
  const text = titleCaseCopy(word) || word;
  const baseSize = text.length > 18 ? 86 : text.length > 10 ? 104 : 126;
  let fontSize = baseSize;
  let lines = wrapHeadline(text, fontSize, innerWidth, "balanced");
  while (lines.length > 2 && fontSize > 60) {
    fontSize -= 6;
    lines = wrapHeadline(text, fontSize, innerWidth, "balanced");
  }
  const wordStart = cue.t0 + 0.06;
  const slabP = enterProgress(t, wordStart + 0.26, timing.slowS, timing.ease);
  const subP = enterProgress(t, wordStart + 0.36, timing.inS, timing.ease);
  const kickerP = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
  const footerP = enterProgress(t, cue.t0 + 0.46, timing.inS, timing.ease);

  return (
    <AbsoluteFill
      data-motion-template="behind_head"
      data-anchor="nightfall_scene"
      style={{ zIndex: 25, pointerEvents: "none", overflow: "hidden", opacity: alpha }}
    >
      <NightfallBackdrop design={design} t={t} frame={Math.round(t * fps)} variant="hero" />
      <div
        style={{
          position: "absolute",
          inset: 0,
          transform: `translate3d(0, ${((1 - exit) * -16).toFixed(2)}px, 0)`,
        }}
      >
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 132,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: kickerP,
          }}
        >
          <EyebrowPill design={design} label={(kicker || "The big idea").toUpperCase()} icon="spark" tone="glass" />
          <IndexTicks count={4} active={0} accent={accent} />
        </div>
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: "42%",
            width: innerWidth,
            transform: "translateY(-50%)",
          }}
        >
          <MaskedLines
            t={t}
            start={wordStart}
            stagger={0.075}
            duration={0.4}
            ease={timing.ease}
            lines={lines}
            style={{
              ...nfDisplay(design),
              fontSize,
              lineHeight: 1.02,
              color: p.ink,
              textShadow: "0 18px 54px rgba(2,5,18,0.55)",
            }}
          />
          <div
            style={{
              marginTop: 28,
              width: 196,
              height: 8,
              borderRadius: 999,
              background: `linear-gradient(90deg, ${accent}, ${p.accent2})`,
              transform: `scaleX(${slabP.toFixed(4)})`,
              transformOrigin: "0% 50%",
              boxShadow: `0 0 22px ${withAlpha(accent, 0.35)}`,
            }}
          />
          {subtitle ? (
            <div
              style={{
                marginTop: 26,
                ...nfText(design),
                fontSize: 28,
                lineHeight: 1.32,
                color: p.muted,
                opacity: subP,
                transform: `translate3d(0, ${((1 - subP) * 14).toFixed(2)}px, 0)`,
                maxWidth: innerWidth - 80,
              }}
            >
              {subtitle}
            </div>
          ) : null}
        </div>
        <DotGrid
          cols={6}
          rows={3}
          gap={14}
          opacity={0.38 * footerP}
          style={{ position: "absolute", right: marginX + 4, top: 250 }}
        />
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            top: 1352,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            opacity: footerP * 0.85,
          }}
        >
          <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.16em", color: "rgba(196,207,244,0.55)" }}>
            BIG IDEA · {String(Math.max(1, lines.length)).padStart(2, "0")}
          </span>
          <span style={{ width: 110, height: 1, background: "rgba(255,255,255,0.14)" }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};

