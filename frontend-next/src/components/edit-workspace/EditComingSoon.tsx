import Link from "next/link";
import BrandLogo from "@/components/BrandLogo";
import styles from "./edit-workspace.module.css";

/**
 * Public face of RelatiV Edit while the workspace is invite-only.
 *
 * Deliberately static: no auth check, no API call, no metrics. The preview is
 * a labelled illustration of the product, not a recording of real usage.
 */
export default function EditComingSoon() {
  return (
    <div className={styles.comingShell}>
      <header className={styles.comingTop}>
        <Link href="/" className={styles.comingBrand} aria-label="RelatiV home">
          <BrandLogo iconWidth={26} onDark />
          <span className={styles.editTag}>edit</span>
        </Link>
        <span className={styles.comingPill}>
          <span className={styles.comingPillDot} aria-hidden="true" />
          Opening soon
        </span>
      </header>

      <main className={styles.comingMain}>
        <div className={styles.comingCopy}>
          <p className={styles.comingKicker}>RelatiV Edit</p>
          <h1 className={styles.comingTitle}>Post-ready edits, without the edit.</h1>
          <p className={styles.comingLead}>
            Drop a long recording. Say how you want it cut. RelatiV returns a vertical
            short with the crops, captions and pacing already done — so you can keep
            filming instead of opening a timeline.
          </p>

          <ul className={styles.comingList}>
            <li>One recording in, one post-ready cut out.</li>
            <li>Tell it in your own words, or speak it.</li>
            <li>Bring a reference video when you want a specific look.</li>
          </ul>

          <div className={styles.comingActions}>
            <Link href="/contact?intent=edit" className={styles.comingPrimary}>
              Request early access
            </Link>
            <Link href="/login?next=/edit" className={styles.comingSecondary}>
              Sign in
            </Link>
          </div>

          <p className={styles.comingFootnote}>
            Invited creators are testing it now. Clips stays live for everyone.{" "}
            <Link href="/dashboard">Open Clip Studio</Link>
          </p>
        </div>

        <div className={styles.comingPreview} aria-hidden="true">
          <div className={styles.comingPreviewHead}>
            <span>New edit</span>
            <span className={styles.comingPreviewFormat}>9:16</span>
          </div>
          <p className={styles.comingPrompt}>
            Make it a tight 40-second cut. Keep the laugh at 0:12.
          </p>
          <div className={styles.comingChips}>
            <span>Edit Go</span>
            <span>Voice</span>
            <span>Reference</span>
          </div>
          <div className={styles.comingTimeline}>
            <i />
            <i />
            <i />
            <i />
            <i />
          </div>
          <div className={styles.comingStamp}>Coming soon</div>
        </div>
      </main>

      <footer className={styles.comingFooter}>
        <span>Edit and Clips are two products on one RelatiV account.</span>
        <Link href="/">relativclips.com</Link>
      </footer>
    </div>
  );
}
