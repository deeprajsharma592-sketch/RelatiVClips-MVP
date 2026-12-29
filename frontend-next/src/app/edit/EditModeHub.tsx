import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Clapperboard,
  Layers,
  Mic,
  Scissors,
  Sparkles,
  Video,
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import styles from "./edit-hub.module.css";

export default function EditModeHub() {
  return (
    <div className={styles.shell}>
      <header className={styles.top}>
        <div className={styles.brandGroup}>
          <Link href="/dashboard" className={styles.backLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            <span>Dashboard</span>
          </Link>
          <span className={styles.divider} aria-hidden="true" />
          <Link href="/edit" className={styles.brand} aria-label="RelatiV Edit">
            <BrandLogo iconWidth={26} />
            <span className={styles.badge}>Edit</span>
          </Link>
        </div>
      </header>

      <main className={styles.main}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>RelatiV Edit</p>
          <h1 className={styles.title}>Choose what you want to create</h1>
          <p className={styles.subtitle}>
            Talking Head Edits and Faceless Videos run on separate workflows so
            each pipeline stays fast, clean, and focused.
          </p>
        </div>

        <section
          className={styles.grid}
          aria-label="RelatiV Edit video modes"
        >
          <Link
            href="/edit/talking-head"
            className={styles.card}
            data-mode="talking-head"
          >
            <div className={styles.cardTop}>
              <span className={styles.iconBox}>
                <Video size={22} aria-hidden="true" />
              </span>
              <span className={styles.modeTag}>Camera footage</span>
            </div>

            <div className={styles.cardBody}>
              <h2 className={styles.cardTitle}>Talking Head Edits</h2>
              <p className={styles.cardDesc}>
                Upload a speaker recording. Get an instant pause-trimmed base
                cut, three personalized creative directions, and a publish-ready
                vertical reel.
              </p>
            </div>

            <ul className={styles.features}>
              <li>
                <Scissors size={14} aria-hidden="true" />
                <span>Local pause cleanup &amp; base cut</span>
              </li>
              <li>
                <Sparkles size={14} aria-hidden="true" />
                <span>Taste-ranked creative directions (TH1 / TH2 / TH3)</span>
              </li>
              <li>
                <Mic size={14} aria-hidden="true" />
                <span>Captions, pacing &amp; clean MP4 export</span>
              </li>
            </ul>

            <span className={styles.cta}>
              <span>Open Talking Head Edits</span>
              <ArrowRight size={16} aria-hidden="true" />
            </span>
          </Link>

          <Link
            href="/edit/faceless"
            className={styles.card}
            data-mode="faceless"
          >
            <div className={styles.cardTop}>
              <span className={styles.iconBox}>
                <Clapperboard size={22} aria-hidden="true" />
              </span>
              <span className={styles.modeTag}>2D story engine</span>
            </div>

            <div className={styles.cardBody}>
              <h2 className={styles.cardTitle}>Faceless Videos</h2>
              <p className={styles.cardDesc}>
                Start from a one-line idea or script. Build a high-retention 2D
                story reel with consistent visuals, voiceover, sound design, and
                captions for Reels &amp; Shorts.
              </p>
            </div>

            <ul className={styles.features}>
              <li>
                <Sparkles size={14} aria-hidden="true" />
                <span>Viral story hooks &amp; series cliffhangers</span>
              </li>
              <li>
                <Layers size={14} aria-hidden="true" />
                <span>2D illustrated frames, overlays &amp; camera motion</span>
              </li>
              <li>
                <Mic size={14} aria-hidden="true" />
                <span>Narration, ambient score, SFX &amp; MP4 export</span>
              </li>
            </ul>

            <span className={styles.cta}>
              <span>Open Faceless Videos</span>
              <ArrowRight size={16} aria-hidden="true" />
            </span>
          </Link>
        </section>
      </main>
    </div>
  );
}
