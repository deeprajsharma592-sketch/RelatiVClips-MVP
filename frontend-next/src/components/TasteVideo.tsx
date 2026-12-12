"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";

import styles from "./TasteVideo.module.css";

export default function TasteVideo() {
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting || motionPreference.matches) return;
        observer.disconnect();
        void video.play().catch(() => {
          // The poster remains visible when playback is unavailable.
        });
      },
      { threshold: 0.35 },
    );
    observer.observe(video);
    return () => observer.disconnect();
  }, []);

  return (
    <section className={styles.section} aria-label="See how RelatiV learns your content taste">
      <div className="mb-8 max-w-3xl">
        <h2 className="text-3xl font-semibold tracking-tight text-[#141519] sm:text-4xl">Your taste. Your audience. Your clips.</h2>
        <p className="mt-4 text-base leading-relaxed text-[#4B5260]">
          RelatiV uses your creative preferences and intended audience to guide clip selection.
          Give your taste profile context about the content you make and the people you want to reach.
          The goal is clips that fit your channel and resonate with your audience.
        </p>
        <p className="mt-4 text-base leading-relaxed text-[#4B5260]">
          Choose up to 100, 300 or 1,000 base clips per month. Optional polish and remakes use additional allowance.
        </p>
        <div className="mt-5 flex flex-wrap gap-6 text-sm font-medium text-[#141519] underline underline-offset-4">
          <Link href="/features/creator-taste" className="hover:text-[#2546D8] transition-colors">How taste personalization works</Link>
          <Link href="/plans" className="hover:text-[#2546D8] transition-colors">Compare clip plans</Link>
        </div>
      </div>
      <div className={styles.frame}>
        <video
          ref={videoRef}
          className={styles.video}
          poster="/taste-demo-poster.jpg"
          preload="none"
          aria-label="RelatiV content taste and sample clip demonstration"
          muted
          loop
          playsInline
          width={1440}
          height={710}
        >
          <source src="/taste-demo.mp4" type="video/mp4" />
          <a href="/taste-demo.mp4">Download the RelatiV demo</a>
        </video>
      </div>
    </section>
  );
}
