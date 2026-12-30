import Image from "next/image";
import styles from "./LoadingMark.module.css";

/** The surrounding loading screen supplies the accessible status text. */
export default function LoadingMark({ size }: { size: number }) {
  return <Image src="/brand/relativ-mark.svg" alt="" width={size} height={size} unoptimized className={styles.mark} />;
}
