import Image from "next/image";
import Link from "next/link";
import { clipCountLabel, type DemoSourceWithClips } from "@/lib/demo-clips";
import styles from "../RelatiVInAction.module.css";

type DemoSourceCardProps = {
  source: DemoSourceWithClips;
  sizes?: string;
};

export default function DemoSourceCard({
  source,
  sizes = "(min-width: 1024px) 25vw, (min-width: 640px) 50vw, 100vw",
}: DemoSourceCardProps) {
  return (
    <Link
      id={`demo-${source.id}`}
      href={`/demos/${source.id}`}
      className={styles.cardButton}
    >
      <span className={styles.original}>
        <Image
          src={source.thumb}
          alt={source.title}
          fill
          sizes={sizes}
          className={styles.thumb}
        />
        {source.durationS > 0 && (
          <span className={styles.durationBadge}>{source.durationLabel}</span>
        )}
      </span>
      <span className={styles.cardBody}>
        <span className={styles.cardTitle}>{source.title}</span>
        <span className={styles.sourceMeta}>
          {source.category}
          <span>View {clipCountLabel(source.clips.length)}</span>
        </span>
      </span>
    </Link>
  );
}
