import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditMotionCue } from "../../types";
import type { ResolvedMotionDesign } from "../tokens";
import { cueAccent, cueTiming, enterProgress, exitAlpha, withAlpha } from "../tokens";
import { isOpeningHookCue } from "../video-mode";
import { clamp01, slotText } from "../motion-math";
import { NightfallBackdrop } from "./NightfallBackdrop";
import { PhoneMockup } from "./PhoneMockup";
import { FloatingMiniCards } from "./FloatingMiniCards";
import { FloatingPictureCards } from "./FloatingPictureCards";
import { pictureIds, usePictureUrls } from "../PictureAssets";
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
  fitHeadlineSize,
  glassCardStyle,
  nfDisplay,
  nfText,
  nightfallPalette,
  overlineStyle,
  wrapHeadline,
} from "./theme";

function titleCaseFallback(text: string): string {
  const raw = String(text || "").trim();
  if (!raw) return "";
  // Keep intentional casing unless the slot is ALL CAPS.
  if (raw === raw.toUpperCase() && /[A-Z]{2,}/.test(raw)) {
    return raw
      .toLowerCase()
      .replace(/\b[a-z]/g, (c) => c.toUpperCase());
  }
  return raw;
}

/**
 * Nightfall `hook_flash`:
 * - opening cue: opaque full-screen hero (eyebrow pill, tight title-case Inter
 *   ExtraBold headline, muted support line, glossy phone mockup, 4 floating
 *   mini cards, micro footer ticks).
 * - mid-clip cue: compact glass card in the top zone above the inset video.
 */
