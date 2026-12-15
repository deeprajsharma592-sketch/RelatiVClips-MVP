"use client";

/**
 * Browser composition preview.
 *
 * Renders the frozen edit.json on the same 1080x1920 canvas as the renderer:
 * layout panels are crop windows from the source video, captions sit at the
 * bottom safe zone, and FX are driven by one paused GSAP timeline that the
 * player seeks. Nothing here talks to a renderer; there is no server render
 * for preview.
 */

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { gsap } from "gsap";
import { apiPath } from "@/lib/apiBase";
import type { EditDocument, EditLayer } from "@/lib/edit-document";
import {
  CAPTION_BOTTOM_PX,
  CAPTION_SIDE_PX,
  STAGE_H,
  STAGE_W,
  buildCompositionScene,
  captionMotion,
  captionStyleFor,
  heroFontSizePx,
  heroMotion,
  heroParallaxScale,
  heroStyleFor,
  matchingMatteForHero,
  punchZoomScale,
  shakeSteps,
  type PanelStyle,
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

interface CompositionPreviewProps {
  doc: EditDocument;
  sourceUrl: string | null;
  posterUrl?: string;
  styleId: string;
  layers: Record<EditLayer, boolean>;
  autoPlay?: boolean;
  onTimeUpdate?: (time: number) => void;
  onPlayingChange?: (playing: boolean) => void;
  onDuration?: (duration: number) => void;
  onReady?: () => void;
}

function styleElement(element: HTMLElement | null, style: PanelStyle, zIndex: number, extraTransform = "") {
  if (!element) return;
  element.style.left = `${style.left}px`;
  element.style.top = `${style.top}px`;
  element.style.width = `${style.width}px`;
  element.style.height = `${style.height}px`;
  // Tailwind preflight caps media at max-width:100%; crop mapping needs the
  // source larger than the panel so the window can move inside the frame.
  element.style.maxWidth = "none";
  element.style.maxHeight = "none";
  element.style.objectFit = style.objectFit;
  element.style.filter = style.filter || "none";
  element.style.opacity = style.opacity === undefined ? "1" : String(style.opacity);
  element.style.zIndex = String(zIndex);
  element.style.display = "block";
  element.style.transform = extraTransform;
}

const CompositionPreview = forwardRef<CompositionHandle, CompositionPreviewProps>(
  function CompositionPreview(
    {
      doc,
      sourceUrl,
      posterUrl,
      styleId,
      layers,
      autoPlay = true,
      onTimeUpdate,
      onPlayingChange,
      onDuration,
      onReady,
    },
    ref,
  ) {
    const hostRef = useRef<HTMLDivElement>(null);
    const stageRef = useRef<HTMLDivElement>(null);
    const zoomRef = useRef<HTMLDivElement>(null);
    const shakeRef = useRef<HTMLDivElement>(null);
    const slotCount = doc.layout_segments.reduce((max, segment) =>
      segment.type === "stack_n" ? Math.max(max, Math.min(9, segment.crops.length) + Number(!!segment.scene)) : max, 3);
    const videoRefs = useRef<Array<HTMLVideoElement | null>>([null, null, null]);
    const captionRefs = useRef<Array<HTMLDivElement | null>>([]);
    const heroRefs = useRef<Array<HTMLDivElement | null>>([]);
    const heroTextRefs = useRef<Array<HTMLSpanElement | null>>([]);
    const cutoutRefs = useRef<Array<HTMLVideoElement | null>>([]);
    const timelineRef = useRef<gsap.core.Timeline | null>(null);
    const timeRef = useRef(0);
    const playingRef = useRef(false);
    const lastSegmentRef = useRef(-2);
    const lastUiUpdate = useRef(0);
    const readyRef = useRef(false);
    const [scale, setScale] = useState(0.3);
    const [playing, setPlaying] = useState(false);
    const [muted, setMuted] = useState(true);
    const [segmentIndex, setSegmentIndex] = useState(0);
    const [duration, setDuration] = useState(Math.max(0.5, doc.duration));
    const [activeCueKey, setActiveCueKey] = useState("");
    const [supportsAlphaWebm, setSupportsAlphaWebm] = useState(true);
    const activeCueKeyRef = useRef("");
    const didAutoplay = useRef(false);

    const setPlayingState = useCallback(
      (next: boolean) => {
        playingRef.current = next;
        setPlaying(next);
        onPlayingChange?.(next);
      },
      [onPlayingChange],
    );

    const applyFrame = useCallback(
      (time: number) => {
        const scene = buildCompositionScene(doc, time, { styleId });
        const used = new Set<number>();

        const heroStyle = heroStyleFor(styleId);
        const pushScale = layers.hero && supportsAlphaWebm ? heroParallaxScale(doc, time, heroStyle) : 1;
        const pushTransform = pushScale !== 1 ? `scale(${pushScale.toFixed(4)})` : "";

        if (layers.layout) {
          scene.panels.forEach((panel, panelIndex) => {
            const video = videoRefs.current[panel.spec.slot];
            if (!video) return;
            used.add(panel.spec.slot);
            const { x, y, width, height, mode } = panel.spec;
            const style = panel.style;
            // The scaled source may extend well beyond its own cell.
            video.style.clipPath = mode === "crop"
              ? `inset(${y - style.top}px ${style.left + style.width - x - width}px ${style.top + style.height - y - height}px ${x - style.left}px)`
              : "none";
            if (panel.spec.mode === "cover-blur") {
              styleElement(video, panel.style, 0, "scale(1.08)");
            } else {
              styleElement(video, panel.style, panelIndex + 1, pushTransform);
            }
          });
        } else {
          // Layer hidden: show the uncropped source so the difference is
          // visible and honest, not a silently identical frame.
          const video = videoRefs.current[0];
          if (video) {
            used.add(0);
            video.style.clipPath = "none";
            styleElement(
              video,
              { left: 0, top: 0, width: STAGE_W, height: STAGE_H, objectFit: "contain" },
              1,
            );
          }
        }

        for (let slot = 0; slot < videoRefs.current.length; slot += 1) {
          if (!used.has(slot) && videoRefs.current[slot]) {
            videoRefs.current[slot]!.style.display = "none";
          }
        }

        doc.matte_ranges.forEach((range, index) => {
          const cutout = cutoutRefs.current[index];
          if (!cutout) return;
          const active = Boolean(layers.hero && supportsAlphaWebm && range.enabled && range.qc.accepted && time >= range.t0 && time < range.t1);
          cutout.style.display = active ? "block" : "none";
          cutout.style.transform = active ? pushTransform : "";
          cutout.style.transformOrigin = "50% 42%";
          if (!active) {
            cutout.pause();
            return;
          }
          const localTime = Math.max(0, time - range.t0);
          if (Math.abs(cutout.currentTime - localTime) > 0.1) {
            try { cutout.currentTime = localTime; } catch {}
          }
          if (playingRef.current && cutout.paused) void cutout.play().catch(() => {});
        });

        if (scene.activeSegment !== lastSegmentRef.current) {
          lastSegmentRef.current = scene.activeSegment;
          setSegmentIndex(scene.activeSegment);
        }

        timelineRef.current?.seek(time, false);
        timeRef.current = time;
        const now = typeof performance !== "undefined" ? performance.now() : Date.now();
        if (now - lastUiUpdate.current > 90) {
          lastUiUpdate.current = now;
          const cue = layers.sfx
            ? doc.sfx.find((item) => Math.abs(item.t - time) < 0.22)
            : undefined;
          const nextKey = cue ? `${cue.id}:${cue.t}` : "";
          if (nextKey !== activeCueKeyRef.current) {
            activeCueKeyRef.current = nextKey;
            setActiveCueKey(nextKey);
          }
          onTimeUpdate?.(time);
        }
      },
      [doc, layers.hero, layers.layout, layers.sfx, onTimeUpdate, styleId, supportsAlphaWebm],
    );

    // Safari/iOS do not reliably decode VP9-alpha. Omit the preview effect on
    // those browsers; the final Chromium/HyperFrames render is unaffected.
    useEffect(() => {
      const ua = navigator.userAgent;
      const safari = /Safari/i.test(ua) && !/Chrome|Chromium|CriOS|Edg/i.test(ua);
      const probe = document.createElement("video").canPlayType('video/webm; codecs="vp9"');
      setSupportsAlphaWebm(!safari && probe !== "");
    }, []);

    // Responsive stage scale.
    useEffect(() => {
      const host = hostRef.current;
      if (!host) return;
      const update = () => setScale(Math.max(0.05, Math.min(1, host.clientWidth / STAGE_W)));
      update();
      const observer = new ResizeObserver(update);
      observer.observe(host);
      return () => observer.disconnect();
    }, []);

    // Keep the master video and its muted mirrors in sync.
    useEffect(() => {
      const master = videoRefs.current[0];
      if (!master) return;
      const mirrors = () => videoRefs.current.filter((video, index) => video && index !== 0) as HTMLVideoElement[];
      const sync = () => {
        for (const mirror of mirrors()) {
          if (Math.abs(mirror.currentTime - master.currentTime) > 0.12) mirror.currentTime = master.currentTime;
          mirror.playbackRate = master.playbackRate;
        }
      };
      const playMirrors = () => {
        for (const mirror of mirrors()) void mirror.play().catch(() => {});
      };
      const onPlay = () => {
        setPlayingState(true);
        playMirrors();
      };
      const onPause = () => setPlayingState(false);
      const events = ["play", "pause", "seeking", "timeupdate", "ratechange"];
      events.forEach((event) => master.addEventListener(event, sync));
      master.addEventListener("play", onPlay);
      master.addEventListener("pause", onPause);
      return () => {
        events.forEach((event) => master.removeEventListener(event, sync));
        master.removeEventListener("play", onPlay);
        master.removeEventListener("pause", onPause);
      };
    }, [sourceUrl, setPlayingState]);

    // A visible rAF loop keeps the paused GSAP timeline and crop windows locked
    // to the video clock. Preview and render share the same time origin.
    useEffect(() => {
      let frame = 0;
      const tick = () => {
        const master = videoRefs.current[0];
        if (master && playingRef.current) applyFrame(master.currentTime);
        frame = window.requestAnimationFrame(tick);
      };
      frame = window.requestAnimationFrame(tick);
      return () => window.cancelAnimationFrame(frame);
    }, [applyFrame]);

    // Build one paused timeline from the edit document. Rebuilding happens on
    // layer/style/doc changes, then seeks straight back to the current frame.
    useEffect(() => {
      captionRefs.current.forEach((element) => {
        if (element) element.style.opacity = "0";
      });
      const timeline = gsap.timeline({ paused: true });

      if (layers.captions) {
        doc.captions.forEach((caption, index) => {
          const element = captionRefs.current[index];
          if (!element) return;
          const inner = element.firstElementChild as HTMLElement | null;
          if (!inner) return;
          const style = captionStyleFor(caption, styleId);
          const motion = captionMotion(caption.anim, Math.max(0.1, caption.t1 - caption.t0));
          timeline.set(element, { opacity: 1 }, caption.t0);
          timeline.fromTo(
            inner,
            { ...motion.from },
            {
              opacity: 1,
              x: 0,
              y: 0,
              scale: 1,
              filter: "blur(0px)",
              duration: motion.inDuration,
              ease: motion.ease,
            },
            caption.t0,
          );
          timeline.to(
            inner,
            { opacity: 0, duration: motion.outDuration, ease: "none" },
            Math.max(caption.t0 + motion.inDuration, caption.t1 - motion.outDuration),
          );
          timeline.set(element, { opacity: 0 }, caption.t1);

          const wordElements = inner.querySelectorAll<HTMLElement>("[data-word-index]");
          caption.words.forEach((word, wordIndex) => {
            const wordElement = wordElements[wordIndex];
            if (!wordElement) return;
            const emphasis = caption.emphasis.includes(wordIndex);
            // The existing block tints the spoken word; emphasis words stay
            // highlighted after their active window.
            timeline.fromTo(wordElement, { color: style.color }, { color: style.emphasisColor, duration: 0.06 }, word.t0);
            timeline.to(
              wordElement,
              { color: emphasis ? style.emphasisColor : style.color, duration: 0.06 },
              Math.max(word.t0 + 0.06, word.t1 - 0.06),
            );
          });
        });
      }

      if (layers.hero && supportsAlphaWebm) {
        const heroStyle = heroStyleFor(styleId);
        doc.hero_text.forEach((hero, index) => {
          if (!matchingMatteForHero(doc, hero)) return;
          const element = heroRefs.current[index];
          const text = heroTextRefs.current[index];
          if (!element || !text) return;
          const span = Math.max(0.1, hero.t1 - hero.t0);
          const motion = heroMotion(hero.anim, span, heroStyle);
          timeline.fromTo(
            element,
            { ...motion.from },
            { opacity: 1, scale: 1, x: 0, y: 0, filter: "blur(0px)", duration: motion.inDuration, ease: motion.ease, immediateRender: false },
            hero.t0,
          );
          if (heroStyle.parallaxPx) {
            timeline.fromTo(
              text,
              { x: heroStyle.parallaxPx },
              { x: -heroStyle.parallaxPx, duration: span, ease: "none", immediateRender: false },
              hero.t0,
            );
          }
          timeline.to(
            element,
            { ...motion.exit, duration: motion.outDuration, ease: "power3.in" },
            Math.max(hero.t0 + motion.inDuration, hero.t1 - motion.outDuration),
          );
        });
      }

      if (layers.fx) {
        doc.fx.forEach((effect) => {
          if (effect.type === "shake" && shakeRef.current) {
            const target = shakeRef.current;
            const steps = shakeSteps(effect.seed, effect.intensity, effect.dur);
            timeline.set(target, { x: 0, y: 0, rotation: 0, scaleX: 1, scaleY: 1, transformOrigin: "50% 50%" }, effect.t);
            timeline.to(
              target,
              {
                keyframes: steps.map((step) => ({
                  x: step.x,
                  y: step.y,
                  rotation: step.rotation,
                  duration: step.duration,
                  ease: step.ease,
                })),
                duration: effect.dur,
              },
              effect.t,
            );
            timeline.to(target, { x: 0, y: 0, rotation: 0, duration: 0.05 }, effect.t + effect.dur);
          }
          if (effect.type === "punch_zoom" && zoomRef.current) {
            const target = zoomRef.current;
            const inDuration = Math.min(0.34, effect.dur * 0.45);
            const outDuration = Math.min(0.32, effect.dur * 0.35);
            timeline.set(target, { transformOrigin: "50% 42%" }, effect.t);
            timeline.fromTo(
              target,
              { scale: 1 },
              { scale: punchZoomScale(effect.intensity), duration: inDuration, ease: "power2.out", immediateRender: false },
              effect.t,
            );
            timeline.to(
              target,
              { scale: 1, duration: outDuration, ease: "power2.inOut" },
              Math.max(effect.t + inDuration, effect.t + effect.dur - outDuration),
            );
          }
        });
      }

      timeline.pause();
      timeline.seek(timeRef.current, false);
      timelineRef.current = timeline;
      applyFrame(timeRef.current);
      return () => {
        timeline.kill();
        if (timelineRef.current === timeline) timelineRef.current = null;
      };
    }, [applyFrame, doc, layers.captions, layers.fx, layers.hero, styleId, supportsAlphaWebm]);

    // Propagate the document duration (fall back to real video metadata).
    useEffect(() => {
      setDuration(Math.max(0.5, doc.duration));
      onDuration?.(Math.max(0.5, doc.duration));
    }, [doc.duration, onDuration]);

    useImperativeHandle(
      ref,
      () => ({
        seek(time: number) {
          const master = videoRefs.current[0];
          const bounded = Math.max(0, Math.min(duration || doc.duration, time));
          if (master) {
            try {
              master.currentTime = bounded;
            } catch {
              // metadata not ready yet; the time is still applied to overlays.
            }
            for (const video of videoRefs.current) {
              if (video && video !== master) {
                try {
                  video.currentTime = bounded;
                } catch {}
              }
            }
          }
          timeRef.current = bounded;
          applyFrame(bounded);
          onTimeUpdate?.(bounded);
        },
        seekRelative(delta: number) {
          this.seek(timeRef.current + delta);
        },
        play() {
          const master = videoRefs.current[0];
          if (!master) return;
          if (master.currentTime >= (duration || doc.duration) - 0.03) master.currentTime = 0;
          void master.play().catch(() => setPlayingState(false));
        },
        pause() {
          videoRefs.current.forEach((video) => video?.pause());
          setPlayingState(false);
        },
        toggle() {
          if (playingRef.current) this.pause();
          else this.play();
        },
        getTime() {
          return timeRef.current;
        },
        isPlaying() {
          return playingRef.current;
        },
      }),
      [applyFrame, doc.duration, duration, onTimeUpdate, setPlayingState],
    );

    const markReady = useCallback(() => {
      if (readyRef.current) return;
      readyRef.current = true;
      onReady?.();
    }, [onReady]);

    const onMetadata = useCallback(
      (event: React.SyntheticEvent<HTMLVideoElement>) => {
        const next = event.currentTarget.duration;
        if (Number.isFinite(next) && next > 0.2) {
          setDuration(next);
          onDuration?.(next);
        }
        for (const video of videoRefs.current) {
          if (video && video !== event.currentTarget) {
            try {
              video.currentTime = event.currentTarget.currentTime;
            } catch {}
          }
        }
        markReady();
        applyFrame(timeRef.current);
        if (!didAutoplay.current) {
          didAutoplay.current = true;
          const master = videoRefs.current[0];
          if (autoPlay && sourceUrl && master) void master.play().catch(() => setPlayingState(false));
        }
      },
      [applyFrame, autoPlay, markReady, onDuration, setPlayingState, sourceUrl],
    );

    const toggleMute = useCallback(() => {
      const master = videoRefs.current[0];
      if (!master) return;
      const next = !muted;
      master.muted = next;
      setMuted(next);
      if (!next) void master.play().catch(() => {});
    }, [muted]);

    const activeCue = layers.sfx && activeCueKey
      ? doc.sfx.find((cue) => `${cue.id}:${cue.t}` === activeCueKey)
      : undefined;

    const stageWidth = STAGE_W * scale;
    const stageHeight = STAGE_H * scale;
    const segment = segmentIndex >= 0 ? doc.layout_segments[segmentIndex] : null;

    return (
      <div className="w-full">
        <div
          ref={hostRef}
          className="relative mx-auto overflow-hidden rounded-[20px] border border-white/10 bg-[#0B0C0F] shadow-[0_30px_90px_rgba(0,0,0,.55)]"
          style={{ width: "min(100%, 420px)", aspectRatio: "9 / 16" }}
          data-testid="composition-viewport"
        >
          <div
            className="relative overflow-hidden bg-[#0B0C0F]"
            style={{ width: stageWidth, height: stageHeight }}
          >
            <div
              ref={stageRef}
              data-composition-id={doc.clip_id}
              data-width={STAGE_W}
              data-height={STAGE_H}
              data-fps={doc.fps}
              style={{
                width: STAGE_W,
                height: STAGE_H,
                transform: `scale(${scale})`,
                transformOrigin: "0 0",
                position: "relative",
                overflow: "hidden",
                background: "#08090C",
              }}
            >
              <div ref={zoomRef} style={{ position: "absolute", inset: 0 }}>
                <div ref={shakeRef} style={{ position: "absolute", inset: 0 }}>
                  {Array.from({ length: slotCount }, (_, slot) => (
                    <video
                      key={slot}
                      ref={(element) => {
                        videoRefs.current[slot] = element;
                      }}
                      src={sourceUrl || undefined}
                      poster={slot === 0 ? posterUrl : undefined}
                      muted={slot !== 0 || muted}
                      playsInline
                      preload={slot === 0 ? "auto" : "metadata"}
                      disablePictureInPicture
                      className="absolute"
                      onLoadedMetadata={slot === 0 ? onMetadata : undefined}
                      onError={slot === 0 ? markReady : undefined}
                      style={{
                        display: slot === 0 ? "block" : "none",
                        background: "#08090C",
                        maxWidth: "none",
                        maxHeight: "none",
                      }}
                    />
                  ))}
                  {layers.hero && supportsAlphaWebm && doc.hero_text.map((hero, index) => {
                    if (!matchingMatteForHero(doc, hero)) return null;
                    const heroStyle = heroStyleFor(styleId);
                    const displayWord = heroStyle.uppercase ? hero.word.toUpperCase() : hero.word;
                    const heroFontSize = heroFontSizePx(displayWord, hero.width_pct, heroStyle.maxFontSize);
                    return (
                      <div
                        key={`hero-${hero.t0}-${index}`}
                        className="pointer-events-none absolute z-10 flex justify-center"
                        style={{
                          left: `${hero.x_pct - hero.width_pct / 2}%`,
                          top: `${hero.y_pct}%`,
                          width: `${hero.width_pct}%`,
                          transformOrigin: "50% 50%",
                          opacity: 0,
                        }}
                        ref={(element) => { heroRefs.current[index] = element; }}
                        data-start={hero.t0}
                        data-duration={hero.t1 - hero.t0}
                      >
                        <span
                          ref={(element) => { heroTextRefs.current[index] = element; }}
                          className="block whitespace-nowrap text-center leading-[.82]"
                          style={{
                            color: heroStyle.fill[hero.color_idx % heroStyle.fill.length],
                            fontFamily: heroStyle.fontFamily,
                            fontWeight: heroStyle.fontWeight,
                            fontSize: heroFontSize,
                            WebkitTextStroke: heroStyle.outlineWidth > 0 ? `${heroStyle.outlineWidth}px ${heroStyle.outline}` : undefined,
                            paintOrder: "stroke fill",
                            textShadow: heroStyle.glow,
                          }}
                        >
                          {displayWord}
                        </span>
                      </div>
                    );
                  })}
                  {layers.hero && supportsAlphaWebm && doc.matte_ranges.map((range, index) => {
                    if (!range.enabled || !range.qc.accepted || !range.proxy_path) return null;
                    const heroStyle = heroStyleFor(styleId);
                    const url = /^https?:\/\//i.test(range.proxy_path) ? range.proxy_path : apiPath(range.proxy_path);
                    return (
                      <video
                        key={`cutout-${range.t0}-${index}`}
                        ref={(element) => { cutoutRefs.current[index] = element; }}
                        src={url}
                        muted
                        playsInline
                        preload="auto"
                        className="pointer-events-none absolute inset-0 z-20 size-full"
                        style={{ objectFit: "fill", display: "none", filter: `drop-shadow(${heroStyle.subjectShadow})` }}
                        data-start={range.t0}
                        data-duration={range.t1 - range.t0}
                      />
                    );
                  })}
                </div>
              </div>

              {layers.layout && segment ? (
                <div
                  className="pointer-events-none absolute left-3 top-3 z-20 border border-white/15 bg-black/60 px-2 py-1 font-mono text-[10px] tracking-[0.14em] text-white/70 backdrop-blur"
                  data-testid="layout-badge"
                >
                  {segment.type.toUpperCase().replace("_", " ")}
                </div>
              ) : null}

              {layers.captions && (
                <div className="pointer-events-none absolute inset-x-0 z-30" style={{ bottom: CAPTION_BOTTOM_PX }}>
                  {doc.captions.map((caption, index) => {
                    const style = captionStyleFor(caption, styleId);
                    return (
                      <div
                        key={`${caption.t0}-${index}`}
                        ref={(element) => {
                          captionRefs.current[index] = element;
                        }}
                        className="absolute inset-x-0 flex justify-center opacity-0"
                        style={{ left: CAPTION_SIDE_PX, right: CAPTION_SIDE_PX }}
                        data-caption-index={index}
                        data-start={caption.t0}
                        data-duration={Math.max(0.05, caption.t1 - caption.t0)}
                      >
                        <div
                          className="flex max-w-[980px] flex-wrap items-baseline justify-center text-center"
                          style={{
                            gap: 32,
                            fontFamily: style.fontFamily,
                            fontWeight: style.fontWeight,
                            fontSize: style.fontSize,
                            lineHeight: 1.05,
                            letterSpacing: "-0.01em",
                            textTransform: style.uppercase ? "uppercase" : "none",
                            color: style.color,
                            WebkitTextStroke: style.stroke,
                            paintOrder: "stroke fill",
                            textShadow: style.textShadow,
                          }}
                        >
                          {caption.words.map((word, wordIndex) => {
                            const emphasis = caption.emphasis.includes(wordIndex);
                            return (
                              <span
                                key={`${word.t0}-${wordIndex}`}
                                data-word-index={wordIndex}
                                style={{ display: "inline-block", color: emphasis ? style.emphasisColor : style.color }}
                              >
                                {word.w}
                              </span>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {activeCue && (
                <div className="pointer-events-none absolute bottom-11 left-3 z-40">
                  <span className="rounded border border-amber-300/30 bg-amber-300/15 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-amber-200">
                    SFX cue · {activeCue.id} · {activeCue.lufs} LUFS
                  </span>
                </div>
              )}

              <div className="pointer-events-none absolute right-3 top-3 z-20 rounded border border-white/10 bg-black/55 px-2 py-1 font-mono text-[9px] tracking-[0.16em] text-white/55">
                COMPOSITION · {STAGE_W}×{STAGE_H}
              </div>

              {!sourceUrl && (
                <div className="absolute inset-0 z-10 flex items-center justify-center bg-[radial-gradient(circle_at_50%_35%,rgba(231,184,75,.14),rgba(8,9,12,.96)_62%)]">
                  <div className="max-w-[280px] px-6 text-center">
                    <div className="mx-auto mb-4 size-10 rounded-xl border border-white/10 bg-white/5" />
                    <p className="text-xs leading-5 text-white/55">Waiting for the clip media ticket…</p>
                  </div>
                </div>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={toggleMute}
            className="absolute bottom-3 right-3 z-40 rounded-md border border-white/15 bg-black/65 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-white/70 backdrop-blur hover:bg-black/80"
            aria-label={muted ? "Unmute preview" : "Mute preview"}
          >
            {muted ? "sound off" : "sound on"}
          </button>

          {playing && (
            <span className="pointer-events-none absolute bottom-3 left-3 z-40 rounded-md border border-emerald-300/30 bg-emerald-400/15 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-emerald-200">
              playing
            </span>
          )}
        </div>
      </div>
    );
  },
);

CompositionPreview.displayName = "CompositionPreview";
export default CompositionPreview;
