"use client";

import FloatingAirship from "@/components/FloatingAirship";
import HeroStudio from "@/components/HeroStudio";
import TasteVideo from "@/components/TasteVideo";
import StickyInputBar from "@/components/StickyInputBar";
import SolutionsSection from "@/components/SolutionsSection";
import StudioTower from "@/components/StudioTower";
import styles from "./homepage.module.css";

export default function HomePage() {
  return (
    <div className={`${styles.page} relative min-h-screen w-full overflow-x-clip text-zinc-900 selection:bg-amber-400 selection:text-black`}>
      <div className={styles.hero}>
        <div className={styles.backdrop} aria-hidden="true">
          <div className={styles.backdropFrame}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className={styles.backdropImage} src="/homepage-night-sky.png" alt="" fetchPriority="high" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className={styles.starDetail} src="/homepage-night-sky-stars.svg" alt="" />
          </div>
        </div>
        <FloatingAirship homepage />
        <HeroStudio />
      </div>

      <StickyInputBar />

      <TasteVideo />

      {/* ── SECTION: SOLUTIONS FOR EVERY CREATOR & TEAM ── */}
      <SolutionsSection />

      <StudioTower />

    </div>
  );
}
