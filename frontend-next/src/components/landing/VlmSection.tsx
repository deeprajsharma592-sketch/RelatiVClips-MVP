"use client";

import Image from "next/image";
import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import SectionMarker from "./SectionMarker";
import { MEDIA } from "./content";

/**
 * 01:04 — The eye.
 *
 * A video frame treated like a monitor in an edit bay: chrome, a timecode,
 * and CSS-drawn analysis tags. Autoplay only starts when motion is allowed;
 * the play control is always available for manual review.
 */

const FILMSTRIP = [
  { src: "/thumb_l2.jpg", time: "00:04" },
  { src: "/thumb_l3.jpg", time: "00:13" },
  { src: "/thumb_l4.jpg", time: "00:27" },
] as const;

export default function VlmSection() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let cancelled = false;

    // For reduced motion, hold on a frame with real footage instead of the
    // branded poster so the annotations still read as an edit-bay review.
    const holdFrame = () => {
      if (cancelled || !Number.isFinite(video.duration) || video.duration <= 2.4) {
        return;
      }
      video.currentTime = 2.4;
    };

    const syncPreference = () => {
      if (motionQuery.matches) {
        video.pause();
        if (video.readyState >= 1) {
          holdFrame();
        } else {
          video.addEventListener("loadedmetadata", holdFrame, { once: true });
        }
        return;
      }
      if (video.paused) {
        void video.play().catch(() => setIsPlaying(false));
      }
    };

    if (motionQuery.matches) {
      syncPreference();
    } else {
      void video.play().catch(() => setIsPlaying(false));
    }

    motionQuery.addEventListener("change", syncPreference);
    return () => {
      cancelled = true;
      video.removeEventListener("loadedmetadata", holdFrame);
      motionQuery.removeEventListener("change", syncPreference);
    };
  }, []);

  const togglePlayback = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      void video.play().catch(() => setIsPlaying(false));
    } else {
      video.pause();
    }
  };

  return (
    <section
      id="landing-eye"
      aria-labelledby="landing-eye-title"
      className="border-y border-[#141519]/[0.14] bg-[#FAF8F2]"
    >
      <div className="mx-auto w-full max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32">
        <div className="grid gap-12 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] lg:items-center lg:gap-16 xl:gap-20">
          <figure className="min-w-0">
            <div className="overflow-hidden rounded-[24px] border border-[#141519]/[0.14] bg-[#101114] p-2.5 shadow-[0_28px_70px_-38px_rgba(20,21,25,0.55)] sm:p-3">
              <div className="flex items-center justify-between gap-3 px-1.5 pb-2.5 font-mono text-[9px] leading-none text-[#F3EFE4]/55 sm:text-[10px]">
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#FFCC00]"
                  />
                  shot 04 · vlm pass
                </span>
                <span className="tabular-nums">00:03:12:04</span>
              </div>

              <div className="relative aspect-video overflow-hidden rounded-[14px] bg-[#0A0B0D]">
                <video
                  ref={videoRef}
                  src={MEDIA.brain.video}
                  poster={MEDIA.brain.poster}
                  muted
                  loop
                  playsInline
                  preload="metadata"
                  aria-label="Vision-language pass over source footage, annotated with subject, scene cut, safe zone, and on-screen text cues"
                  onPlay={() => setIsPlaying(true)}
                  onPause={() => setIsPlaying(false)}
                  className="h-full w-full object-cover saturate-[0.82]"
                />

                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 opacity-[0.16]"
                >
                  <span className="absolute inset-y-0 left-1/3 border-l border-[#F3EFE4]" />
                  <span className="absolute inset-y-0 left-2/3 border-l border-[#F3EFE4]" />
                  <span className="absolute inset-x-0 top-1/3 border-t border-[#F3EFE4]" />
                  <span className="absolute inset-x-0 top-2/3 border-t border-[#F3EFE4]" />
                </div>

                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0"
                >
                  {/* 9:16 caption safe zone */}
                  <div className="absolute inset-y-0 left-1/2 w-[56.25%] -translate-x-1/2 border-x border-dashed border-[#F3EFE4]/45">
                    <span className="absolute left-1/2 top-2 -translate-x-1/2 whitespace-nowrap bg-[#101114]/75 px-1.5 py-0.5 font-mono text-[8px] leading-none text-[#F3EFE4]/80 sm:text-[9px]">
                      safe zone · 9:16
                    </span>
                  </div>

                  {/* Subject */}
                  <div className="absolute left-[27%] top-[26%] h-[44%] w-[20%] border border-[#FFCC00]">
                    <span className="absolute -top-[15px] left-[-1px] bg-[#FFCC00] px-1.5 py-[3px] font-mono text-[8px] leading-none text-[#141519] sm:text-[9px]">
                      subject
                    </span>
                  </div>

                  {/* Scene cut */}
                  <div className="absolute inset-y-[10%] left-[66%] border-l border-dashed border-[#7C9BFF]">
                    <span className="absolute left-1.5 top-0 whitespace-nowrap bg-[#2546D8] px-1.5 py-[3px] font-mono text-[8px] leading-none text-[#F3EFE4] sm:text-[9px]">
                      scene cut
                    </span>
                  </div>

                  {/* On-screen text */}
                  <div className="absolute bottom-[12%] left-1/2 h-[13%] w-[34%] -translate-x-1/2 border border-[#F3EFE4]/65">
                    <span className="absolute -top-[15px] left-[-1px] whitespace-nowrap bg-[#2546D8] px-1.5 py-[3px] font-mono text-[8px] leading-none text-[#F3EFE4] sm:text-[9px]">
                      on-screen text
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between gap-3 px-1.5 pt-2.5">
                <span className="font-mono text-[9px] leading-none text-[#F3EFE4]/55 sm:text-[10px]">
                  frame 1847 / 2400
                </span>
                <button
                  type="button"
                  onClick={togglePlayback}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#F3EFE4]/20 px-2.5 py-1 font-mono text-[9px] leading-none text-[#F3EFE4]/75 transition-colors hover:border-[#FFCC00]/70 hover:text-[#FFCC00] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#FFCC00] sm:text-[10px]"
                >
                  {isPlaying ? (
                    <Pause aria-hidden="true" className="h-3 w-3" strokeWidth={2} />
                  ) : (
                    <Play aria-hidden="true" className="h-3 w-3" strokeWidth={2} />
                  )}
                  {isPlaying ? "pause" : "play"}
                </button>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-3 gap-2">
              {FILMSTRIP.map((frame) => (
                <div
                  key={frame.src}
                  className="relative aspect-[16/7] overflow-hidden rounded-[8px] border border-[#141519]/[0.14] bg-[#101114]"
                >
                  <Image
                    src={frame.src}
                    alt=""
                    fill
                    sizes="(min-width: 1024px) 210px, 30vw"
                    className="object-cover"
                  />
                  <span className="absolute bottom-1 right-1 rounded-[2px] bg-[#101114]/80 px-1 py-0.5 font-mono text-[8px] leading-none text-[#F3EFE4]/80 sm:text-[9px]">
                    {frame.time}
                  </span>
                </div>
              ))}
            </div>

            <figcaption className="mt-2.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 font-mono text-[10px] leading-relaxed text-[#6B6F78]">
              <span>sampled frames · source 01</span>
              <span>subject · scene cut · safe zone · text</span>
            </figcaption>
          </figure>

          <div className="min-w-0 lg:pl-2 xl:pl-4">
            <SectionMarker timecode="01:04" label="The eye" />
            <h2
              id="landing-eye-title"
              className="mt-6 max-w-[560px] font-display text-[clamp(2.15rem,4vw,3.6rem)] font-semibold leading-[1.02] tracking-[-0.04em] text-[#141519]"
            >
              <span className="block">It doesn’t just hear the transcript.</span>
              <span className="block">It sees the shot.</span>
            </h2>

            <div className="mt-6 max-w-[470px] space-y-4 text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
              <p>
                Most clippers start and end with the transcript. RelatiV watches
                the shot too: which faces are in frame, where the shot cuts, and
                what text lands over the picture.
              </p>
              <p>
                That extra pass is how it catches the reaction before the
                punchline, the visual beat the audio misses, and the caption
                that would have covered a face.
              </p>
            </div>

            <blockquote className="mt-8 border-l-2 border-[#FFCC00] pl-5 sm:mt-10 lg:mt-12">
              <p className="font-fraunces-italic text-[22px] leading-[1.28] text-[#141519] sm:text-[26px] lg:text-[28px]">
                “A vision-language model with taste. Not a transcript
                highlighter.”
              </p>
            </blockquote>
          </div>
        </div>
      </div>
    </section>
  );
}
