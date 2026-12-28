import { EditGraphicsLayer } from "./EditGraphicsLayer";
import React from "react";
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
  activeFaceSample,
  activeSegment,
  captionStyleFor,
  clamp,
  computeCaptionBox,
  cropForTrack,
  effectiveStudioLayers,
  documentGraphics,
  evaluateCaptionTransform,
  evaluateHeroTransform,
  evaluateStageFx,
  gradeFilterForDocument,
  heroFontSizePx,
  heroParallaxScale,
  heroStyleFor,
  lufsToGain,
  matchingMatteForHero,
  panelCropStyle,
  panelsForSegment,
  platformSafeZonePx,
  resolveCutaways,
  resolveMatteUrl,
} from "./edit-math";
import {
  BackdropGraphicLayer,
  OverlayGraphicLayer,
  resolveBackdropGate,
} from "./graphics/renderers";
import type { EditMatteRange, RelatiVEditProps } from "./types";

import { resolveMotionDesign } from "./templates/tokens";
import { useMotionFonts } from "./templates/useMotionFonts";

const studioFonts = resolveMotionDesign();

function matteKey(m: EditMatteRange): string {
  return m.cutout_path || m.proxy_path || m.content_hash || `${m.t0}-${m.t1}`;
}

export const RelatiVEditComposition: React.FC<RelatiVEditProps> = ({
  doc,
  sourceSrc,
  posterSrc,
  styleId,
  layers,
  studioLayers,
  sfxUrls,
  matteUrls,
  brollUrls,
  brollCutaways,
  muted = false,
  sfxMuted = doc.meta?.style_overrides?.sfx_muted === true,
  sfxVolume = Number(doc.meta?.style_overrides?.sfx_volume ?? 1),
  brandAccent = String(doc.meta?.style_overrides?.brand_accent ?? ""),
  lowMotion = doc.meta?.style_overrides?.low_motion === true,
  showGuides,
  selectedGraphicId = null,
  onSelectGraphic,
}) => {
  // Bare Chromium hosts may have no system fonts, even for plain captions.
  useMotionFonts(studioFonts, true);
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const env = useRemotionEnvironment();
  const MediaVideo = env.isRendering ? OffthreadVideo : Video;

  const t = frame / Math.max(1, fps);
  const eff = effectiveStudioLayers(doc, layers, studioLayers);
  const showLayout = eff.layout;
  const showCaptions = eff.captions;
  const showHero = eff.hero;
  const showFx = eff.fx;
  const showSfx = eff.sfx;
  const showGraphics = eff.graphics;
  const showBackdrops = eff.backdrops;
  const showBroll = eff.broll;

  const effectiveStyleId =
    styleId || (doc.meta?.style_overrides?.style as string | undefined) || doc.style || "hormozi";
  const heroCfg = heroStyleFor(effectiveStyleId);

  const segment = activeSegment(doc, t);
  const panels = showLayout
    ? panelsForSegment(segment, width, height)
    : [
        {
          slot: 0,
          x: 0,
          y: 0,
          width,
          height,
          cropTrack: 0,
          mode: "contain" as const,
          fullFrame: true,
        },
      ];
  const activeGrade = showLayout ? gradeFilterForDocument(doc) : undefined;
  const stageFx =
    showFx && !lowMotion
      ? evaluateStageFx(doc.fx || [], t)
      : { scale: 1, x: 0, y: 0, rotation: 0 };
  const parallax = showHero && !lowMotion ? heroParallaxScale(doc, t, heroCfg) : 1;
  const stageScale = stageFx.scale * parallax;

  const faceSample = activeFaceSample(doc, t);
  const faceBox = faceSample?.face_box ?? null;
  const mouthBox = faceSample?.mouth_box ?? null;

  const cutaways =
    !showLayout || !showBroll ? [] : resolveCutaways(doc, brollCutaways);

  const activeCaptions = showCaptions
    ? (doc.captions || []).filter((c) => t >= c.t0 - 0.001 && t < c.t1)
    : [];

  const activeHeroes = showHero
    ? (doc.hero_text || []).filter(
        (h) => h.enabled !== false && t >= h.t0 - 0.001 && t < h.t1,
      )
    : [];

  const allGraphics = documentGraphics(doc);
  const activeBackdrops = showBackdrops
    ? allGraphics.filter(
        (g) => g.kind === "backdrop" && g.enabled !== false && t >= g.t0 - 0.001 && t < g.t1,
      )
    : [];
  const activeOverlays = showGraphics
    ? allGraphics.filter(
        (g) => g.kind === "overlay" && g.enabled !== false && t >= g.t0 - 0.001 && t < g.t1,
      )
    : [];

  // Deduplicate active accepted mattes required by hero text OR gated backdrops.
  const requiredMattes: Array<{ matte: EditMatteRange; url: string }> = [];
  const seenMatteKeys = new Set<string>();
  const addRequiredMatte = (matte: EditMatteRange | null) => {
    if (!matte) return;
    const url = resolveMatteUrl(matte, matteUrls);
    if (!url) return;
    const key = matteKey(matte);
    if (seenMatteKeys.has(key)) return;
    seenMatteKeys.add(key);
    requiredMattes.push({ matte, url });
  };

  for (const hero of activeHeroes) {
    addRequiredMatte(matchingMatteForHero(doc, hero));
  }
  for (const backdrop of activeBackdrops) {
    const gate = resolveBackdropGate(backdrop, doc, matteUrls);
    if (gate) {
      for (const matte of gate.mattes) {
        addRequiredMatte(matte);
      }
    }
  }

  const safeZone = platformSafeZonePx(width, height);
  const renderGuides =
    !env.isRendering && Boolean(showGuides?.safeZone || showGuides?.mouthBox);
  const isInteractive = !env.isRendering && typeof onSelectGraphic === "function";
  const clampedSfxVolume = clamp(Number.isFinite(sfxVolume) ? sfxVolume : 1, 0, 1);
  const activeAccent =
    typeof brandAccent === "string" && /^#[0-9a-fA-F]{6}$/.test(brandAccent.trim())
      ? brandAccent.trim()
      : "#2546D8";

  return (
    <AbsoluteFill
      style={{
        width,
        height,
        overflow: "hidden",
        background:
          "radial-gradient(circle at 50% 45%, #1c2232 0%, #10131c 62%, #0b0e15 100%)",
      }}
    >
      {/* Master camera stage (1. Source → B-roll → 2. Backdrops → 3. Hero text → 4. Person cutout) */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          overflow: "hidden",
          transformOrigin: "50% 50%",
          transform: `translate3d(${stageFx.x.toFixed(2)}px, ${stageFx.y.toFixed(2)}px, 0) scale(${stageScale.toFixed(4)}) rotate(${stageFx.rotation.toFixed(3)}deg)`,
        }}
      >
        {/* 1. Source Video Panels (z: 1..2) */}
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

        {/* B-roll cutaways (class: source, z: 8, below backdrops; missing URL falls back to speaker) */}
        {cutaways.map((cutaway, idx) => {
          const resolvedSrc = brollUrls?.[cutaway.src] || brollUrls?.[cutaway.id || ""];
          if (!resolvedSrc) return null;
          const fromFrame = Math.max(0, Math.round(cutaway.t0 * fps));
          const endFrame = Math.max(fromFrame + 1, Math.round(cutaway.t1 * fps));
          const durationFrames = endFrame - fromFrame;
          // Hard cut by default per RelatiV Edit fixture contract (frames 180..269 opaque).
          // Only apply a fade when the cutaway explicitly opts in via fade_ms > 0.
          const fadeSec =
            typeof cutaway.fade_ms === "number" && cutaway.fade_ms > 0
              ? Math.min(cutaway.fade_ms / 1000, (durationFrames / Math.max(1, fps)) * 0.25)
              : 0;
          const localT = t - cutaway.t0;
          const alpha =
            frame < fromFrame || frame >= endFrame
              ? 0
              : fadeSec > 0
                ? Math.min(
                    clamp(localT / fadeSec, 0, 1),
                    clamp((cutaway.t1 - t) / fadeSec, 0, 1),
                  )
                : 1;
          const isPip = cutaway.mode === "pip";
          const pipScale = Math.min(width / 1080, height / 1920);
          const proofRegion = cutaway.proof_region;

          return (
            <Sequence
              key={`broll-${idx}-${cutaway.t0}`}
              from={fromFrame}
              durationInFrames={durationFrames}
            >
              <div
                data-broll-id={cutaway.id || cutaway.src}
                style={{
                  position: "absolute",
                  left: isPip ? Math.round(68 * pipScale) : 0,
                  top: isPip ? Math.round(160 * pipScale) : 0,
                  width: isPip ? width - Math.round(136 * pipScale) : width,
                  height: isPip ? Math.round(640 * pipScale) : height,
                  borderRadius: isPip ? Math.round(28 * pipScale) : 0,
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
                {proofRegion && (
                  <div
                    data-proof-region="true"
                    style={{
                      position: "absolute",
                      left: `${proofRegion[0] * 100}%`,
                      top: `${proofRegion[1] * 100}%`,
                      width: `${proofRegion[2] * 100}%`,
                      height: `${proofRegion[3] * 100}%`,
                      borderRadius: Math.round(12 * pipScale),
                      border: `${Math.max(3, Math.round(5 * pipScale))}px solid ${activeAccent}`,
                      boxShadow: "0 0 0 9999px rgba(14, 16, 22, 0.34)",
                      boxSizing: "border-box",
                      pointerEvents: "none",
                    }}
                  />
                )}
              </div>
            </Sequence>
          );
        })}

        {/* 2. Backdrop graphics (z: 10, strictly gated by whole-span accepted matte) */}
        {activeBackdrops.map((graphic) => (
          <BackdropGraphicLayer
            key={`backdrop-${graphic.id}`}
            graphic={graphic}
            doc={doc}
            matteUrls={matteUrls}
            frame={frame}
            fps={fps}
            stageW={width}
            stageH={height}
            lowMotion={lowMotion}
            accentColor={activeAccent}
            selected={selectedGraphicId === graphic.id}
            isInteractive={isInteractive}
            onSelect={onSelectGraphic}
          />
        ))}

        {/* 3. Legacy hero text behind subject (z: 14) */}
        {activeHeroes.map((hero, idx) => {
          const span = Math.max(0.1, hero.t1 - hero.t0);
          const motion = evaluateHeroTransform(
            hero.anim,
            t - hero.t0,
            span,
            heroCfg,
            lowMotion,
          );
          const text = heroCfg.uppercase ? hero.word.toUpperCase() : hero.word;
          const color = heroCfg.fill[(hero.color_idx ?? 0) % heroCfg.fill.length] || "#FFE600";
          const fontSize = heroFontSizePx(
            text,
            hero.width_pct ?? 90,
            heroCfg.maxFontSize,
            width,
          );
          return (
            <div
              key={`hero-${idx}-${hero.t0}`}
              style={{
                position: "absolute",
                inset: 0,
                zIndex: 14,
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

        {/* 4. Subject cutout layer sitting ABOVE backdrops and hero text (z: 20) */}
        {requiredMattes.map(({ matte, url }, idx) => {
          const fromFrame = Math.max(0, Math.round(matte.t0 * fps));
          const durationFrames = Math.max(1, Math.round((matte.t1 - matte.t0) * fps));
          return (
            <Sequence
              key={`matte-${idx}-${matteKey(matte)}`}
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
                {env.isRendering ? (
                  <OffthreadVideo
                    src={url}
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
                ) : (
                  <Video
                    src={url}
                    muted
                    volume={0}
                    style={{
                      width: "100%",
                      height: "100%",
                      objectFit: "fill",
                      filter: `drop-shadow(${heroCfg.subjectShadow})`,
                    }}
                  />
                )}
              </div>
            </Sequence>
          );
        })}
      </div>

      {/* 5. Overlay graphics (z: 25, unshaken, inside platform safe zone & mouth-box clear) */}
      {showGraphics && (
        <EditGraphicsLayer doc={doc} t={t} styleId={effectiveStyleId}
          accentColor={brandAccent} lowMotion={lowMotion} assets={brollUrls} />
      )}
      {activeOverlays.map((graphic) => (
        <OverlayGraphicLayer
          key={`overlay-${graphic.id}`}
          graphic={graphic}
          frame={frame}
          fps={fps}
          stageW={width}
          stageH={height}
          faceBox={faceBox}
          mouthBox={mouthBox}
          lowMotion={lowMotion}
          accentColor={activeAccent}
          selected={selectedGraphicId === graphic.id}
          isInteractive={isInteractive}
          onSelect={onSelectGraphic}
        />
      ))}

      {/* 6. Captions (z: 30, unshaken, strictly clamped inside 6%/6%/22% platform safe zone) */}
      {showCaptions &&
        activeCaptions.map((caption, cIdx) => {
          const style = captionStyleFor(caption, effectiveStyleId);
          const span = Math.max(0.1, caption.t1 - caption.t0);
          const motion = evaluateCaptionTransform(
            caption.anim,
            t - caption.t0,
            span,
            lowMotion,
          );
          const box = computeCaptionBox(caption, style, width, height, {
            mouthBox,
          });
          const s = Math.min(width / 1080, height / 1920);
          const gapX = Math.round(18 * s);
          const gapY = Math.round(10 * s);

          return (
            <div
              key={`cap-${cIdx}-${caption.t0}`}
              data-caption-index={cIdx}
              style={{
                position: "absolute",
                left: box.px.left,
                top: box.px.top,
                width: box.px.width,
                height: box.px.height,
                zIndex: 30,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                pointerEvents: "none",
                boxSizing: "border-box",
                overflow: "visible",
              }}
            >
              <div
                style={{
                  display: "inline-flex",
                  flexWrap: "wrap",
                  justifyContent: "center",
                  alignItems: "baseline",
                  gap: `${gapY}px ${gapX}px`,
                  maxWidth: "100%",
                  padding: caption.pill_bg
                    ? `${Math.round(14 * s)}px ${Math.round(26 * s)}px`
                    : `${Math.round(4 * s)}px ${Math.round(8 * s)}px`,
                  borderRadius: caption.pill_bg ? Math.round(20 * s) : 0,
                  background: caption.pill_bg ? "rgba(20, 21, 25, 0.84)" : "transparent",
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
                  const wordScale = isActiveWord && !lowMotion ? 1.06 : 1;

                  return (
                    <span
                      key={`w-${wIdx}-${word.w}`}
                      style={{
                        display: "inline-block",
                        fontFamily: style.fontFamily,
                        fontWeight: style.fontWeight,
                        fontSize: box.fontSize,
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

      {/* 7. Preview-only QA Guides (never included in exported MP4) */}
      {renderGuides && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            zIndex: 40,
            pointerEvents: "none",
          }}
        >
          {showGuides?.safeZone && (
            <>
              <div
                style={{
                  position: "absolute",
                  left: safeZone.left,
                  top: safeZone.top,
                  width: safeZone.width,
                  height: safeZone.height,
                  border: "2px dashed rgba(37, 70, 216, 0.85)",
                  boxSizing: "border-box",
                }}
              />
              <div
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  top: safeZone.bottom,
                  bottom: 0,
                  background: "rgba(37, 70, 216, 0.14)",
                  borderTop: "2px solid rgba(37, 70, 216, 0.7)",
                }}
              />
            </>
          )}
          {showGuides?.mouthBox && faceBox && (
            <div
              style={{
                position: "absolute",
                left: `${faceBox[0] * 100}%`,
                top: `${faceBox[1] * 100}%`,
                width: `${faceBox[2] * 100}%`,
                height: `${faceBox[3] * 100}%`,
                border: "2px dashed rgba(250, 248, 243, 0.75)",
                boxSizing: "border-box",
              }}
            />
          )}
          {showGuides?.mouthBox && mouthBox && (
            <div
              style={{
                position: "absolute",
                left: `${mouthBox[0] * 100}%`,
                top: `${mouthBox[1] * 100}%`,
                width: `${mouthBox[2] * 100}%`,
                height: `${mouthBox[3] * 100}%`,
                border: "2px solid rgba(251, 113, 133, 0.9)",
                background: "rgba(251, 113, 133, 0.18)",
                boxSizing: "border-box",
              }}
            />
          )}
        </div>
      )}

      {/* SFX Audio Track (independent mute & volume from A-roll voice) */}
      {showSfx &&
        !muted &&
        !sfxMuted &&
        clampedSfxVolume > 0 &&
        (doc.sfx || []).map((cue, idx) => {
          const url = sfxUrls?.[cue.id];
          if (!url) return null;
          const fromFrame = Math.max(0, Math.round(cue.t * fps));
          return (
            <Sequence key={`sfx-${idx}-${cue.id}-${cue.t}`} from={fromFrame} durationInFrames={fps * 2}>
              <Audio src={url} volume={lufsToGain(cue.lufs ?? -16) * clampedSfxVolume} />
            </Sequence>
          );
        })}
    </AbsoluteFill>
  );
};
