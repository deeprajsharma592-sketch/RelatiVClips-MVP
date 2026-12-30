import Image from "next/image";
import styles from "./BrandEntry.module.css";

// Keep one animation mounted across Suspense, session checks and Studio startup.
export function DashboardLoading() {
  return <span role="status" className={styles.pending}>Loading RelatiV dashboard</span>;
}

export default function BrandEntry() {
  return (
    <div aria-hidden="true" className={styles.entry}>
      <div className={styles.stage}>
        <Image className={styles.ghost} src="/brand/relativ-mark.svg" width={132} height={132} unoptimized preload alt="" />
        <Image src="/brand/relativ-type-white.svg" width={148} height={30} unoptimized preload alt="RelatiV" />
        <span>MAKE THAT VIDEO</span>
      </div>
    </div>
  );
}
