import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import styles from "./Handwriting.module.css";

const ink = "/handwriting/ink.svg#";

// Crop each original ink drawing to a consistent visual baseline.
const names = [
  ["boii", "293 116 102 89", "#dc201e"],
  ["diva", "296 326 102 89", "#d91160"],
  ["chad", "297 222 105 91", "#0057d8"],
  ["nerd", "292 10 110 96", "#00793e"],
  ["shawty", "276 425 134 117", "#a100a6"],
] as const;

export function NewMedia() {
  return (
    <svg role="img" aria-label="The New Media, RelatiV" className={styles.media} viewBox="0 0 500 300" fill="currentColor" stroke="currentColor">
      <use href={ink + "new-media"} color="#e12820" />
      <use href={ink + "paper"} />
      <use href={ink + "tv"} />
    </svg>
  );
}

export function ClipNow() {
  return (
    <Link href="/dashboard" className={styles.clip} data-reveal>
      <span className={styles.clipTitle}>
        Clip Now
        <span className={styles.names} aria-hidden="true">
          {names.map(([name, viewBox, color], index) => (
            <svg
              key={name}
              className={styles.name}
              viewBox={viewBox}
              fill="currentColor"
              stroke="currentColor"
              style={{ color, animationDelay: `${index * 2.4 - 0.36}s` }}
            >
              <use href={ink + name} />
            </svg>
          ))}
        </span>
      </span>
      <svg aria-hidden="true" className={styles.cue} viewBox="0 0 116 60">
        <path d="M4 40 Q51 65 109 12 L83 15 M109 12 L102 37" />
      </svg>
      <span className={styles.button}>
        Go to dashboard <ArrowUpRight size={19} aria-hidden="true" />
      </span>
    </Link>
  );
}

export function CreativeNote() {
  return (
    <div className={styles.note} data-reveal>
      <p className={styles.motto}>
        4 making creatives{" "}
        <span>
          more creative.
          <svg aria-hidden="true" className={styles.pen} viewBox="0 0 400 100" preserveAspectRatio="none">
            <path pathLength="1" d="M372 22 C331 -5 56 0 15 43 C-30 101 319 102 378 72 C426 46 365 5 285 6" />
            <path pathLength="1" d="M43 96 Q166 79 357 81" />
          </svg>
        </span>
      </p>
      <svg aria-hidden="true" className={styles.connector} viewBox="0 0 142 88">
        <path pathLength="1" d="M4 68 C45 84 94 54 76 32 C58 10 35 70 85 59 Q107 55 134 17 M111 24 L135 15 L131 40" />
      </svg>
      <svg role="img" aria-label="Rather than clipping your content, make more content!" className={styles.content} viewBox="12 336 494 154">
        <path className={styles.highlight} pathLength="1" d="M93 447 L449 424" />
        <use href={ink + "content"} fill="currentColor" stroke="currentColor" />
      </svg>
    </div>
  );
}

export function ScrollSignoff() {
  return (
    <a href="#clip-source" className={styles.signoff} aria-label="Thanks for scrolling! Now try clipping">
      <span className={styles.thanks}>Thanks for scrolling</span>
      <svg aria-hidden="true" viewBox="40 121 450 141" fill="currentColor" stroke="currentColor">
        <g className={styles.try}>
          <use href={ink + "up"} />
          <use href={ink + "now"} />
          <use href={ink + "try"} />
          <use href={ink + "clipping"} />
          <path pathLength="1" d="M105 249 Q258 229 467 223 Q483 224 476 225" />
        </g>
      </svg>
    </a>
  );
}

export function MadeInBengaluru() {
  return (
    <svg role="img" aria-label="Made in Bengaluru" width="160" viewBox="16 360 474 125" fill="#ffcc00" stroke="#ffcc00">
      <use href={ink + "bengaluru"} />
    </svg>
  );
}
