"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import { Figtree } from "next/font/google";
import { ArrowLeft, ArrowRight, Bell, ChevronDown, ChevronsLeft, Clapperboard, Zap } from "lucide-react";
import BrandLogo from "./BrandLogo";
import { CREATE, PUBLISH, type NavItem } from "./dashboard/studioNavigation";
import styles from "./StudioShowcase.module.css";

const figtree = Figtree({ subsets: ["latin"], display: "swap" });

interface StudioVideo {
  title: string;
  poster: string;
  src: string;
  contain?: boolean;
}

const VIDEOS: StudioVideo[] = [
  { title: "How RelatiV works", poster: "/relativ-hero-split-poster.jpg", src: "/relativ-hero-split.mp4" },
  { title: "Finding the best moments", poster: "/relativ-tracking-demo-poster.jpg", src: "/relativ-tracking-demo.mp4" },
  {
    title: "Reframing clips and adding captions",
    poster: "/videos/relativ-studio-captions-poster.jpg",
    src: "/videos/relativ-studio-captions.mp4",
    contain: true,
  },
];

const MOBILE_VIDEOS = VIDEOS.filter((video) => video.src);

function PreviewGroup({ title, items }: { title: string; items: NavItem[] }) {
  return (
    <div className={styles.group}>
      <div className={styles.groupTitle}>{title}<ChevronDown /></div>
      {items.map(({ id, label, icon: Icon }) => (
        <div className={styles.navItem} key={id}><Icon />{label}</div>
      ))}
    </div>
  );
}

