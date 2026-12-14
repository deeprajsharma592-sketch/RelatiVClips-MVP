import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { DEMO_SOURCES } from "@/lib/demo-clips";
import DemoSourceCard from "./demos/DemoSourceCard";
import styles from "./RelatiVInAction.module.css";

const VISIBLE_SOURCES = 12; // 3 rows of 4 on desktop, 6 rows of 2 on mobile

export default function RelatiVInAction() {
  if (!DEMO_SOURCES.length) return null;

  return (
    <section
      id="in-action"
      className={styles.section}
      aria-labelledby="in-action-title"
    >
      <header className={styles.headerRow}>
        <div className={styles.header} data-reveal>
          <h2 id="in-action-title" className={`${styles.heading} font-display`}>
            The clips,{" "}
            <span className={styles.headingAccent}>not the promise.</span>
          </h2>
          <p className={styles.deck}>
            Choose an original video to see the clips RelatiV made from it,
            including each hook, duration, and exact source range.
          </p>
        </div>

        <div data-reveal data-reveal-delay="80">
          <Link href="/demos" className={styles.exploreLink}>
            Explore all demos
            <ArrowUpRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </header>

      <div className={styles.sources} data-reveal data-reveal-delay="120">
        {DEMO_SOURCES.slice(0, VISIBLE_SOURCES).map((source) => (
          <DemoSourceCard key={source.id} source={source} />
        ))}
      </div>

      {DEMO_SOURCES.length > VISIBLE_SOURCES && (
        <div className={styles.moreRow}>
          <Link href="/demos" className={styles.moreLink}>
            View more demo clips
            <ArrowUpRight size={15} aria-hidden="true" />
          </Link>
        </div>
      )}
    </section>
  );
}
