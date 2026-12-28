import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditMotionCue } from "../types";
import type { ResolvedMotionDesign } from "./tokens";
import {
  cueAccent,
  cueTiming,
  displayFontCss,
  enterProgress,
  exitAlpha,
  springPop,
  textFontCss,
  withAlpha,
} from "./tokens";
import {
  clamp01,
  fitDisplayFontSize,
  itemEntries,
  revealTimeFor,
  slotText,
  type MotionItemEntry,
} from "./motion-math";
import { isNightfallDesign } from "./tokens";
import { NightfallFullscreenScene } from "./nightfall/NightfallFullscreenScene";

/**
 * `fullscreen_scene` — generic full-screen explainer takeover (chapter,
 * process, data). Dark or paper surface, accent geometry, masked title and
 * staggered item rows that honour each reveal time and stay visible.
 */
export const FullscreenScene: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps: number;
}> = ({ cue, design, t, fps }) => {
  if (isNightfallDesign(design)) {
    return <NightfallFullscreenScene cue={cue} design={design} t={t} fps={fps} />;
  }
  const slots = cue.slots || {};
  const timing = cueTiming(design, cue);
  const number = slotText(slots, ["number", "index", "chapter_number", "step"]);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const title = slotText(slots, ["title", "headline", "heading", "text", "value"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "description", "detail", "caption"]);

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

  const toneSource = [
    slotText(slots, ["surface", "tone", "treatment"]),
    String(cue.variant || ""),
    String((cue as { theme?: unknown }).theme || ""),
  ]
    .join(" ")
    .toLowerCase();
  const paperMode = /\bpaper\b|\blight\b/.test(toneSource) && !/dark|ink/.test(toneSource);

  const accent = cueAccent(cue, design);
  const ink = design.colors.ink;
  const paper = design.colors.paper;
  const surface = design.colors.surface;
  const onAccent = design.colors.on_accent;
  const bg = paperMode ? paper : ink;
  const fg = paperMode ? ink : surface;
  const mutedFg = paperMode ? design.colors.muted : withAlpha(surface, 0.72);

  const W = design.layout.width;
  const H = design.layout.height;
  const marginX = design.layout.margin_x;
  const innerWidth = W - marginX * 2;

  const sceneEnter = enterProgress(t, cue.t0, Math.max(0.12, timing.fastS), timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const sceneAlpha = Math.min(sceneEnter, exit);
  if (sceneAlpha <= 0.0005) return null;

  const barEnter = enterProgress(t, cue.t0 + 0.04, timing.slowS, timing.ease);
  const shapeEnter = enterProgress(t, cue.t0 + 0.02, timing.slowS, timing.ease);
  const hairlineEnter = enterProgress(t, cue.t0 + 0.12, timing.slowS, timing.ease);
  const numberEnter = enterProgress(t, cue.t0 + 0.04, timing.fastS, timing.ease);
  const numberPop = springPop(t, cue.t0 + 0.04, fps, { damping: 12, stiffness: 170, mass: 0.7 });
  const titleWords = title.split(/\s+/).filter(Boolean);
  const titleStart = cue.t0 + 0.08;
  const titleFontPx = fitDisplayFontSize(title, innerWidth, design.type.display, 54);
  const underlineStart = titleStart + Math.min(titleWords.length, 6) * timing.staggerS * 0.55;
  const underlineEnter = enterProgress(t, underlineStart, timing.slowS, timing.ease);
  const subtitleEnter = enterProgress(
    t,
    titleStart + Math.min(titleWords.length, 6) * timing.staggerS * 0.7 + 0.08,
    timing.inS,
    timing.ease,
  );

  const titleNode = title ? (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "flex-end",
        columnGap: "0.2em",
        rowGap: "0.02em",
        fontFamily: displayFontCss(design),
        fontWeight: 400,
        fontSize: titleFontPx,
        lineHeight: 0.94,
        letterSpacing: "0.01em",
        textTransform: "uppercase",
        color: fg,
      }}
    >
      {titleWords.map((word, idx) => {
        const p = enterProgress(
          t,
          titleStart + idx * Math.max(0.05, timing.staggerS * 0.7),
          timing.inS,
          timing.ease,
        );
        return (
          <span
            key={`scene-title-${idx}-${word}`}
            style={{
              display: "inline-block",
              overflow: "hidden",
              paddingBottom: "0.09em",
              marginBottom: "-0.09em",
              verticalAlign: "top",
            }}
          >
            <span
              style={{
                display: "inline-block",
                transform: `translate3d(0, ${((1 - p) * 114).toFixed(2)}%, 0)`,
                opacity: clamp01(p * 1.6),
              }}
            >
              {word}
            </span>
          </span>
        );
      })}
    </div>
  ) : null;

  const latestIndex = items.reduce((acc, item, idx) => (t >= item.t - 0.0005 ? idx : acc), -1);

  return (
    <AbsoluteFill
      data-motion-template="fullscreen_scene"
      style={{
        zIndex: 25,
        pointerEvents: "none",
        overflow: "hidden",
        opacity: sceneAlpha,
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: paperMode
            ? `radial-gradient(ellipse at 18% 8%, rgba(255,255,255,0.7) 0%, rgba(247,243,234,0) 55%), ${bg}`
            : `radial-gradient(ellipse at 18% 8%, ${withAlpha(
                accent,
                0.16,
              )} 0%, rgba(0,0,0,0) 52%), ${bg}`,
          transform: `translate3d(0, ${((1 - exit) * -16).toFixed(2)}px, 0) scale(${(
            1 -
            (1 - exit) * 0.02
          ).toFixed(4)})`,
          transformOrigin: "50% 50%",
        }}
      >
        {/* Accent geometry */}
        <div
          style={{
            position: "absolute",
            left: marginX,
            top: design.layout.safe_top + 40,
            width: 14,
            height: Math.min(300, H * 0.2),
            borderRadius: 999,
            background: accent,
            transform: `scaleY(${barEnter.toFixed(4)})`,
            transformOrigin: "50% 0%",
          }}
        />
        <div
          style={{
            position: "absolute",
            right: -150,
            top: 90,
            width: 420,
            height: 420,
            borderRadius: 96,
            background: accent,
            opacity: paperMode ? 0.14 : 0.1,
            transform: `rotate(18deg) translate3d(0, ${((1 - shapeEnter) * 40).toFixed(
              2,
            )}px, 0) scale(${(0.86 + 0.14 * shapeEnter).toFixed(4)})`,
          }}
        />
        <div
          style={{
            position: "absolute",
            left: marginX,
            right: marginX,
            bottom: 168,
            height: 2,
            background: withAlpha(fg, 0.14),
            transform: `scaleX(${hairlineEnter.toFixed(4)})`,
            transformOrigin: "0% 50%",
          }}
        />

        <div
          style={{
            position: "absolute",
            inset: 0,
            paddingTop: design.layout.safe_top + 90,
            paddingLeft: marginX,
            paddingRight: marginX,
            paddingBottom: 580,
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            alignItems: "flex-start",
            gap: 30,
          }}
        >
          {number || kicker ? (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 18,
                opacity: numberEnter,
                transform: `translate3d(0, ${((1 - numberEnter) * 16).toFixed(2)}px, 0)`,
              }}
            >
              {number ? (
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    padding: "8px 22px 4px",
                    borderRadius: 16,
                    background: accent,
                    color: onAccent,
                    fontFamily: displayFontCss(design),
                    fontWeight: 400,
                    fontSize: Math.round(design.type.title * 0.86),
                    lineHeight: 1.08,
                    letterSpacing: "0.02em",
                    transform: `scale(${(0.74 + 0.26 * numberPop).toFixed(4)})`,
                    transformOrigin: "50% 50%",
                  }}
                >
                  {number}
                </span>
              ) : null}
              {kicker ? (
                <span
                  style={{
                    fontFamily: textFontCss(design),
                    fontWeight: 800,
                    fontSize: design.type.overline,
                    letterSpacing: "0.16em",
                    textTransform: "uppercase",
                    lineHeight: 1.1,
                    color: paperMode ? design.colors.muted : accent,
                  }}
                >
                  {kicker}
                </span>
              ) : null}
            </div>
          ) : null}

          {titleNode}

          {title ? (
            <div
              style={{
                width: 124,
                height: 10,
                borderRadius: 999,
                background: accent,
                marginTop: -8,
                transform: `scaleX(${underlineEnter.toFixed(4)})`,
                transformOrigin: "0% 50%",
              }}
            />
          ) : null}

          {subtitle ? (
            <div
              style={{
                maxWidth: innerWidth * 0.94,
                fontFamily: textFontCss(design),
                fontWeight: 800,
                fontSize: Math.round(design.type.body * 0.74),
                lineHeight: 1.2,
                letterSpacing: "-0.01em",
                color: mutedFg,
                opacity: subtitleEnter,
                transform: `translate3d(0, ${((1 - subtitleEnter) * 18).toFixed(2)}px, 0)`,
              }}
            >
              {subtitle}
            </div>
          ) : null}

          {items.length ? (
            <div
              style={{
                width: "100%",
                marginTop: 8,
                display: "flex",
                flexDirection: "column",
                gap: 14,
              }}
            >
              {items.map((item, idx) => {
                const revealP = enterProgress(t, item.t, timing.inS, timing.ease);
                const rowFade = enterProgress(
                  t,
                  item.t,
                  Math.max(0.12, timing.fastS * 0.9),
                  timing.ease,
                );
                const badgePop = springPop(t, item.t, fps, {
                  damping: 13,
                  stiffness: 190,
                  mass: 0.65,
                });
                const isActive = idx === latestIndex || item.emphasis;
                const rowVisible = t >= item.t - 0.0005;
                return (
                  <div
                    key={item.key}
                    data-motion-item={item.slot}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 22,
                      padding: "18px 22px",
                      borderRadius: 20,
                      background: isActive
                        ? withAlpha(accent, 0.18)
                        : withAlpha(fg, paperMode ? 0.05 : 0.07),
                      border: `1.5px solid ${
                        isActive ? withAlpha(accent, 0.45) : withAlpha(fg, 0.08)
                      }`,
                      boxSizing: "border-box",
                      opacity: rowVisible ? rowFade : 0,
                      transform: `translate3d(${((1 - revealP) * -40).toFixed(2)}px, 0, 0)`,
                    }}
                  >
                    <span
                      style={{
                        width: 52,
                        height: 52,
                        flex: "0 0 auto",
                        borderRadius: 999,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        background: isActive ? accent : withAlpha(fg, 0.12),
                        color: isActive ? onAccent : fg,
                        fontFamily: textFontCss(design),
                        fontWeight: 800,
                        fontSize: 23,
                        fontVariantNumeric: "tabular-nums",
                        transform: `scale(${(0.7 + 0.3 * badgePop).toFixed(4)})`,
                      }}
                    >
                      {String(idx + 1).padStart(2, "0")}
                    </span>
                    <span
                      style={{
                        minWidth: 0,
                        fontFamily: textFontCss(design),
                        fontWeight: 800,
                        fontSize: Math.min(42, Math.round(design.type.body * 0.8)),
                        lineHeight: 1.14,
                        letterSpacing: "-0.01em",
                        color: fg,
                      }}
                    >
                      {item.label}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
