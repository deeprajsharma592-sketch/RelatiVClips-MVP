"use client";

/**
 * Remotion-powered browser composition preview.
 *
 * Wraps `@remotion/player`'s `Player` around an edit.json composition that
 * matches `remotion-renderer/src/RelatiVEditComposition.tsx` and reuses the
 * pure deterministic helpers in `@/lib/edit-composition`.
 */

import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import { Player, type CallbackListener, type PlayerRef } from "@remotion/player";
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
import type { BrollCutaway, EditDocument, EditLayer } from "@/lib/edit-document";
import {
  CAPTION_BOTTOM_PX,
  CAPTION_SIDE_PX,
  STAGE_H,
  STAGE_W,
  activeSegment,
  captionStyleFor,
  clamp,
  cropForTrack,
  evaluateCaptionTransform,
  evaluateHeroTransform,
  evaluateStageFx,
  gradeFilterForDocument,
  heroFontSizePx,
  heroParallaxScale,
  heroStyleFor,
  lufsToGain,
  matchingMatteForHero,
  panelInnerCropStyle,
  panelsForSegment,
  resolveBrollSrc,
  resolveCutaways,
  resolveMatteSrc,
} from "@/lib/edit-composition";

export interface CompositionHandle {
  seek: (time: number) => void;
  seekRelative: (delta: number) => void;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  getTime: () => number;
  isPlaying: () => boolean;
}

export type RemotionEditCompositionProps = {
  doc: EditDocument;
  sourceSrc: string;
  posterSrc?: string;
  styleId?: string;
  layers?: Partial<Record<EditLayer, boolean>>;
  sfxUrls?: Record<string, string>;
  matteUrls?: Record<string, string>;
  brollUrls?: Record<string, string>;
  brollCutaways?: BrollCutaway[];
  muted?: boolean;
  supportsAlphaWebm?: boolean;
};

export interface RemotionEditPreviewProps {
  doc: EditDocument;
  sourceUrl: string | null;
  posterUrl?: string;
  styleId?: string;
  layers?: Partial<Record<EditLayer, boolean>>;
  sfxUrls?: Record<string, string>;
  matteUrls?: Record<string, string>;
  brollUrls?: Record<string, string>;
  brollCutaways?: BrollCutaway[];
  autoPlay?: boolean;
  loop?: boolean;
  initiallyMuted?: boolean;
  showControls?: boolean;
  clickToPlay?: boolean;
  spaceKeyToPlayOrPause?: boolean;
  compact?: boolean;
  maxWidthPx?: number;
  className?: string;
  onTimeUpdate?: (time: number) => void;
  onPlayingChange?: (playing: boolean) => void;
  onDuration?: (duration: number) => void;
  onReady?: () => void;
}

