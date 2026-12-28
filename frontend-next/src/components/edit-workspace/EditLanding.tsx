import Link from "next/link";
import BrandLogo from "@/components/BrandLogo";
import styles from "./edit-workspace.module.css";

export default function EditLanding() {
  return (
    <div className={styles.comingShell}>
      <header className={styles.comingTop}>
        <Link href="/" className={styles.comingBrand} aria-label="RelatiV home">
          <BrandLogo iconWidth={26} onDark />
          <span className={styles.editTag}>edit</span>
        </Link>
        <span className={styles.comingPill}>
          <span className={styles.comingPillDot} aria-hidden="true" />
          Available now
        </span>
      </header>

      <main className={styles.comingMain}>
        <div className={styles.comingCopy}>
          <p className={styles.comingKicker}>RelatiV Edit</p>
          <h1 className={styles.comingTitle}>
            Cut your video in your browser.
          </h1>
          <p className={styles.comingLead}>
            Import a recording, trim pauses and preview every change before
            exporting an MP4. Your footage and drafts stay in this browser.
          </p>
          <ul className={styles.comingList}>
            <li>Import up to 5 minutes and 256 MiB per video.</li>
            <li>Split scenes, adjust framing and animate titles.</li>
            <li>Turn script lines into illustrations over your own audio.</li>
          </ul>
          <div className={styles.comingActions}>
            <Link href="/login?next=/edit" className={styles.comingPrimary}>
              Sign in to edit
            </Link>
            <Link href="/signup?next=/edit" className={styles.comingSecondary}>
              Create account
            </Link>
          </div>
          <p className={styles.comingFootnote}>
            Use a desktop browser with H.264 and AAC export support.{" "}
            <Link href="/dashboard">Open Clip Studio</Link>
          </p>
        </div>

        <div className={styles.comingPreview} aria-hidden="true">
          <div className={styles.comingPreviewHead}>
            <span>New edit</span>
            <span className={styles.comingPreviewFormat}>9:16</span>
          </div>
          <p className={styles.comingPrompt}>Trim the first 0.4s</p>
          <div className={styles.comingChips}>
            <span>Trim</span>
            <span>Zoom</span>
            <span>Titles</span>
          </div>
          <div className={styles.comingTimeline}>
            <i />
            <i />
            <i />
            <i />
            <i />
          </div>
          <div className={styles.comingStamp}>Export MP4</div>
        </div>
      </main>

      <footer className={styles.comingFooter}>
        <span>Edit and Clips are two products on one RelatiV account.</span>
        <Link href="/">relativclips.com</Link>
      </footer>
    </div>
  );
}
