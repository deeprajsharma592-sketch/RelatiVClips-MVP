import BrandLogo from "@/components/BrandLogo";
import styles from "./edit-hub.module.css";

export default function EditLoading() {
  return (
    <div
      className={styles.shell}
      role="status"
      aria-label="Loading RelatiV Edit"
    >
      <span className="sr-only">Loading RelatiV Edit</span>

      <header className={styles.top} aria-hidden="true">
        <div className={styles.brandGroup}>
          <div className={`${styles.skeletonBlock} ${styles.skeletonBack}`} />
          <span className={styles.divider} />
          <div className={styles.brand}>
            <BrandLogo onDark iconWidth={30} />
            <span className={styles.badge}>Edit</span>
          </div>
        </div>
      </header>

      <div className={styles.main} aria-hidden="true">
        <div className={styles.loadingStatus}>
          <div className={styles.loadingBrandRow}>
            <span className={styles.loadingPulseDot} />
            <span className={styles.loadingLabel}>Opening RelatiV Edit bay…</span>
          </div>

          <div className={styles.progressTrack}>
            <span className={styles.progressBeam} />
          </div>
        </div>

        <section className={styles.grid}>
          {[0, 1].map((slot) => (
            <div key={slot} className={styles.skeletonCard}>
              <div className={`${styles.skeletonBlock} ${styles.skeletonBay}`} />

              <div className={styles.skeletonRow}>
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonIcon}`}
                />
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonPill}`}
                />
              </div>

              <div className={styles.cardBody}>
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonHeading}`}
                />
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonLine}`}
                />
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonLineShort}`}
                />
              </div>

              <div className={styles.skeletonFeatures}>
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonLineShort}`}
                />
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonLine}`}
                />
                <div
                  className={`${styles.skeletonBlock} ${styles.skeletonLineShort}`}
                />
              </div>

              <div
                className={`${styles.skeletonBlock} ${styles.skeletonCta}`}
              />
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