export const NightfallHookFlash: React.FC<{
  cue: EditMotionCue;
  design: ResolvedMotionDesign;
  t: number;
  fps?: number;
}> = ({ cue, design, t, fps = 30 }) => {
  const slots = cue.slots || {};
  const urls = usePictureUrls();
  const hasPictures = pictureIds(urls).length > 0;
  const opening = isOpeningHookCue(cue);
  const p = nightfallPalette(design);
  const timing = cueTiming(design, cue);
  const accent = cueAccent(cue, design);
  const kicker = slotText(slots, ["kicker", "overline", "eyebrow", "label"]);
  const rawHeadline = slotText(slots, ["headline", "title", "text", "value", "word"]);
  const subtitle = slotText(slots, ["subtitle", "sub", "body", "tagline", "caption", "detail"]);

  if (opening) {
    const headline = titleCaseFallback(rawHeadline) || "Remember the promise";
    const eyebrow = (kicker || "Product concept").toUpperCase();
    const support = subtitle || "Remember the promise.";
    const wordmark = slotText(slots, ["wordmark", "brand", "app", "name"]) || "YETA";
    const phoneTagline =
      slotText(slots, ["phone_tagline", "promise", "phone_headline"]) || "Remember the promise";
    const miniLabels = [1, 2, 3, 4].map((i) =>
      slotText(slots, [`chip_${i}`, `item_${i}`, `mini_${i}`, `mini_card_${i}`]),
    );

    const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
    const sceneEnter = enterProgress(t, cue.t0, Math.max(0.16, timing.fastS * 1.15), timing.ease);
    const alpha = Math.min(sceneEnter, exit);
    if (alpha <= 0.0005) return null;

    const W = design.layout.width;
    const H = design.layout.height;
    const marginX = design.layout.margin_x;
    const contentEnter = enterProgress(t, cue.t0 + 0.04, timing.inS, timing.ease);
    const pillEnter = enterProgress(t, cue.t0 + 0.02, timing.fastS, timing.ease);
    const supportEnter = enterProgress(t, cue.t0 + 0.26, timing.inS, timing.ease);
    const microEnter = enterProgress(t, cue.t0 + 0.4, timing.inS, timing.ease);
    const phoneEnter = enterProgress(t, cue.t0 + 0.14, 0.5, timing.ease);
    const cardsEnter = enterProgress(t, cue.t0 + 0.28, 0.48, timing.ease);
    const footerEnter = enterProgress(t, cue.t0 + 0.42, 0.42, timing.ease);

    const maxHeadlineWidth = W - marginX * 2 - 24;
    let headlineSize = fitHeadlineSize(headline, maxHeadlineWidth, 74, 64, 2);
    if (headline.length <= 14) headlineSize = 76;
    let lines = wrapHeadline(headline, headlineSize, 880, "balanced");
    while (lines.length > 3 && headlineSize > 60) {
      headlineSize -= 3;
      lines = wrapHeadline(headline, headlineSize, 880, "balanced");
    }
    const headlineTop = 198;
    const lineHeightPx = Math.round(headlineSize * 1.06);
    const headlineBlock = lines.length * lineHeightPx;
    const supportTop = headlineTop + headlineBlock + 24;
    const microTop = supportTop + 82;

    return (
      <AbsoluteFill
        data-motion-template="hook_flash"
        data-anchor="nightfall_hero"
        style={{
          zIndex: 25,
          pointerEvents: "none",
          overflow: "hidden",
          opacity: alpha,
        }}
      >
        <NightfallBackdrop design={design} t={t} frame={Math.round(t * fps)} variant="hero" />

        <div
          style={{
            position: "absolute",
            inset: 0,
            transform: `translate3d(0, ${((1 - exit) * -18).toFixed(2)}px, 0) scale(${(
              1 -
              (1 - exit) * 0.016
            ).toFixed(4)})`,
            transformOrigin: "50% 46%",
          }}
        >
          {/* Eyebrow pill */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: 112,
              opacity: pillEnter,
              transform: `translate3d(0, ${((1 - pillEnter) * -14).toFixed(2)}px, 0)`,
            }}
          >
            <EyebrowPill design={design} label={eyebrow} icon="spark" tone="glass" />
          </div>

          {/* Top-right status chip */}
          <div
            style={{
              position: "absolute",
              right: marginX,
              top: 118,
              display: "inline-flex",
              alignItems: "center",
              gap: 9,
              padding: "9px 16px",
              borderRadius: 999,
              background: "rgba(10, 16, 38, 0.5)",
              border: "1px solid rgba(255,255,255,0.1)",
              ...nfText(design),
              fontSize: 16,
              letterSpacing: "0.02em",
              color: "rgba(226,233,255,0.74)",
              opacity: pillEnter,
              transform: `translate3d(0, ${((1 - pillEnter) * -12).toFixed(2)}px, 0)`,
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: 999,
                background: p.accent,
                boxShadow: `0 0 10px ${withAlpha(p.accent, 0.9)}`,
              }}
            />
            Idea · 01
          </div>

          {/* Headline */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: headlineTop,
              width: Math.min(920, W - marginX * 2),
              opacity: contentEnter > 0 ? 1 : 0,
            }}
          >
            <MaskedLines
              t={t}
              start={cue.t0 + 0.08}
              stagger={timing.staggerS}
              duration={Math.max(0.3, timing.inS)}
              ease={timing.ease}
              lines={lines}
              style={{
                ...nfDisplay(design),
                fontSize: headlineSize,
                lineHeight: 1.06,
                color: p.ink,
                textShadow: "0 12px 40px rgba(2, 5, 18, 0.55)",
              }}
            />
          </div>

          {/* Supporting micro line */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: supportTop,
              maxWidth: 840,
              display: "flex",
              alignItems: "flex-start",
              gap: 14,
              opacity: supportEnter,
              transform: `translate3d(0, ${((1 - supportEnter) * 16).toFixed(2)}px, 0)`,
            }}
          >
            <span
              style={{
                width: 34,
                height: 2,
                borderRadius: 999,
                marginTop: 17,
                background: `linear-gradient(90deg, ${p.accent}, ${withAlpha(p.accent, 0.35)})`,
                flex: "0 0 auto",
              }}
            />
            <span
              style={{
                ...nfText(design),
                fontSize: 27,
                lineHeight: 1.32,
                letterSpacing: "-0.012em",
                color: p.muted,
              }}
            >
              {support}
            </span>
          </div>

          {/* Micro feature row */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: microTop,
              display: "flex",
              alignItems: "center",
              gap: 12,
              opacity: microEnter,
              transform: `translate3d(0, ${((1 - microEnter) * 12).toFixed(2)}px, 0)`,
            }}
          >
            {[
              { icon: "bolt" as const, label: "Privacy-first" },
              { icon: "check" as const, label: "Voice-first" },
              { icon: "layers" as const, label: "Delivery ledger" },
            ].map((item) => (
              <span
                key={`hero-feature-${item.label}`}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "7px 13px 7px 9px",
                  borderRadius: 999,
                  background: "rgba(14, 22, 52, 0.46)",
                  border: "1px solid rgba(255,255,255,0.09)",
                  ...overlineStyle(design, "rgba(216, 225, 255, 0.72)"),
                  fontSize: 16,
                  letterSpacing: "0.13em",
                }}
              >
                <span
                  style={{
                    width: 22,
                    height: 22,
                    borderRadius: 999,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: withAlpha(p.accent2, 0.22),
                    color: "#CBD6FF",
                  }}
                >
                  <MicroIcon name={item.icon} size={12} />
                </span>
                {item.label}
              </span>
            ))}
          </div>

          {/* Phone mockup */}
          <PhoneMockup
            design={design}
            t={t}
            wordmark={wordmark}
            tagline={phoneTagline}
            enter={phoneEnter}
            style={{
              position: "absolute",
              left: (W - 424) / 2,
              top: 602,
              transform: `translate3d(0, ${((1 - exit) * 10).toFixed(2)}px, 0) scale(${(
                0.95 *
                (1 -
                  (1 - exit) * 0.012)
              ).toFixed(4)})`,
            }}
          />

          {/* Floating picture cards (real source frames) at depth; neutral glass fallback */}
          {hasPictures ? (
            <FloatingPictureCards design={design} t={t} start={cue.t0 + 0.22} />
          ) : (
            <FloatingMiniCards design={design} t={t} labels={miniLabels} enter={cardsEnter} />
          )}

          {/* Micro footer row */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              right: marginX,
              top: H - 166,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              opacity: footerEnter * 0.94,
              transform: `translate3d(0, ${((1 - footerEnter) * 12).toFixed(2)}px, 0)`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <BrandMark design={design} size={30} />
              <span style={{ ...overlineStyle(design, "rgba(196, 207, 244, 0.62)"), fontSize: 16, letterSpacing: "0.2em" }}>
                RelatiV Studio
              </span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
              <DotGrid cols={5} rows={2} gap={12} opacity={0.45} />
              <span style={{ ...nfText(design), fontSize: 15, letterSpacing: "0.14em", color: "rgba(196,207,244,0.55)", fontVariantNumeric: "tabular-nums" }}>
                01 — 04
              </span>
              <IndexTicks count={4} active={0} accent={p.accent2} inactive="rgba(244,246,255,0.2)" />
            </div>
          </div>

          {/* Thin side micro ruler */}
          <div
            style={{
              position: "absolute",
              left: marginX,
              top: 600,
              display: "flex",
              flexDirection: "column",
              gap: 8,
              opacity: 0.5 * footerEnter,
            }}
          >
            {Array.from({ length: 7 }).map((_, i) => (
              <span
                key={`hero-ruler-${i}`}
                style={{
                  width: i === 2 ? 20 : 10,
                  height: 2,
                  borderRadius: 999,
                  background: i === 2 ? p.accent2 : "rgba(244,246,255,0.28)",
                }}
              />
            ))}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  // ---- Mid-clip compact card (inset top zone) ----
  const midHeadline = titleCaseFallback(rawHeadline) || titleCaseFallback(kicker);
  if (!midHeadline) return null;
  const midKicker = rawHeadline ? kicker : "";
  const enter = enterProgress(t, cue.t0, timing.inS, timing.ease);
  const exit = exitAlpha(t, cue.t1, timing.outS, timing.exitEase);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.0005) return null;

  const cardMaxWidth = 640;
  const innerWidth = cardMaxWidth - 68;
  let titleSize = midHeadline.length > 46 ? 46 : 52;
  let lines = wrapHeadline(midHeadline, titleSize, innerWidth, "balanced");
  while (lines.length > 3 && titleSize > 40) {
    titleSize -= 2;
    lines = wrapHeadline(midHeadline, titleSize, innerWidth, "balanced");
  }
  const top = Math.max(104, design.layout.safe_top + 12);

  return (
    <div
      data-motion-template="hook_flash"
      data-anchor="nightfall_inset"
      style={{
        position: "absolute",
        left: design.layout.margin_x,
        top,
        zIndex: 25,
        pointerEvents: "none",
        maxWidth: cardMaxWidth,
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
          maxWidth: cardMaxWidth,
          padding: "24px 32px 28px 34px",
          overflow: "hidden",
          transform: `translate3d(0, ${((1 - enter) * 24 + (1 - exit) * -12).toFixed(2)}px, 0) scale(${(
            0.95 +
            0.05 * enter
          ).toFixed(4)})`,
          transformOrigin: "0% 50%",
        }}
      >
        <GlassSheen accent={accent} width="38%" style={{ left: "6%" }} />
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 18,
            bottom: 18,
            width: 3,
            borderRadius: 999,
            background: `linear-gradient(180deg, ${accent}, ${withAlpha(p.accent2, 0.5)})`,
            opacity: 0.9,
          }}
        />
        {midKicker ? (
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "6px 13px 6px 10px",
              borderRadius: 999,
              background: withAlpha(p.accent2, 0.16),
              border: `1px solid ${withAlpha(p.accent2, 0.34)}`,
              ...overlineStyle(design, "rgba(226,233,255,0.88)"),
              fontSize: 17,
              letterSpacing: "0.14em",
              marginBottom: 14,
              opacity: enter,
            }}
          >
            <span style={{ width: 7, height: 7, borderRadius: 999, background: p.accent, boxShadow: `0 0 8px ${p.accent}` }} />
            {midKicker.toUpperCase()}
          </div>
        ) : null}
        <MaskedLines
          t={t}
          start={cue.t0 + 0.05}
          stagger={timing.staggerS}
          duration={Math.max(0.26, timing.inS)}
          ease={timing.ease}
          lines={lines}
          style={{
            ...nfDisplay(design),
            fontSize: titleSize,
            lineHeight: 1.08,
            color: p.ink,
          }}
        />
        {subtitle ? (
          <div
            style={{
              marginTop: 12,
              display: "flex",
              alignItems: "center",
              gap: 10,
              ...nfText(design),
              fontSize: 23,
              lineHeight: 1.3,
              color: p.muted,
              opacity: enterProgress(t, cue.t0 + 0.16, timing.inS, timing.ease),
            }}
          >
            <span style={{ width: 18, height: 2, borderRadius: 999, background: p.accent2 }} />
            {subtitle}
          </div>
        ) : null}
        <div
          style={{
            position: "absolute",
            right: 18,
            top: 18,
            display: "flex",
            alignItems: "center",
            gap: 5,
            opacity: 0.55,
          }}
        >
          {[0, 1, 2].map((i) => (
            <span key={`hook-corner-${i}`} style={{ width: 4, height: 4, borderRadius: 999, background: "rgba(244,246,255,0.45)" }} />
          ))}
        </div>
      </div>
    </div>
  );
};

