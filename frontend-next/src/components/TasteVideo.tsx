"use client";

import { useEffect, useRef } from "react";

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
          // Native controls remain available when autoplay is blocked.
        });
      },
      { threshold: 0.35 },
    );
    observer.observe(video);
    return () => observer.disconnect();
  }, []);

  return (
    <section className={styles.section} aria-label="See how RelatiV learns your content taste">
      <div className={styles.frame}>
        <video
          ref={videoRef}
          className={styles.video}
          poster="/taste-demo-poster.jpg"
          preload="none"
          aria-label="RelatiV content taste and sample clip demonstration"
          controls
          muted
          loop
          playsInline
          width={2460}
          height={1212}
        >
          <source src="/taste-demo.mp4" type="video/mp4" />
          <a href="/taste-demo.mp4">Download the RelatiV demo</a>
        </video>
      </div>
    </section>
  );
}
