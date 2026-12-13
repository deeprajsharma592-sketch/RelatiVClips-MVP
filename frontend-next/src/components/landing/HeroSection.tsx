"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Link2, Pause, Play } from "lucide-react";
import SectionMarker from "./SectionMarker";
import { CLIPS, HERO, MEDIA } from "./content";

const focusRing =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2546D8] focus-visible:ring-offset-2 focus-visible:ring-offset-[#F3EFE4]";

const darkFocusRing =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FFCC00] focus-visible:ring-offset-2 focus-visible:ring-offset-[#101114]";

export default function HeroSection() {
  const heroClip = CLIPS[0];
  const videoRef = useRef<HTMLVideoElement>(null);
  const [isPlaying, setIsPlaying] = useState(Boolean(MEDIA.hero.video));

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");

    const syncPlayback = () => {
      if (motionPreference.matches) {
        video.pause();
      } else if (video.paused) {
        void video.play().catch(() => setIsPlaying(false));
      }
    };

    syncPlayback();
    motionPreference.addEventListener("change", syncPlayback);

    return () => motionPreference.removeEventListener("change", syncPlayback);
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
      aria-labelledby="hero-title"
      className="relative overflow-hidden bg-[#F3EFE4] text-[#141519]"
    >
      <div className="mx-auto w-full max-w-[1280px] px-5 pb-16 pt-8 sm:px-8 sm:pb-20 lg:px-10 lg:pb-24 lg:pt-12">
        <div className="grid gap-12 lg:grid-cols-11 lg:gap-12 xl:gap-16">
          {/* Left: the cold open copy */}
          <div className="lg:col-span-5 lg:pt-2">
            <SectionMarker timecode={HERO.timecode} label={HERO.marker} />

            <h1
              id="hero-title"
              className="mt-8 font-display text-[2.55rem] font-semibold leading-[0.97] tracking-[-0.045em] sm:mt-9 sm:text-[3.5rem] lg:text-[clamp(3rem,4.4vw,3.9rem)]"
            >
              <span className="sm:block">Turn any footage</span>{" "}
              <span className="sm:block">into clips that</span>{" "}
              <span className="sm:block">feel like you.</span>
            </h1>

            <p className="mt-6 max-w-[29rem] text-[15px] leading-7 text-[#4B5260] sm:text-base sm:leading-[1.75]">
              {HERO.deck}
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-4">
              <Link
                href="/signup"
                className={`group inline-flex min-h-12 items-center gap-2.5 rounded-full bg-[#141519] px-6 text-sm font-semibold text-[#F3EFE4] shadow-[0_8px_24px_-12px_rgba(20,21,25,0.55)] transition-colors duration-200 hover:bg-[#2546D8] motion-reduce:transition-none ${focusRing}`}
              >
                {HERO.primaryCta}
                <ArrowRight
                  aria-hidden="true"
                  className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transition-none"
                />
              </Link>

              <a
                href="#film"
                className={`group inline-flex min-h-12 items-center gap-2.5 rounded-full py-1 text-sm font-medium text-[#141519] transition-colors duration-200 hover:text-[#2546D8] motion-reduce:transition-none ${focusRing}`}
              >
                <span className="grid h-8 w-8 place-items-center rounded-full border border-[#141519]/20 transition-colors duration-200 group-hover:border-[#2546D8]/45 motion-reduce:transition-none">
                  <Play
                    aria-hidden="true"
                    className="h-2.5 w-2.5 translate-x-px fill-current"
                  />
                </span>
                <span className="underline decoration-[#141519]/25 decoration-1 underline-offset-[6px] transition-colors duration-200 group-hover:decoration-[#2546D8]/45 motion-reduce:transition-none">
                  {HERO.secondaryCta}
                </span>
              </a>
            </div>

            {/* A quiet, working-looking entry point for the source */}
            <div className="mt-8 sm:mt-9">
              <Link
                href="/signup"
                className={`group flex max-w-[430px] items-center gap-3 rounded-full border border-[#141519]/15 bg-[#FAF8F2] py-1.5 pl-4 pr-1.5 shadow-[0_1px_0_rgba(255,255,255,0.7)_inset,0_8px_24px_-18px_rgba(20,21,25,0.35)] transition-colors duration-200 hover:border-[#2546D8]/40 motion-reduce:transition-none ${focusRing}`}
              >
                <Link2
                  aria-hidden="true"
                  className="h-4 w-4 shrink-0 text-[#2546D8]"
                  strokeWidth={1.75}
                />
                <span className="min-w-0 flex-1 truncate text-[13px] text-[#4B5260] sm:text-sm">
                  Paste a YouTube link
                </span>
                <span
                  aria-hidden="true"
                  className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#2546D8] text-[#F3EFE4] transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transition-none"
                >
                  <ArrowRight className="h-4 w-4" />
                </span>
              </Link>
              <p className="mt-2.5 pl-4 text-[11px] text-[#4B5260]">
                YouTube · podcast · local file
              </p>
            </div>
          </div>

          {/* Right: the Astra film slot with an overlapping vertical cut */}
          <div className="relative lg:col-span-6 lg:pt-8">
            <div className="relative">
              <div
                id="film"
                className="relative scroll-mt-24 overflow-hidden rounded-[24px] border border-[#141519]/20 bg-[#101114] shadow-[0_30px_80px_-40px_rgba(20,21,25,0.65)]"
              >
                <div className="flex h-9 items-center justify-between gap-4 border-b border-[#F3EFE4]/10 px-3.5 sm:px-4">
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#FFCC00]"
                    />
                    <span className="truncate text-[11px] font-medium text-[#F3EFE4]/75">
                      {MEDIA.hero.label}
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    <span
                      aria-hidden="true"
                      className="hidden items-center gap-[3px] sm:flex"
                    >
                      {Array.from({ length: 3 }).map((_, index) => (
                        <span
                          key={index}
                          className="h-1 w-3 rounded-[1px] bg-[#F3EFE4]/15"
                        />
                      ))}
                    </span>
                    <span className="font-mono text-[11px] tabular-nums text-[#F3EFE4]/55">
                      {MEDIA.hero.video ? "16:9 · 5s" : "16:9 · slate"}
                    </span>
                  </div>
                </div>

                <div className="relative aspect-video w-full overflow-hidden bg-[#101114]">
                  {MEDIA.hero.video ? (
                    <video
                      ref={videoRef}
                      aria-label="The RelatiV film, a muted five second loop"
                      autoPlay
                      muted
                      loop
                      playsInline
                      preload="metadata"
                      poster={MEDIA.hero.poster}
                      tabIndex={-1}
                      onPlay={() => setIsPlaying(true)}
                      onPause={() => setIsPlaying(false)}
                      className="absolute inset-0 h-full w-full object-cover"
                    >
                      <source src={MEDIA.hero.video} type="video/mp4" />
                    </video>
                  ) : (
                    <Image
                      src={MEDIA.hero.poster}
                      alt="The RelatiV film slate: a 90 second cut shaped by your taste, Astra cut coming soon"
                      fill
                      priority
                      sizes="(min-width: 1024px) 56vw, 100vw"
                      className="object-cover"
                    />
                  )}
                  <span
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 ring-1 ring-inset ring-[#F3EFE4]/[0.06]"
                  />
                </div>

                {MEDIA.hero.video ? (
                  <div className="flex h-11 items-center gap-3 border-t border-[#F3EFE4]/10 px-3.5 sm:px-4">
                    <button
                      type="button"
                      onClick={togglePlayback}
                      aria-label={isPlaying ? "Pause the film" : "Play the film"}
                      className={`grid h-7 w-7 shrink-0 place-items-center rounded-full border border-[#F3EFE4]/20 text-[#F3EFE4] transition-colors duration-200 hover:border-[#FFCC00] hover:text-[#FFCC00] motion-reduce:transition-none ${darkFocusRing}`}
                    >
                      {isPlaying ? (
                        <Pause aria-hidden="true" className="h-3 w-3 fill-current" />
                      ) : (
                        <Play
                          aria-hidden="true"
                          className="h-3 w-3 translate-x-px fill-current"
                        />
                      )}
                    </button>

                    <div
                      aria-hidden="true"
                      className="relative h-[3px] flex-1 overflow-hidden rounded-full bg-[#F3EFE4]/15"
                    >
                      <span className="absolute inset-y-0 left-0 w-[38%] rounded-full bg-[#FFCC00]" />
                      <span className="absolute left-[38%] top-1/2 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#F3EFE4]" />
                    </div>

                    <span className="shrink-0 font-mono text-[11px] tabular-nums text-[#F3EFE4]/55">
                      00:02 / 00:05
                    </span>
                  </div>
                ) : (
                  <div className="flex h-11 items-center gap-3 border-t border-[#F3EFE4]/10 px-3.5 sm:px-4">
                    <span className="shrink-0 font-mono text-[10px] tracking-[0.04em] text-[#FFCC00]/85">
                      ASTRA CUT
                    </span>
                    <div
                      aria-hidden="true"
                      className="relative h-[3px] flex-1 overflow-hidden rounded-full bg-[#F3EFE4]/15"
                    >
                      <span className="absolute inset-y-0 left-0 w-[3%] rounded-full bg-[#FFCC00]" />
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-[#F3EFE4]/50">
                      coming soon
                    </span>
                  </div>
                )}
              </div>

              <div className={`mt-5 flex items-start gap-4 lg:absolute lg:bottom-[52px] lg:z-10 lg:mt-0 lg:block lg:w-[140px] xl:w-[160px] ${MEDIA.hero.video ? "lg:-left-9" : "lg:-right-8"}`}>
                <div className="relative aspect-[9/16] w-[128px] shrink-0 overflow-hidden rounded-[18px] border-[3px] border-[#F3EFE4] bg-[#101114] shadow-[0_22px_50px_-18px_rgba(20,21,25,0.6)] sm:w-[144px] lg:w-full">
                  <Image
                    src={heroClip.image}
                    alt={`${heroClip.title}, vertical clip preview`}
                    fill
                    sizes="(min-width: 1280px) 160px, (min-width: 1024px) 140px, (min-width: 640px) 144px, 128px"
                    className="object-cover"
                  />
                  <span
                    aria-hidden="true"
                    className="absolute inset-0 bg-gradient-to-t from-[#101114]/85 via-[#101114]/10 to-transparent"
                  />
                  <span
                    aria-hidden="true"
                    className="absolute right-2 top-2 grid h-6 w-6 place-items-center rounded-full bg-[#FFCC00] text-[#141519] shadow-[0_2px_8px_rgba(20,21,25,0.25)]"
                  >
                    <Play className="h-2.5 w-2.5 translate-x-px fill-current" />
                  </span>
                  <div className="absolute inset-x-0 bottom-0 p-2.5">
                    <p className="text-[11px] font-medium leading-[1.3] text-[#F3EFE4]">
                      {heroClip.title}
                    </p>
                    <p className="mt-1 flex items-center gap-1.5 font-mono text-[11px] tabular-nums text-[#F3EFE4]/80">
                      <span>{heroClip.duration}</span>
                      <span
                        aria-hidden="true"
                        className="h-px w-2 bg-[#F3EFE4]/30"
                      />
                      <span>{heroClip.platform}</span>
                    </p>
                  </div>
                </div>

                <div className="pt-1 lg:hidden">
                  <p className="font-mono text-[11px] tabular-nums text-[#4B5260]">
                    Clip 01 · {heroClip.duration}
                  </p>
                  <p className="mt-1.5 max-w-[190px] text-[13px] font-medium leading-snug text-[#141519]">
                    {heroClip.title}
                  </p>
                  <p className="mt-1 text-[11px] text-[#4B5260]">
                    Framed for {heroClip.platform}
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-4 flex items-start gap-2.5">
              <span
                aria-hidden="true"
                className="mt-[5px] h-1.5 w-1.5 shrink-0 rounded-[1px] bg-[#FFCC00]"
              />
              <p className="text-[11px] leading-relaxed text-[#4B5260]">
                {MEDIA.hero.note}
              </p>
            </div>
          </div>
        </div>

        {/* Registration strip: a thin seam into the next scene */}
        <div className="mt-16 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-[#141519]/14 pt-4 lg:mt-20">
          <span aria-hidden="true" className="flex items-center gap-[3px]">
            {Array.from({ length: 7 }).map((_, index) => (
              <span
                key={index}
                className="h-[3px] w-5 rounded-[1px] bg-[#141519]/15"
              />
            ))}
          </span>
          <span className="font-mono text-[11px] text-[#4B5260]">
            Reel 01 · {HERO.marker}
          </span>
          <span className="ml-auto hidden font-mono text-[11px] tabular-nums text-[#4B5260] md:inline">
            {MEDIA.hero.video ? "Muted loop · 5s" : "Slate · Astra cut"}
          </span>
          <span className="ml-auto font-mono text-[11px] tabular-nums text-[#4B5260] md:ml-6">
            {HERO.timecode} — 00:08
          </span>
        </div>
      </div>
    </section>
  );
}
