import React from "react";
import { TH1Composition } from "./TH1Composition";
import { TH2Composition } from "./TH2Composition";
import { TH3Composition } from "./TH3Composition";
import { FacelessComposition } from "./FacelessComposition";
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  Video,
  useCurrentFrame,
  useRemotionEnvironment,
  useVideoConfig,
} from "remotion";
import {
  CAPTION_BOTTOM_PX,
  CAPTION_SIDE_PX,
  STAGE_H,
  STAGE_W,
  activeMatteRangeForTime,
  activeSegment,
  captionStyleFor,
  clamp,
  cropForTrack,
  effectiveLayersForDocument,
  evaluateCaptionTransform,
  evaluateHeroTransform,
  evaluateStageFx,
  gradeFilterForDocument,
  heroFontSizePx,
  heroParallaxScale,
  heroStyleFor,
  isLayerBaked,
  lufsToGain,
  matchingMatteForHero,
  matteSourceForRange,
  panelCropStyle,
  panelsForSegment,
  resolveCutaways,
} from "./edit-math";
import { EditGraphicsLayer } from "./EditGraphicsLayer";
import {
  CaptionKinetic,
  FacelessCanvas,
  GradeOverlay,
  MotionTemplatesLayer,
  OpeningEffect,
  openingZoomAt,
  isNightfallDesign,
  resolveMotionDesign,
  useMotionFonts,
} from "./templates";
import { NightfallBackdrop } from "./templates/nightfall/NightfallBackdrop";
import { borderCss } from "./templates/nightfall/theme";
import { modeEnvelopeAt, videoStageGeometry } from "./templates/video-mode";
import type { EditMotionCue, RelatiVEditProps } from "./types";

import { MotionAccent } from "./library";
import { CreativeFinish } from "./CreativeFinish";

export const RelatiVEditComposition: React.FC<RelatiVEditProps> = (props) => {
  const overrides = props.doc.meta?.style_overrides;
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  if (!overrides?.creative || !Array.isArray(overrides.library_cues)) return <BaseEdit {...props} />;

  const { creative, library_cues: cues, th1, th2, th3, faceless } = overrides;
  const speech = (th1 ?? th2 ?? th3 ?? faceless)?.words;
  const cue = cues.find(c => frame >= Math.round(c.start * fps) && frame < Math.round(c.end * fps));
  const split = th2?.runs?.some(run =>
    run.layout === "podcast_split" && frame / fps >= run.t0 && frame / fps < run.t1
  );
  const offset = faceless?.mode === "editorial_collage" ? 405 : th1 ? -70 : split ? -230 : 0;
  return <AbsoluteFill data-riv-finish="true">
    <BaseEdit {...props} />
    {cue && <div style={{
      position: "absolute", inset: 0, width: 1080, height: 1920, transformOrigin: "top left",
      transform: `scale(${width / 1080},${height / 1920}) translateY(${offset}px)`,
    }}>
      <MotionAccent id={cue.id} text={cue.text} color={cue.color} fps={fps}
        frame={frame - Math.round(cue.start * fps)}
        duration={Math.max(1, Math.round(cue.end * fps) - Math.round(cue.start * fps))} />
    </div>}
    <CreativeFinish creative={creative} cues={cues} speech={speech} muted={!!props.muted} />
  </AbsoluteFill>;
};

const BaseEdit: React.FC<RelatiVEditProps> = (props) => {
  const overrides = props.doc.meta?.style_overrides;
  const plan = overrides?.th1;
  if (plan?.style === "TH1" && plan.runs?.length) {
    return <TH1Composition {...props} plan={plan}/>;
  }
  const th2Plan = overrides?.th2;
  if (th2Plan?.style === "TH2" && th2Plan.runs?.length) {
    return <TH2Composition {...props} plan={th2Plan}/>;
  }
  const th3Plan = overrides?.th3;
  if (th3Plan?.style === "TH3" && th3Plan.runs?.length) {
    return <TH3Composition {...props} plan={th3Plan}/>;
  }
  const facelessPlan = overrides?.faceless;
  if (facelessPlan?.style === "FACELESS" && facelessPlan.runs?.length) {
    return <FacelessComposition {...props} plan={facelessPlan}/>;
  }
  return <StandardComposition {...props}/>;
};