export const RemotionEditComposition: React.FC<RemotionEditCompositionProps> = ({
  doc,
  sourceSrc,
  posterSrc,
  styleId,
  layers,
  sfxUrls,
  matteUrls,
  brollUrls,
  brollCutaways,
  muted = false,
  supportsAlphaWebm = true,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const env = useRemotionEnvironment();
  const MediaVideo = env.isRendering ? OffthreadVideo : Video;

  const t = frame / Math.max(1, fps);
  const showLayout = layers?.layout ?? true;
  const showCaptions = layers?.captions ?? true;
  const showHero = layers?.hero ?? true;
  const showFx = layers?.fx ?? true;
  const showSfx = layers?.sfx ?? true;

  const effectiveStyleId =
    styleId || (doc.meta?.style_overrides?.style as string | undefined) || doc.style || "hormozi";
  const heroCfg = heroStyleFor(effectiveStyleId);

  const segment = activeSegment(doc, t);
  const panels = showLayout
    ? panelsForSegment(segment)
    : [{ slot: 0, x: 0, y: 0, width: STAGE_W, height: STAGE_H, cropTrack: 0, mode: "contain" as const }];
  const activeGrade = showLayout ? gradeFilterForDocument(doc) : undefined;
  const stageFx = showFx ? evaluateStageFx(doc.fx || [], t) : { scale: 1, x: 0, y: 0, rotation: 0 };
  const parallax = showHero && supportsAlphaWebm ? heroParallaxScale(doc, t, heroCfg) : 1;
  const stageScale = stageFx.scale * parallax;

  const cutaways = showLayout ? resolveCutaways(doc, brollCutaways) : [];
  const activeCaptions = showCaptions
    ? (doc.captions || []).filter((c) => t >= c.t0 - 0.001 && t < c.t1)
    : [];
  const activeHeroes = showHero
    ? (doc.hero_text || []).filter((h) => h.enabled !== false && t >= h.t0 - 0.001 && t < h.t1)
    : [];

  return (
    <AbsoluteFill
      style={{
        width: STAGE_W,
        height: STAGE_H,
        overflow: "hidden",
        background: "radial-gradient(circle at 50% 45%, #1c2232 0%, #10131c 62%, #0b0e15 100%)",
      }}
    >
      {/* Master camera stage (crop panels + B-roll + FX + hero/cutout layers) */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          overflow: "hidden",
          transformOrigin: "50% 50%",
          transform: `translate3d(${stageFx.x.toFixed(2)}px, ${stageFx.y.toFixed(2)}px, 0) scale(${stageScale.toFixed(4)}) rotate(${stageFx.rotation.toFixed(3)}deg)`,
        }}
      >
        {/* Layout Video Panels */}
        {panels.map((panel, index) => {
          const crop =
            !showLayout || panel.fullFrame
              ? { x: 0, y: 0, w: 1, h: 1 }
              : cropForTrack(segment?.crops?.[panel.cropTrack], t, segment ?? undefined);
          const pStyle = panelInnerCropStyle(panel, crop);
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
                    transform: panel.mode === "cover-blur" ? "scale(1.08)" : undefined,
                  }}
                />
              ) : posterSrc ? (
                // eslint-disable-next-line @next/next/no-img-element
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
                    opacity: pStyle.opacity ?? 1,
                  }}
                />
              ) : null}
            </div>
          );
        })}

        {/* B-roll cutaway overlays (keep A-roll voice track continuous) */}
        {cutaways.map((cutaway, idx) => {
          const resolvedSrc = resolveBrollSrc(cutaway, brollUrls);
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
                  paintOrder: "stroke fill",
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
          const matteSrc = resolveMatteSrc(matte, matteUrls);
          if (!matteSrc) return null;
          if (!supportsAlphaWebm && /\.webm(?:$|\?)/i.test(matteSrc)) return null;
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
                <MediaVideo
                  src={matteSrc}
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
      </div>

      {/* Captions safe zone (unshaken so typography stays razor-sharp) */}
      {showCaptions &&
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

      {/* SFX Audio Track */}
      {showSfx &&
        !muted &&
        (doc.sfx || []).map((cue, idx) => {
          const url = sfxUrls?.[cue.id];
          if (!url) return null;
          const fromFrame = Math.max(0, Math.round(cue.t * fps));
          return (
            <Sequence
              key={`sfx-${idx}-${cue.id}-${cue.t}`}
              from={fromFrame}
              durationInFrames={Math.max(1, fps * 2)}
            >
              <Audio src={url} volume={lufsToGain(cue.lufs ?? -16)} />
            </Sequence>
          );
        })}
    </AbsoluteFill>
  );
};

const RemotionEditPreview = forwardRef<CompositionHandle, RemotionEditPreviewProps>(
  function RemotionEditPreview(
    {
      doc,
      sourceUrl,
      posterUrl,
      styleId,
      layers,
      sfxUrls,
      matteUrls,
      brollUrls,
      brollCutaways,
      autoPlay = true,
      loop = false,
      initiallyMuted = true,
      showControls = false,
      clickToPlay = true,
      spaceKeyToPlayOrPause = false,
      compact = false,
      maxWidthPx = 420,
      className = "",
      onTimeUpdate,
      onPlayingChange,
      onDuration,
      onReady,
    },
    ref,
  ) {
    const playerRef = useRef<PlayerRef>(null);
    const timeRef = useRef(0);
    const playingRef = useRef(false);
    const readyFiredRef = useRef(false);
    const lastUiUpdateRef = useRef(0);
    const activeCueKeyRef = useRef("");

    const [playing, setPlaying] = useState(false);
    const [muted, setMuted] = useState(initiallyMuted);
    const [currentTime, setCurrentTime] = useState(0);
    const [activeCueKey, setActiveCueKey] = useState("");
    const [supportsAlphaWebm, setSupportsAlphaWebm] = useState(true);

    const fps = Math.max(1, Math.round(doc.fps || 30));
    const effectiveDuration = Math.max(0.5, Number(doc.duration) || 0.5);
    const durationInFrames = Math.max(1, Math.round(effectiveDuration * fps));

    const effectiveLayers = useMemo(
      () => ({
        layout: layers?.layout ?? true,
        captions: layers?.captions ?? true,
        hero: layers?.hero ?? true,
        fx: layers?.fx ?? true,
        sfx: layers?.sfx ?? true,
      }),
      [layers?.captions, layers?.fx, layers?.hero, layers?.layout, layers?.sfx],
    );

    useEffect(() => {
      if (typeof navigator === "undefined" || typeof document === "undefined") return;
      const ua = navigator.userAgent;
      const safari = /Safari/i.test(ua) && !/Chrome|Chromium|CriOS|Edg/i.test(ua);
      const probe = document.createElement("video").canPlayType('video/webm; codecs="vp9"');
      queueMicrotask(() => setSupportsAlphaWebm(!safari && probe !== ""));
    }, []);

    useEffect(() => {
      onDuration?.(effectiveDuration);
    }, [effectiveDuration, onDuration]);

    useEffect(() => {
      if (!readyFiredRef.current) {
        readyFiredRef.current = true;
        onReady?.();
      }
    }, [onReady]);

    const syncTimeIndicators = useCallback(
      (time: number, force = false) => {
        timeRef.current = time;
        const now = typeof performance !== "undefined" ? performance.now() : Date.now();
        if (!force && now - lastUiUpdateRef.current < 85) return;
        lastUiUpdateRef.current = now;
        setCurrentTime(time);

        const cue = effectiveLayers.sfx
          ? (doc.sfx || []).find((item) => Math.abs(item.t - time) < 0.22)
          : undefined;
        const nextKey = cue ? `${cue.id}:${cue.t}` : "";
        if (nextKey !== activeCueKeyRef.current) {
          activeCueKeyRef.current = nextKey;
          setActiveCueKey(nextKey);
        }
        onTimeUpdate?.(time);
      },
      [doc.sfx, effectiveLayers.sfx, onTimeUpdate],
    );

    useEffect(() => {
      const player = playerRef.current;
      if (!player) return;

      const onFrameUpdate: CallbackListener<"frameupdate"> = (event) => {
        const nextTime = clamp(event.detail.frame / fps, 0, effectiveDuration);
        syncTimeIndicators(nextTime, false);
      };
      const onSeeked: CallbackListener<"seeked"> = (event) => {
        const nextTime = clamp(event.detail.frame / fps, 0, effectiveDuration);
        syncTimeIndicators(nextTime, true);
      };
      const onPlay: CallbackListener<"play"> = () => {
        playingRef.current = true;
        setPlaying(true);
        onPlayingChange?.(true);
      };
      const onPause: CallbackListener<"pause"> = () => {
        playingRef.current = false;
        setPlaying(false);
        onPlayingChange?.(false);
      };
      const onEnded: CallbackListener<"ended"> = () => {
        playingRef.current = false;
        setPlaying(false);
        onPlayingChange?.(false);
      };
      const onMuteChange: CallbackListener<"mutechange"> = (event) => {
        setMuted(event.detail.isMuted);
      };

      player.addEventListener("frameupdate", onFrameUpdate);
      player.addEventListener("seeked", onSeeked);
      player.addEventListener("play", onPlay);
      player.addEventListener("pause", onPause);
      player.addEventListener("ended", onEnded);
      player.addEventListener("mutechange", onMuteChange);

      return () => {
        player.removeEventListener("frameupdate", onFrameUpdate);
        player.removeEventListener("seeked", onSeeked);
        player.removeEventListener("play", onPlay);
        player.removeEventListener("pause", onPause);
        player.removeEventListener("ended", onEnded);
        player.removeEventListener("mutechange", onMuteChange);
      };
    }, [effectiveDuration, fps, onPlayingChange, syncTimeIndicators]);

    useImperativeHandle(
      ref,
      () => ({
        seek(time: number) {
          const bounded = clamp(time, 0, effectiveDuration);
          const frame = Math.max(0, Math.min(durationInFrames - 1, Math.round(bounded * fps)));
          playerRef.current?.seekTo(frame);
          syncTimeIndicators(bounded, true);
        },
        seekRelative(delta: number) {
          const currentFrame = playerRef.current?.getCurrentFrame();
          const baseTime = currentFrame !== undefined ? currentFrame / fps : timeRef.current;
          const bounded = clamp(baseTime + delta, 0, effectiveDuration);
          const frame = Math.max(0, Math.min(durationInFrames - 1, Math.round(bounded * fps)));
          playerRef.current?.seekTo(frame);
          syncTimeIndicators(bounded, true);
        },
        play() {
          const player = playerRef.current;
          if (!player) return;
          if (player.getCurrentFrame() >= durationInFrames - 1) {
            player.seekTo(0);
          }
          player.play();
        },
        pause() {
          playerRef.current?.pause();
        },
        toggle() {
          const player = playerRef.current;
          if (!player) return;
          if (!player.isPlaying() && player.getCurrentFrame() >= durationInFrames - 1) {
            player.seekTo(0);
          }
          player.toggle();
        },
        getTime() {
          const currentFrame = playerRef.current?.getCurrentFrame();
          return currentFrame !== undefined ? currentFrame / fps : timeRef.current;
        },
        isPlaying() {
          return playerRef.current?.isPlaying() ?? playingRef.current;
        },
      }),
      [durationInFrames, effectiveDuration, fps, syncTimeIndicators],
    );

    const toggleMute = useCallback(() => {
      const player = playerRef.current;
      const next = !muted;
      if (player) {
        if (next) player.mute();
        else player.unmute();
      }
      setMuted(next);
    }, [muted]);

    const inputProps = useMemo<RemotionEditCompositionProps>(
      () => ({
        doc,
        sourceSrc: sourceUrl || "",
        posterSrc: posterUrl,
        styleId,
        layers: effectiveLayers,
        sfxUrls,
        matteUrls,
        brollUrls,
        brollCutaways,
        muted,
        supportsAlphaWebm,
      }),
      [
        brollCutaways,
        brollUrls,
        doc,
        effectiveLayers,
        matteUrls,
        muted,
        posterUrl,
        sfxUrls,
        sourceUrl,
        styleId,
        supportsAlphaWebm,
      ],
    );

    const segment = activeSegment(doc, currentTime);
    const activeCue =
      effectiveLayers.sfx && activeCueKey
        ? (doc.sfx || []).find((cue) => `${cue.id}:${cue.t}` === activeCueKey)
        : undefined;

    return (
      <div className={`w-full ${className}`}>
        <div
          className="relative mx-auto overflow-hidden rounded-[20px] border border-white/10 bg-[#0B0C0F] shadow-[0_30px_90px_rgba(0,0,0,.55)]"
          style={{ width: `min(100%, ${maxWidthPx}px)`, aspectRatio: "9 / 16" }}
          data-testid="composition-viewport"
          data-composition-id={doc.clip_id}
        >
          <Player
            ref={playerRef}
            component={RemotionEditComposition}
            inputProps={inputProps}
            durationInFrames={durationInFrames}
            compositionWidth={STAGE_W}
            compositionHeight={STAGE_H}
            fps={fps}
            autoPlay={autoPlay && Boolean(sourceUrl)}
            loop={loop}
            initiallyMuted={initiallyMuted}
            controls={showControls}
            clickToPlay={clickToPlay}
            spaceKeyToPlayOrPause={spaceKeyToPlayOrPause}
            numberOfSharedAudioTags={6}
            style={{ width: "100%", height: "100%" }}
            errorFallback={({ error }) => (
              <div className="flex h-full w-full items-center justify-center bg-[#08090C] p-6 text-center text-xs text-rose-300">
                Preview playback error: {error.message}
              </div>
            )}
          />

          {effectiveLayers.layout && segment ? (
            <div
              className="pointer-events-none absolute left-3 top-3 z-20 rounded border border-white/15 bg-black/60 px-2 py-1 font-mono text-[10px] tracking-[0.14em] text-white/70 backdrop-blur"
              data-testid="layout-badge"
            >
              {segment.type.toUpperCase().replace("_", " ")}
            </div>
          ) : null}

          {activeCue && (
            <div className="pointer-events-none absolute bottom-11 left-3 z-40">
              <span className="rounded border border-amber-300/30 bg-amber-300/15 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-amber-200">
                SFX cue · {activeCue.id} · {activeCue.lufs} LUFS
              </span>
            </div>
          )}

          {!compact && (
            <div className="pointer-events-none absolute right-3 top-3 z-20 rounded border border-white/10 bg-black/55 px-2 py-1 font-mono text-[9px] tracking-[0.16em] text-white/55">
              REMOTION · {STAGE_W}×{STAGE_H}
            </div>
          )}

          {!sourceUrl && (
            <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center bg-[radial-gradient(circle_at_50%_35%,rgba(231,184,75,.14),rgba(8,9,12,.94)_62%)]">
              <div className="max-w-[280px] px-6 text-center">
                <div className="mx-auto mb-4 size-10 rounded-xl border border-white/10 bg-white/5" />
                <p className="text-xs leading-5 text-white/65">Waiting for the clip media ticket…</p>
              </div>
            </div>
          )}

          {!showControls && (
            <button
              type="button"
              onClick={toggleMute}
              className="absolute bottom-3 right-3 z-40 rounded-md border border-white/15 bg-black/65 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-white/75 backdrop-blur hover:bg-black/85 cursor-pointer"
              aria-label={muted ? "Unmute preview" : "Mute preview"}
            >
              {muted ? "sound off" : "sound on"}
            </button>
          )}

          {!showControls && playing && (
            <span className="pointer-events-none absolute bottom-3 left-3 z-40 rounded-md border border-emerald-300/30 bg-emerald-400/15 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-emerald-200">
              playing
            </span>
          )}
        </div>
      </div>
    );
  },
);

RemotionEditPreview.displayName = "RemotionEditPreview";
export default RemotionEditPreview;
