"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { DEMO_CATEGORIES, DEMO_SOURCES } from "@/lib/demo-clips";
import DemoSourceCard from "./DemoSourceCard";
import styles from "../RelatiVInAction.module.css";

export default function DemosDirectory() {
  const [activeCategory, setActiveCategory] = useState<string>("All");

  const visibleSources =
    activeCategory === "All"
      ? DEMO_SOURCES
      : DEMO_SOURCES.filter((source) => source.category === activeCategory);

  return (
    <div className={styles.pageWrap}>
      <div className={styles.pageInner}>
        <div className={styles.topNavRow}>
          <Link href="/#in-action" className={styles.back}>
            <ArrowLeft size={16} aria-hidden="true" /> Back to home
          </Link>
        </div>

        <header className={styles.header} style={{ marginTop: "24px" }}>
          <p className={styles.eyebrow}>
            <span aria-hidden="true" className={styles.eyebrowLine} />
            RelatiV in action
          </p>
          <h1 className={`${styles.heading} font-display`}>
            Explore <span className={styles.headingAccent}>Demo Clips</span>
          </h1>
          <p className={styles.deck}>
            See how RelatiV turns long-form videos into viral-ready vertical
            shorts. Pick any source video to inspect every cut, hook, and clip.
          </p>
        </header>

        <div
          className={styles.filterBar}
          role="group"
          aria-label="Filter demo videos by category"
        >
          {["All", ...DEMO_CATEGORIES].map((category) => {
            const count =
              category === "All"
                ? DEMO_SOURCES.length
                : DEMO_SOURCES.filter((source) => source.category === category).length;
            const isActive = activeCategory === category;
            return (
              <button
                key={category}
                type="button"
                aria-pressed={isActive}
                onClick={() => setActiveCategory(category)}
                className={`${styles.filterPill} ${
                  isActive ? styles.filterPillActive : ""
                }`}
              >
                <span>{category}</span>
                <span className={styles.filterCount}>{count}</span>
              </button>
            );
          })}
        </div>

        <div className={styles.sources}>
          {visibleSources.map((source) => (
            <DemoSourceCard
              key={source.id}
              source={source}
              sizes="(min-width: 1024px) 25vw, (min-width: 640px) 50vw, 100vw"
            />
          ))}
        </div>
      </div>
    </div>
  );
}