const StandardComposition: React.FC<RelatiVEditProps> = ({
  doc,
  sourceSrc,
  posterSrc,
  styleId,
  layers,
  sfxUrls,
  matteUrls,
  brollUrls,
  brollCutaways,
  imageUrls,
  muted = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const env = useRemotionEnvironment();
  const MediaVideo = env.isRendering ? OffthreadVideo : Video;

  const styleOverrides = doc.meta?.style_overrides;
  const rawMotionDesign = styleOverrides?.motion_design;
  const motionDesign = resolveMotionDesign(rawMotionDesign);
  const motionCues: EditMotionCue[] = Array.isArray(styleOverrides?.motion_cues)
    ? styleOverrides.motion_cues.filter(
        (cue): cue is EditMotionCue => Boolean(cue && typeof cue === "object"),
      )
    : [];
  const hasMotionDesign = Boolean(rawMotionDesign);
  const hasMotionCues = motionCues.length > 0;
  const useMotionSystem = hasMotionDesign || hasMotionCues;
  useMotionFonts(motionDesign, useMotionSystem);
  const nightfallDesign = isNightfallDesign(motionDesign);

  const t = frame / Math.max(1, fps);
  const effectiveLayers = effectiveLayersForDocument(doc, layers);
  const showLayout = effectiveLayers.layout;
  const showCaptions = effectiveLayers.captions;
  const showHero = effectiveLayers.hero;
  const showFx = effectiveLayers.fx;
  const showSfx = effectiveLayers.sfx;

  const effectiveStyleId =
    styleId || (doc.meta?.style_overrides?.style as string | undefined) || doc.style || "hormozi";
  const heroCfg = heroStyleFor(effectiveStyleId);

  const facelessFlag =
    Boolean((styleOverrides as Record<string, unknown> | undefined)?.faceless) ||
    motionDesign.faceless ||
    motionDesign.canvas === "paper";
  const facelessMode =
    hasMotionDesign && (facelessFlag || (!sourceSrc && !posterSrc));
  const hideBaseVideo = facelessMode && motionDesign.canvas === "paper";

  const segment = activeSegment(doc, t);
  const panels = showLayout && !hideBaseVideo
    ? panelsForSegment(segment)
    : !showLayout && !hideBaseVideo
      ? [
          {
            slot: 0,
            x: 0,
            y: 0,
            width: STAGE_W,
            height: STAGE_H,
            cropTrack: 0,
            mode: "contain" as const,
            fullFrame: true,
          },
        ]
      : [];
  const activeGrade = showLayout && !hideBaseVideo ? gradeFilterForDocument(doc) : undefined;
  const stageFx = showFx ? evaluateStageFx(doc.fx || [], t) : { scale: 1, x: 0, y: 0, rotation: 0 };
  const parallax = showHero ? heroParallaxScale(doc, t, heroCfg) : 1;
  const openingZoom = hasMotionDesign ? openingZoomAt(motionDesign, t) : 1;
  const stageScale = stageFx.scale * parallax * openingZoom;

  const cutaways =
    layers?.layout === false || isLayerBaked(doc, "broll")
      ? []
      : resolveCutaways(doc, brollCutaways);
  const activeCaptions = showCaptions
    ? (doc.captions || []).filter((c) => t >= c.t0 - 0.001 && t < c.t1)
    : [];
  const activeHeroes = showHero
    ? (doc.hero_text || []).filter(
        (h) => h.enabled !== false && t >= h.t0 - 0.001 && t < h.t1,
      )
    : [];

  const behindCues = motionCues.filter(
    (cue) =>
      cue.template === "behind_head" &&
      String(cue.placement || "") === "behind_head",
  );
  const behindActiveNow = behindCues.some(
    (cue) => t >= Number(cue.t0) - 0.001 && t < Number(cue.t1) + 0.001,
  );
  const activeMatteRange = behindActiveNow ? activeMatteRangeForTime(doc, t) : null;
  const activeMatteSrc = matteSourceForRange(activeMatteRange, matteUrls);
  const behindStageActive = Boolean(behindActiveNow && activeMatteRange && activeMatteSrc);
  const overlayCues = behindStageActive
    ? motionCues.filter((cue) => !behindCues.includes(cue))
    : motionCues;
  // v4 video modes apply to the Nightfall system; other themes keep their
  // legacy full-bleed + paper template behavior even if cues carry video_mode.
  // Missing video_mode values are derived (fullscreen -> hidden, overlays -> inset).
  const videoModeSystem = hasMotionCues && nightfallDesign;
  const modeEnvelope = videoModeSystem
    ? modeEnvelopeAt(overlayCues, t)
    : { cover: 0, inset: 0 };
  const stageGeom = videoStageGeometry(
    modeEnvelope,
    motionDesign.layout.video_inset,
    STAGE_W,
    STAGE_H,
  );
  const stageBorderColor = borderCss(motionDesign);
  const stageInsetActive = modeEnvelope.inset > 0.001;
  const behindMatteCoveredByHero = behindStageActive
    ? activeHeroes.some((hero) => {
        const heroMatte = matchingMatteForHero(doc, hero);
        return Boolean(
          heroMatte &&
            activeMatteRange &&
            Math.abs(heroMatte.t0 - activeMatteRange.t0) < 0.001 &&
            (heroMatte.content_hash || "") === (activeMatteRange.content_hash || ""),
        );
      })
    : false;

  return (
    <AbsoluteFill
      style={{
        width: STAGE_W,
        height: STAGE_H,
        overflow: "hidden",
        background: nightfallDesign
          ? `linear-gradient(176deg, ${motionDesign.colors.paper} 0%, #0A1230 52%, #050814 100%)`
          : facelessMode
            ? `linear-gradient(145deg, ${motionDesign.colors.surface} 0%, ${motionDesign.colors.paper} 58%, #EDE6D7 100%)`
            : "radial-gradient(circle at 50% 45%, #1c2232 0%, #10131c 62%, #0b0e15 100%)",
      }}
    >
      {nightfallDesign ? (
        <div style={{ position: "absolute", inset: 0, zIndex: 0 }}>
          <NightfallBackdrop
            design={motionDesign}
            t={t}
            frame={frame}
            variant={modeEnvelope.inset > 0.05 || modeEnvelope.cover > 0.05 ? "inset" : "base"}
          />
        </div>
      ) : facelessMode ? (
        <FacelessCanvas design={motionDesign} t={t} frame={frame} />
      ) : null}
      {/* Master camera stage (crop panels + FX + hero/cutout layers) */}
      <div
        data-video-mode={modeEnvelope.cover > 0.999 ? "hidden" : stageInsetActive ? "inset" : "full"}
        style={{
          position: "absolute",
          inset: 0,
          overflow: "hidden",
          zIndex: 2,
          transformOrigin: "50% 50%",
          transform: `translate3d(${stageFx.x.toFixed(2)}px, ${(
            stageFx.y + stageGeom.offsetY
          ).toFixed(2)}px, 0) rotate(${stageFx.rotation.toFixed(3)}deg) scale(${(
            stageScale * stageGeom.scale
          ).toFixed(4)})`,
          opacity: stageGeom.opacity,
          visibility: stageGeom.hidden ? "hidden" : "visible",
          borderRadius: stageGeom.radiusPx > 0.01 ? stageGeom.radiusPx : undefined,
          backgroundColor: stageInsetActive ? "#050814" : undefined,
          boxShadow: stageInsetActive
            ? `0 0 0 ${stageGeom.borderPx.toFixed(2)}px ${stageBorderColor}, 0 ${Math.round(
                46 / Math.max(0.2, stageGeom.scale),
              )}px ${Math.round(110 / Math.max(0.2, stageGeom.scale))}px rgba(0, 0, 0, ${(
                0.55 * modeEnvelope.inset
              ).toFixed(3)})`
            : undefined,
        }}
      >
        {/* Layout Video Panels */}
        {panels.map((panel, index) => {
            const crop = panel.fullFrame
              ? { x: 0, y: 0, w: 1, h: 1 }
              : cropForTrack(segment?.crops?.[panel.cropTrack], t, segment ?? undefined);
            const pStyle = panelCropStyle(panel, crop);
            const combinedFilter = pStyle.filter
              ? activeGrade
                ? `${pStyle.filter} ${activeGrade}`
                : pStyle.filter
              : activeGrade;
            const audiblePanel = index === 0 && !muted;

            return (
              <div
                key={`panel-${index}-${panel.slot}-${panel.mode}`}
                style={{
                  position: "absolute",
                  left: panel.x,
                  top: panel.y,
                  width: panel.width,
                  height: panel.height,
                  overflow: "hidden",
                  zIndex: panel.mode === "cover-blur" ? 1 : 2,
                }}
              >
                {sourceSrc ? (
                  <MediaVideo
                    src={sourceSrc}
                    muted={!audiblePanel}
                    volume={audiblePanel ? 1 : 0}
                    style={{
                      position: "absolute",
                      left: pStyle.left,
                      top: pStyle.top,
                      width: pStyle.width,
                      height: pStyle.height,
                      maxWidth: "none",
                      maxHeight: "none",
                      objectFit: pStyle.objectFit,
                      filter: combinedFilter,
                      opacity: pStyle.opacity ?? 1,
                    }}
                  />
                ) : posterSrc ? (
                  <img
                    src={posterSrc}
                    alt=""
                    style={{
                      position: "absolute",
                      left: pStyle.left,
                      top: pStyle.top,
                      width: pStyle.width,
                      height: pStyle.height,
                      maxWidth: "none",
                      maxHeight: "none",
                      objectFit: pStyle.objectFit,
                      filter: combinedFilter,
                    }}
                  />
                ) : null}
              </div>
            );
          })}

        {/* B-roll cutaway overlays (keep A-roll voice track continuous) */}
        {cutaways.map((cutaway, idx) => {
          // The document contains asset identifiers. Only the backend's resolved
          // map can authorize a media URL for the headless browser.
          const resolvedSrc = brollUrls?.[cutaway.src] || brollUrls?.[cutaway.id || ""];
          if (!resolvedSrc) return null;
          const fromFrame = Math.max(0, Math.round(cutaway.t0 * fps));
          const spanSec = Math.max(0.2, cutaway.t1 - cutaway.t0);
          const durationFrames = Math.max(1, Math.round(spanSec * fps));
          const localT = t - cutaway.t0;
          const fadeSec = Math.min(0.16, spanSec * 0.25);
          const alpha =
            localT < 0 || t >= cutaway.t1
              ? 0
              : Math.min(
                  clamp(localT / Math.max(0.04, fadeSec), 0, 1),
                  clamp((cutaway.t1 - t) / Math.max(0.04, fadeSec), 0, 1),
                );
          const isPip = cutaway.mode === "pip";

          return (
            <Sequence
              key={`broll-${idx}-${cutaway.t0}`}
              from={fromFrame}
              durationInFrames={durationFrames}
            >
              <div
                style={{
                  position: "absolute",
                  left: isPip ? 68 : 0,
                  top: isPip ? 160 : 0,
                  width: isPip ? STAGE_W - 136 : STAGE_W,
                  height: isPip ? 640 : STAGE_H,
                  borderRadius: isPip ? 28 : 0,
                  overflow: "hidden",
                  opacity: alpha,
                  zIndex: 8,
                  boxShadow: isPip ? "0 24px 60px rgba(0,0,0,0.55)" : undefined,
                  border: isPip ? "2px solid rgba(255,255,255,0.18)" : undefined,
                  backgroundColor: "#000",
                }}
              >
                <MediaVideo
                  src={resolvedSrc}
                  muted={cutaway.muted ?? true}
                  volume={cutaway.muted === false && !muted ? 0.65 : 0}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    filter: activeGrade,
                  }}
                />
              </div>
            </Sequence>
          );
        })}

        {/* Motion v3 matte-gated backdrop layer: plays behind the speaker */}
        {behindStageActive ? (
          <MotionTemplatesLayer
            cues={behindCues}
            design={motionDesign}
            t={t}
            fps={fps}
            mode="stage"
            imageUrls={imageUrls}
          />
        ) : null}

        {/* Hero text behind subject */}
        {activeHeroes.map((hero, idx) => {
          const span = Math.max(0.1, hero.t1 - hero.t0);
          const motion = evaluateHeroTransform(hero.anim, t - hero.t0, span, heroCfg);
          const text = heroCfg.uppercase ? hero.word.toUpperCase() : hero.word;
          const color = heroCfg.fill[(hero.color_idx ?? 0) % heroCfg.fill.length] || "#FFE600";
          const fontSize = heroFontSizePx(text, hero.width_pct ?? 90, heroCfg.maxFontSize);
          return (
            <div
              key={`hero-${idx}-${hero.t0}`}
              style={{
                position: "absolute",
                inset: 0,
                zIndex: 10,
                pointerEvents: "none",
              }}
            >
              <div
                style={{
                  position: "absolute",
                  left: `${hero.x_pct ?? 50}%`,
                  top: `${hero.y_pct ?? 35}%`,
                  transform: `translate(-50%, -50%) translate3d(${motion.x.toFixed(1)}px, ${motion.y.toFixed(1)}px, 0) scale(${motion.scale.toFixed(4)})`,
                  opacity: motion.opacity,
                  filter: motion.blurPx > 0.1 ? `blur(${motion.blurPx.toFixed(1)}px)` : undefined,
                  fontFamily: heroCfg.fontFamily,
                  fontWeight: heroCfg.fontWeight,
                  fontSize,
                  lineHeight: 0.85,
                  whiteSpace: "nowrap",
                  color,
                  textShadow: heroCfg.glow,
                  WebkitTextStroke:
                    heroCfg.outlineWidth > 0
                      ? `${heroCfg.outlineWidth}px ${heroCfg.outline}`
                      : undefined,
                }}
              >
                {text}
              </div>
            </div>
          );
        })}

        {/* Subject cutout layer sitting ABOVE hero text for occlusion */}
        {activeHeroes.map((hero, idx) => {
          const matte = matchingMatteForHero(doc, hero);
          if (!matte) return null;
          const matteSrc = matteUrls?.[matte.cutout_path || ""] ||
            matteUrls?.[matte.proxy_path || ""] || matteUrls?.[matte.content_hash || ""];
          if (!matteSrc) return null;
          const fromFrame = Math.max(0, Math.round(matte.t0 * fps));
          const durationFrames = Math.max(1, Math.round((matte.t1 - matte.t0) * fps));
          return (
            <Sequence
              key={`matte-${idx}-${matte.t0}`}
              from={fromFrame}
              durationInFrames={durationFrames}
            >
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  zIndex: 20,
                  pointerEvents: "none",
                }}
              >
                <OffthreadVideo
                  src={matteSrc}
                  transparent
                  muted
                  volume={0}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "fill",
                    filter: `drop-shadow(${heroCfg.subjectShadow})`,
                  }}
                />
              </div>
            </Sequence>
          );
        })}

        {/* Speaker cutout for behind_head backdrops when no hero already draws it */}
        {behindStageActive && activeMatteRange && activeMatteSrc && !behindMatteCoveredByHero ? (
          <Sequence
            key={`behind-matte-${activeMatteRange.t0}`}
            from={Math.max(0, Math.round(activeMatteRange.t0 * fps))}
            durationInFrames={Math.max(
              1,
              Math.round((activeMatteRange.t1 - activeMatteRange.t0) * fps),
            )}
          >
            <div
              style={{
                position: "absolute",
                inset: 0,
                zIndex: 20,
                pointerEvents: "none",
              }}
            >
              <OffthreadVideo
                src={activeMatteSrc}
                transparent
                muted
                volume={0}
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "fill",
                  filter: `drop-shadow(${heroCfg.subjectShadow})`,
                }}
              />
            </div>
          </Sequence>
        ) : null}
      </div>

      {/* Opaque Nightfall cover for hidden scenes: fades out the live video
          stage over ~220ms so no ghost/dimmed speaker is ever visible behind
          full-screen scenes. */}
      {nightfallDesign && modeEnvelope.cover > 0.001 ? (
        <div
          data-nightfall-cover
          style={{
            position: "absolute",
            inset: 0,
            zIndex: 6,
            opacity: modeEnvelope.cover,
            pointerEvents: "none",
          }}
        >
          <NightfallBackdrop design={motionDesign} t={t} frame={frame} variant="scene" />
        </div>
      ) : null}

      {/* Motion film finish: subtle vignette + grain over the footage / canvas */}
      {hasMotionDesign && (showLayout || facelessMode) ? (
        <GradeOverlay design={motionDesign} frame={frame} />
      ) : null}

      {/* Catalog graphic cues: above the person, below captions, outside camera FX.
          Motion v2 documents ignore the legacy graphics layer to avoid duplicates. */}
      {!useMotionSystem && !isLayerBaked(doc, "graphics") && (
        <EditGraphicsLayer doc={doc} t={t} styleId={effectiveStyleId} />
      )}

      {/* Motion hidden templates (hook flash, big number, list, comparison, …) */}
      {hasMotionCues && overlayCues.length > 0 ? (
        <MotionTemplatesLayer
          cues={overlayCues}
          design={motionDesign}
          t={t}
          fps={fps}
          imageUrls={imageUrls}
        />
      ) : null}

      {/* Motion v2 continuous caption lane */}
      {hasMotionDesign ? (
        <CaptionKinetic
          captions={doc.captions || []}
          design={motionDesign}
          t={t}
          show={showCaptions}
        />
      ) : null}

      {/* Captions safe zone (unshaken so typography stays razor-sharp) */}
      {showCaptions &&
        !hasMotionDesign &&
        activeCaptions.map((caption, cIdx) => {
          const style = captionStyleFor(caption, effectiveStyleId);
          const span = Math.max(0.1, caption.t1 - caption.t0);
          const motion = evaluateCaptionTransform(caption.anim, t - caption.t0, span);
          const topStyle =
            caption.y_pct !== undefined
              ? { top: `${caption.y_pct}%`, transform: "translateY(-50%)" }
              : { bottom: CAPTION_BOTTOM_PX };

          return (
            <div
              key={`cap-${cIdx}-${caption.t0}`}
              style={{
                position: "absolute",
                left: CAPTION_SIDE_PX,
                right: CAPTION_SIDE_PX,
                zIndex: 30,
                display: "flex",
                justifyContent: "center",
                pointerEvents: "none",
                ...topStyle,
              }}
            >
              <div
                style={{
                  display: "inline-flex",
                  flexWrap: "wrap",
                  justifyContent: "center",
                  alignItems: "baseline",
                  gap: "10px 18px",
                  maxWidth: STAGE_W - CAPTION_SIDE_PX * 2,
                  padding: caption.pill_bg ? "14px 26px" : "4px 8px",
                  borderRadius: caption.pill_bg ? 20 : 0,
                  background: caption.pill_bg ? "rgba(8, 10, 14, 0.78)" : "transparent",
                  opacity: motion.opacity,
                  filter: motion.blurPx > 0.1 ? `blur(${motion.blurPx.toFixed(1)}px)` : undefined,
                  transform: `translate3d(${motion.x.toFixed(1)}px, ${motion.y.toFixed(1)}px, 0) scale(${motion.scale.toFixed(4)})`,
                  textAlign: "center",
                }}
              >
                {caption.words.map((word, wIdx) => {
                  const isEmphasis = (caption.emphasis || []).includes(wIdx);
                  const isActiveWord = t >= word.t0 - 0.02 && t <= word.t1 + 0.04;
                  const label = style.uppercase ? word.w.toUpperCase() : word.w;
                  const wordScale = isActiveWord ? 1.08 : 1;

                  return (
                    <span
                      key={`w-${wIdx}-${word.w}`}
                      style={{
                        display: "inline-block",
                        fontFamily: style.fontFamily,
                        fontWeight: style.fontWeight,
                        fontSize: style.fontSize,
                        lineHeight: 1.06,
                        letterSpacing: "-0.02em",
                        color: isEmphasis
                          ? style.emphasisColor
                          : isActiveWord
                            ? style.emphasisColor
                            : style.color,
                        WebkitTextStroke: style.stroke,
                        paintOrder: "stroke fill",
                        textShadow: style.textShadow,
                        transform: `scale(${wordScale})`,
                      }}
                    >
                      {label}
                    </span>
                  );
                })}
              </div>
            </div>
          );
        })}

      {/* Opening flash (~4 frames) + master stage zoom (1.15 → 1.0) */}
      {hasMotionDesign ? <OpeningEffect design={motionDesign} t={t} /> : null}

      {/* SFX Audio Track */}
      {showSfx &&
        !muted &&
        (doc.sfx || []).map((cue, idx) => {
          const url = sfxUrls?.[cue.id];
          if (!url) return null;
          const fromFrame = Math.max(0, Math.round(cue.t * fps));
          return (
            <Sequence key={`sfx-${idx}-${cue.id}-${cue.t}`} from={fromFrame} durationInFrames={fps * 2}>
              <Audio src={url} volume={lufsToGain(cue.lufs ?? -16)} />
            </Sequence>
          );
        })}
    </AbsoluteFill>
  );
};
