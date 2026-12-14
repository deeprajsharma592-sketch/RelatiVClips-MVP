"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Play, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { UseCaseDemoView } from "@/lib/use-case-demos";

type UseCaseDemoGalleryProps = {
  demos: UseCaseDemoView[];
};

export default function UseCaseDemoGallery({ demos }: UseCaseDemoGalleryProps) {
  const [active, setActive] = useState<UseCaseDemoView | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const [previewFailed, setPreviewFailed] = useState<string[]>([]);
  const [canPreview, setCanPreview] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const previewVideos = useRef<Record<string, HTMLVideoElement | null>>({});

  useEffect(() => {
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    const pointerQuery = window.matchMedia("(hover: hover) and (pointer: fine)");
    const update = () => setCanPreview(!motionQuery.matches && pointerQuery.matches);
    update();
    motionQuery.addEventListener("change", update);
    pointerQuery.addEventListener("change", update);
    return () => {
      motionQuery.removeEventListener("change", update);
      pointerQuery.removeEventListener("change", update);
    };
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (active && !dialog.open) {
      dialog.showModal();
      closeButtonRef.current?.focus();
    } else if (!active && dialog.open) {
      dialog.close();
    }
  }, [active]);

  useEffect(() => {
    if (!active) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [active]);

  function startPreview(demo: UseCaseDemoView) {
    if (!canPreview || demo.isPlaceholder || previewFailed.includes(demo.key)) return;
    setHovered(demo.key);
    const video = previewVideos.current[demo.key];
    if (!video) return;
    if (video.getAttribute("src") !== demo.videoUrl) {
      video.setAttribute("src", demo.videoUrl);
      video.load();
    }
    try {
      video.currentTime = 0;
    } catch {
      // The browser may not allow seeking before metadata has loaded.
    }
    const playback = video.play();
    if (playback) void playback.catch(() => {});
  }

  function stopPreview(key: string) {
    setHovered((current) => (current === key ? null : current));
    setPreviewing((current) => (current === key ? null : current));
    const video = previewVideos.current[key];
    if (!video) return;
    video.pause();
    video.removeAttribute("src");
    video.load();
  }

  function openDemo(demo: UseCaseDemoView) {
    stopPreview(demo.key);
    setActive(demo);
  }

  const playbackError = active ? previewFailed.includes(active.key) : false;

  return (
    <>
      <div className="-mx-5 mt-9 flex snap-x snap-mandatory gap-4 overflow-x-auto px-5 pb-3 sm:-mx-8 sm:px-8 lg:mx-0 lg:grid lg:grid-cols-3 lg:gap-x-6 lg:overflow-visible lg:px-0 lg:pb-0">
        {demos.map((demo, index) => (
          <div
            key={demo.key}
            className={`w-[78vw] max-w-[330px] shrink-0 snap-start lg:mx-auto lg:w-full lg:max-w-[330px] ${
              index === 1 ? "lg:mt-12 xl:mt-16" : index === 2 ? "lg:mt-6 xl:mt-8" : ""
            }`}
          >
            {demo.isPlaceholder ? (
              <article>
                <div className="mb-3 flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.16em]">
                  <span className="font-semibold text-[#2546D8]">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span aria-hidden="true" className="h-px w-6 bg-[#2546D8]/40" />
                  <span className="text-[#666E7D]">{demo.tag}</span>
                </div>
                <div
                  className="relative aspect-[9/16] overflow-hidden rounded-[20px] border border-[#141519]/10"
                  style={{ background: demo.gradient }}
                >
                  <div
                    aria-hidden="true"
                    className="absolute inset-0 opacity-25 [background-image:linear-gradient(rgba(255,255,255,.16)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.12)_1px,transparent_1px)] [background-size:28px_28px]"
                  />
                  <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/55 to-transparent p-4 font-mono text-[9px] uppercase tracking-[0.14em] text-white/80">
                    Demo slot
                  </span>
                </div>
                <div className="mt-4 border-t border-[#141519]/15 pt-3">
                  <div className="flex items-center justify-between font-mono text-[9px] uppercase tracking-[0.16em] text-[#666E7D]">
                    <span>Coming soon</span>
                    <span>Demo slot</span>
                  </div>
                  <h3 className="mt-2.5 font-display text-[clamp(1.2rem,1.7vw,1.4rem)] font-semibold leading-[1.08] tracking-[-0.035em] text-[#141519]">
                    {demo.title}
                  </h3>
                  <p className="mt-2 text-[12px] leading-[1.55] text-[#666E7D]">
                    {demo.sourceTitle}
                  </p>
                </div>
              </article>
            ) : (
              <article>
                <div className="mb-3 flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.16em]">
                  <span className="font-semibold text-[#2546D8]">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span aria-hidden="true" className="h-px w-6 bg-[#2546D8]/40" />
                  <span className="text-[#666E7D]">{demo.tag}</span>
                  <span className="ml-auto tabular-nums text-[#666E7D]">9:16</span>
                </div>

                <button
                  type="button"
                  aria-label={`Play clip “${demo.title}”, ${demo.durationLabel}, from “${demo.sourceTitle}”`}
                  aria-haspopup="dialog"
                  onClick={() => openDemo(demo)}
                  onPointerEnter={() => startPreview(demo)}
                  onPointerLeave={() => stopPreview(demo.key)}
                  onBlur={() => stopPreview(demo.key)}
                  className="group block w-full rounded-[20px] bg-[#101114] p-[5px] text-left ring-1 ring-[#141519]/20 transition duration-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2546D8] focus-visible:ring-offset-4 focus-visible:ring-offset-[#F6F3EC] motion-safe:hover:-translate-y-1 motion-safe:hover:shadow-[0_24px_50px_-28px_rgba(20,21,25,0.55)]"
                >
                  <span className="relative block aspect-[9/16] overflow-hidden rounded-[15px] bg-[#E8E3D7]">
                    <Image
                      src={demo.poster}
                      alt=""
                      fill
                      quality={82}
                      sizes="(min-width: 1024px) 330px, 78vw"
                      className="object-cover transition duration-700 motion-safe:group-hover:scale-[1.015]"
                    />
                    <video
                      ref={(node) => {
                        previewVideos.current[demo.key] = node;
                      }}
                      poster={demo.poster}
                      muted
                      loop
                      playsInline
                      preload="metadata"
                      aria-hidden="true"
                      onPlaying={() => setPreviewing(demo.key)}
                      onError={() =>
                        setPreviewFailed((current) =>
                          current.includes(demo.key) ? current : [...current, demo.key],
                        )
                      }
                      className={`absolute inset-0 size-full object-cover transition-opacity duration-300 ${
                        hovered === demo.key && !previewFailed.includes(demo.key)
                          ? "opacity-100"
                          : "opacity-0"
                      }`}
                    />

                    <span className="absolute right-2.5 top-2.5 rounded-[3px] bg-[#141519]/90 px-2 py-1 font-mono text-[9.5px] tabular-nums text-[#F6F3EC] ring-1 ring-white/15">
                      {demo.durationLabel}
                    </span>

                    <span
                      aria-hidden="true"
                      className={`pointer-events-none absolute inset-0 grid place-items-center transition-opacity duration-300 ${
                        previewing === demo.key && !previewFailed.includes(demo.key)
                          ? "opacity-0"
                          : "opacity-100"
                      }`}
                    >
                      <span className="grid size-11 place-items-center rounded-full bg-[#F6F3EC] text-[#141519] shadow-[0_10px_30px_rgba(0,0,0,0.28)] transition duration-300 group-hover:scale-105">
                        <Play size={16} className="ml-0.5 fill-current" />
                      </span>
                    </span>
                  </span>
                </button>

                <div className="mt-4 border-t border-[#141519]/15 pt-3">
                  <div className="flex items-center justify-between gap-3 font-mono text-[9px] font-semibold uppercase tracking-[0.16em]">
                    <span className="text-[#2546D8]">{demo.category}</span>
                    <span className="text-[#666E7D]">{demo.clipCount} cuts</span>
                  </div>
                  <h3 className="mt-2.5 line-clamp-2 min-h-[2.2em] font-display text-[clamp(1.2rem,1.7vw,1.4rem)] font-semibold leading-[1.08] tracking-[-0.035em] text-[#141519] text-balance">
                    {demo.title}
                  </h3>
                  <p className="mt-2 line-clamp-2 text-[12px] leading-[1.55] text-[#666E7D]">
                    From “{demo.sourceTitle}”
                  </p>
                  <div className="mt-3 flex items-center justify-between gap-3">
                    <Link
                      href={demo.sourceHref}
                      className="inline-flex min-h-8 items-center gap-1 font-mono text-[9px] font-semibold uppercase tracking-[0.12em] text-[#2546D8] transition hover:text-[#141519]"
                      aria-label={`Watch source video: ${demo.sourceTitle}`}
                    >
                      Watch source
                      <ArrowUpRight size={11} aria-hidden="true" />
                    </Link>
                    <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-[#666E7D]">
                      {demo.sourceDurationLabel} source
                    </span>
                  </div>
                </div>
              </article>
            )}
          </div>
        ))}
      </div>

      <dialog
        ref={dialogRef}
        aria-labelledby="use-case-demo-modal-title"
        onClose={() => setActive(null)}
        onClick={(event) => {
          if (event.target === event.currentTarget) setActive(null);
        }}
        className="m-auto max-h-[92vh] w-[min(calc(100vw-2rem),1040px)] overflow-visible bg-transparent p-0 text-white [&::backdrop]:bg-[#08090C]/85 [&::backdrop]:backdrop-blur-sm"
      >
        {active ? (
          <div className="relative grid max-h-[92vh] overflow-y-auto rounded-[26px] border border-white/10 bg-[#101116] shadow-[0_40px_100px_rgba(0,0,0,0.5)] md:grid-cols-[minmax(0,1fr)_320px] md:overflow-hidden">
            <button
              ref={closeButtonRef}
              type="button"
              onClick={() => setActive(null)}
              aria-label="Close clip preview"
              className="absolute right-4 top-4 z-20 grid size-9 place-items-center rounded-full border border-white/15 bg-black/35 text-white/80 backdrop-blur-md transition hover:bg-white hover:text-[#141519] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
            >
              <X size={16} aria-hidden="true" />
            </button>

            <div className="flex min-h-0 items-center justify-center overflow-hidden bg-black p-3 sm:p-5 md:p-7">
              {playbackError ? (
                <div className="max-w-[260px] py-16 text-center">
                  <p className="text-sm text-white/70">This preview couldn’t load.</p>
                  <Link
                    href={active.sourceHref}
                    className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-white underline decoration-white/30 underline-offset-4"
                  >
                    Watch the source demo
                    <ArrowUpRight size={12} aria-hidden="true" />
                  </Link>
                </div>
              ) : (
                <video
                  key={active.key}
                  src={active.videoUrl}
                  poster={active.poster}
                  controls
                  autoPlay={canPreview}
                  playsInline
                  preload="metadata"
                  aria-label={`${active.title} vertical preview`}
                  onError={() => setPreviewFailed((current) => [...current, active.key])}
                  className="max-h-[48vh] w-auto max-w-full rounded-xl bg-black sm:max-h-[54vh] md:max-h-[72vh]"
                />
              )}
            </div>

            <aside className="flex flex-col p-5 sm:p-6 md:overflow-y-auto">
              <p className="font-mono text-[9px] font-semibold uppercase tracking-[0.18em] text-white/40">
                {active.tag}
              </p>
              <h3
                id="use-case-demo-modal-title"
                className="mt-3 font-display text-[clamp(1.4rem,2.4vw,1.9rem)] font-semibold leading-[1.05] tracking-[-0.04em] text-white"
              >
                {active.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-white/55">{active.sourceTitle}</p>

              <dl className="mt-6 grid grid-cols-2 gap-x-4 gap-y-4 border-y border-white/10 py-5 text-xs">
                <div>
                  <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-white/35">
                    Clip
                  </dt>
                  <dd className="mt-1 text-white/80">{active.durationLabel}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-white/35">
                    Source
                  </dt>
                  <dd className="mt-1 text-white/80">{active.sourceDurationLabel}</dd>
                </div>
                <div>
                  <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-white/35">
                    Format
                  </dt>
                  <dd className="mt-1 text-white/80">9:16 captioned</dd>
                </div>
                <div>
                  <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-white/35">
                    Library
                  </dt>
                  <dd className="mt-1 text-white/80">{active.clipCount} cuts</dd>
                </div>
              </dl>

              <div className="mt-auto flex flex-col gap-2 pt-5">
                <Link
                  href={active.sourceHref}
                  className="inline-flex min-h-11 items-center justify-between gap-2 rounded-full bg-white px-4 text-sm font-semibold text-[#141519] transition hover:bg-[#E8E3D8]"
                >
                  Watch all {active.clipCount} cuts
                  <ArrowUpRight size={14} aria-hidden="true" />
                </Link>
                <Link
                  href="/signup?next=%2Fdashboard"
                  className="inline-flex min-h-11 items-center justify-between gap-2 rounded-full border border-white/15 px-4 text-sm font-semibold text-white/85 transition hover:border-white/35 hover:text-white"
                >
                  Make your own
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
            </aside>
          </div>
        ) : null}
      </dialog>
    </>
  );
}
