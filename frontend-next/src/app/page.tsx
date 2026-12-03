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
