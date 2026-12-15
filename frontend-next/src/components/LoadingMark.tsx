import paths from "./brand-paths.json";
import styles from "./LoadingMark.module.css";

/** The surrounding loading screen supplies the accessible status text. */
export default function LoadingMark({ size }: { size: number }) {
  return (
    <svg
      aria-hidden="true"
      className={styles.mark}
      width={size}
      height={size}
      viewBox="0 0 128 128"
      strokeLinejoin="round"
    >
      <rect className={styles.tile} width="128" height="128" rx="29" fill="#141519" />
      <path className={styles.left} fill="#90B4FF" d={paths.left} />
      <path className={styles.right} fill="#1B2A52" stroke="#446EFF" strokeWidth="4" d={paths.right} />
      <path className={styles.play} fill="#49BE96" stroke="#141519" strokeWidth="5" d={paths.play} />
    </svg>
  );
}
