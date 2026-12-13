"use client";

import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Clock3, ExternalLink, Play } from "lucide-react";
import {
  clipCountLabel,
  cutLabel,
  type DemoClip,
  type DemoSourceWithClips,
} from "@/lib/demo-clips";
import DemoClipModal from "./DemoClipModal";
import styles from "../RelatiVInAction.module.css";

type DemoSourceDetailProps = {
  source: DemoSourceWithClips;
};

export default function DemoSourceDetail({ source }: DemoSourceDetailProps) {
  const [selected, setSelected] = useState<DemoClip | null>(null);

  return (
    <div className={styles.pageWrap}>
      <div className={styles.pageInner}>
        <div className={styles.topNavRow}>
          <Link href="/demos" className={styles.back}>
            <ArrowLeft size={16} aria-hidden="true" /> Back to all demos
          </Link>
          <Link href="/#in-action" className={styles.homeCrumb}>
            Home
          </Link>
        </div>

        <header className={styles.sourceHeader} aria-labelledby="demo-source-title">
          <div className={styles.original}>
            <Image
              src={source.thumb}
              alt={source.title}
              fill
              priority
              sizes="(max-width: 600px) 94vw, 280px"
              className={styles.thumb}
            />
            {source.durationS > 0 && (
              <span className={styles.durationBadge}>{source.durationLabel}</span>
            )}
          </div>
          <div>
            <p className={styles.eyebrow}>
              <span aria-hidden="true" className={styles.eyebrowLine} />
              {source.category}
            </p>
            <h1
              id="demo-source-title"
              className={`${styles.sourceTitle} font-display`}
              style={{ marginTop: "10px" }}
            >
              {source.title}
            </h1>
            <p className={styles.summary}>
              {clipCountLabel(source.clips.length)}
              {source.durationS > 0 ? ` from a ${source.durationLabel} video` : ""}
            </p>
            <div className={styles.sourceActions}>
              <Link href="/dashboard" className={styles.studioLink}>
                Get clips like these
                <ArrowUpRight size={15} aria-hidden="true" />
              </Link>
              <a
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
                className={styles.secondaryLink}
              >
                Original video
                <ExternalLink size={14} aria-hidden="true" />
              </a>
            </div>
          </div>
        </header>

        <div className={styles.grid} role="group" aria-labelledby="demo-source-title">
          {source.clips.map((clip) => (
            <article key={clip.id} className={styles.card}>
              <button
                type="button"
                className={styles.cardButton}
                onClick={() => setSelected(clip)}
                aria-label={`Play ${cutLabel(clip.position)}: ${clip.title}, from ${clip.sourceTitle}`}
              >
                <span className={styles.thumbFrame}>
                  <Image
                    src={clip.thumb}
                    alt={clip.title}
                    fill
                    sizes="(min-width: 1024px) 24vw, (min-width: 640px) 31vw, 46vw"
                    className={styles.thumb}
                  />
                  <span className={styles.durationBadge}>
                    <Clock3 size={11} aria-hidden="true" />
                    {clip.durationLabel}
                  </span>
                  <span aria-hidden="true" className={styles.expandGlyph}>
                    <Play size={19} fill="currentColor" />
                  </span>
                </span>
                <span className={styles.cardBody}>
                  <span className={styles.cardTitle}>{clip.title}</span>
                </span>
              </button>
            </article>
          ))}
        </div>
      </div>

      <DemoClipModal
        clip={selected}
        clips={source.clips}
        onClose={() => setSelected(null)}
        onSelectClip={setSelected}
      />
    </div>
  );
}
