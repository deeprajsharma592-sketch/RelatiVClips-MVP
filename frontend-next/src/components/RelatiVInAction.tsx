import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { DEMO_SOURCES } from "@/lib/demo-clips";
import DemoSourceCard from "./demos/DemoSourceCard";
import styles from "./RelatiVInAction.module.css";

export default function RelatiVInAction() {
  if (!DEMO_SOURCES.length) return null;

  return (
    <section
      id="in-action"
      className={styles.section}
      aria-labelledby="in-action-title"
    >
      <header className={styles.headerRow}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>
            <span aria-hidden="true" className={styles.eyebrowLine} />
            RelatiV in action
          </p>
          <h2 id="in-action-title" className={`${styles.heading} font-display`}>
            The clips,{" "}
            <span className={styles.headingAccent}>not the promise.</span>
          </h2>
          <p className={styles.deck}>
            Choose an original video to see the clips RelatiV made from it,
            including each hook, duration, and exact source range.
          </p>
        </div>

        <Link href="/demos" className={styles.exploreLink}>
          Explore all demos
          <ArrowUpRight size={15} aria-hidden="true" />
        </Link>
      </header>

      <div className={styles.sources}>
        {DEMO_SOURCES.map((source) => (
          <DemoSourceCard key={source.id} source={source} />
        ))}
      </div>
    </section>
  );
}