export default function StudioShowcase() {
  const sectionRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLDivElement>(null);
  const slideRefs = useRef<(HTMLElement | null)[]>([]);
  const videoRefs = useRef<(HTMLVideoElement | null)[]>([]);
  const [compact, setCompact] = useState(false);
  const [active, setActive] = useState(0);
  const videos = compact ? MOBILE_VIDEOS : VIDEOS;
  const atEnd = active === videos.length - 1;

  useEffect(() => {
    const query = window.matchMedia("(max-width: 800px), (max-height: 500px) and (pointer: coarse)");
    const syncLayout = () => {
      setCompact(query.matches);
      setActive(0);
      railRef.current?.scrollTo({ left: 0, behavior: "instant" });
    };
    syncLayout();
    query.addEventListener("change", syncLayout);
    return () => query.removeEventListener("change", syncLayout);
  }, []);

  useEffect(() => {
    const section = sectionRef.current;
    const panel = panelRef.current;
    if (compact || !section || !panel) return;

    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let amount = 0;
    let frame = 0;

    const update = () => {
      const rect = section.getBoundingClientRect();
      const vh = window.innerHeight || 800;
      const start = vh * 0.85;
      const end = vh * 0.2;
      const goal = motion.matches ? 1 : Math.min(1, Math.max(0, (start - rect.top) / (start - end)));

      amount += motion.matches ? goal - amount : (goal - amount) * 0.14;
      if (Math.abs(goal - amount) < 0.001) amount = goal;

      panel.style.transform = `translateY(${28 * (1 - amount)}px) scale(${0.76 + 0.24 * amount})`;
      panel.style.setProperty("--offset", `${3 * (1 - amount)}cqw`);

      frame = amount === goal ? 0 : window.requestAnimationFrame(update);
    };

    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };

    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });

    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [compact]);

  useEffect(() => {
    const player = videoRefs.current[active];
    if (!player) return;

    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    const syncPlayback = () => {
      if (!visible || motion.matches || document.hidden) {
        player.pause();
      } else {
        player.muted = true;
        void player.play().catch(() => {});
      }
    };
    const observer = new IntersectionObserver(
      ([entry]) => {
        visible = entry.isIntersecting;
        syncPlayback();
      },
      { rootMargin: "120px 0px", threshold: 0 },
    );

    observer.observe(player);
    motion.addEventListener("change", syncPlayback);
    document.addEventListener("visibilitychange", syncPlayback);
    return () => {
      observer.disconnect();
      motion.removeEventListener("change", syncPlayback);
      document.removeEventListener("visibilitychange", syncPlayback);
      player.pause();
    };
  }, [active, compact]);

  const getStep = () => {
    if (videos.length < 2) return 1;
    const first = slideRefs.current[0];
    const second = slideRefs.current[1];
    if (!first || !second) return 1;
    return second.offsetLeft - first.offsetLeft || 1;
  };

  const go = (index: number) => {
    const rail = railRef.current;
    if (!rail) return;
    const clamped = Math.max(0, Math.min(index, videos.length - 1));
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    rail.scrollTo({
      left: clamped * getStep(),
      behavior: reduced ? "instant" : "smooth",
    });
  };

  const handleRailScroll = () => {
    const rail = railRef.current;
    if (!rail) return;
    const index = Math.min(videos.length - 1, Math.max(0, Math.round(rail.scrollLeft / getStep())));
    if (index !== active) setActive(index);
  };

  return (
    <section
      ref={sectionRef}
      className={`${styles.section} ${figtree.className}`}
      aria-label="RelatiV Studio video walkthroughs"
    >
      <div ref={panelRef} className={styles.panel}>
        <div className={styles.inside}>
          <aside className={styles.aside} aria-hidden="true">
            <div className={styles.brand}>
              <BrandLogo className={styles.logo} iconWidth={30} />
              <ChevronsLeft />
            </div>
            <PreviewGroup title="Create" items={CREATE} />
            <div className={styles.active}><Clapperboard /> My clips</div>
            <PreviewGroup title="Publish" items={PUBLISH} />
            <div className={styles.profile}>
              <Image src="/hero-wheel/lime-blazer-4x5.jpg" width={40} height={40} alt="" />
              <span>Creator<small>RelatiV Pro</small></span>
              <ChevronDown />
            </div>
          </aside>

          <div className={styles.main}>
            <div className={styles.headerRow}>
              <h2 className={styles.heading}>Studio</h2>
              <div className={styles.account} aria-hidden="true">
                <Bell />
                <span><Zap /> 60 credits</span>
              </div>
              <div className={styles.controls}>
                <span aria-live="polite">
                  {active + 1} / {videos.length}
                </span>
                <button
                  type="button"
                  onClick={() => go(active - 1)}
                  disabled={active === 0}
                  aria-label="Previous video"
                >
                  <ArrowLeft aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => go(active + 1)}
                  disabled={atEnd}
                  aria-label="Next video"
                >
                  <ArrowRight aria-hidden="true" />
                </button>
              </div>
            </div>

            <div
              ref={railRef}
              className={styles.rail}
              tabIndex={0}
              role="region"
              aria-label="Studio videos"
              onScroll={handleRailScroll}
              onKeyDown={(event) => {
                if (event.target === railRef.current && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
                  event.preventDefault();
                  go(active + (event.key === "ArrowRight" ? 1 : -1));
                }
              }}
            >
              {videos.map((video, index) => {
                const isCurrent = index === active;
                return (
                  <figure
                    key={video.title}
                    ref={(el) => {
                      slideRefs.current[index] = el;
                    }}
                    className={`${styles.slide} ${isCurrent ? styles.current : ""} ${video.contain ? styles.containSlide : ""}`}
                  >
                    {video.src ? (
                      <video
                        ref={(el) => {
                          videoRefs.current[index] = el;
                        }}
                        src={video.src}
                        poster={video.poster}
                        aria-label={video.title}
                        autoPlay={isCurrent}
                        muted
                        loop
                        playsInline
                        preload="auto"
                        disablePictureInPicture
                        disableRemotePlayback
                        tabIndex={-1}
                      />
                    ) : (
                      <Image src={video.poster} alt={video.title} fill unoptimized />
                    )}
                    <figcaption className={styles.caption}>{video.title}</figcaption>
                    <button
                      type="button"
                      className={styles.peek}
                      tabIndex={index === active + 1 ? 0 : -1}
                      aria-label={`Show ${video.title}`}
                      onClick={() => go(index)}
                    >
                      <span>
                        Scroll<ArrowRight aria-hidden="true" />
                      </span>
                    </button>
                  </figure>
                );
              })}
            </div>
            {videos.length > 1 && (
              <button
                type="button"
                className={styles.mobileCue}
                onClick={() => go(atEnd ? 0 : active + 1)}
              >
                <span aria-live="polite" aria-atomic="true">
                  {active + 1} of {videos.length}
                </span>
                {atEnd ? (
                  <><ArrowLeft size={17} aria-hidden="true" />Back to first clip</>
                ) : (
                  <>Scroll for more clips<ArrowRight size={17} aria-hidden="true" /></>
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
