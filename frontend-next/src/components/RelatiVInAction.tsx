"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ArrowUpRight,
  Clock3,
  Film,
  Info,
  Maximize2,
  X,
} from "lucide-react";
import demoClips from "@/data/demoClips.json";
import styles from "./RelatiVInAction.module.css";

type DemoSource = {
  id: string;
  title: string;
  shortTitle: string;
  url: string;
  durationS: number;
  durationLabel: string;
  clipCount: number;
};

type DemoClip = {
  id: string;
  sourceId: string;
  sourceTitle: string;
  sourceShortTitle: string;
  sourceUrl: string;
  position: number;
  index: number;
  title: string;
  hook: string | null;
  durationS: number;
  durationLabel: string;
  startS: number;
  startLabel: string;
  endS: number;
  endLabel: string;
  thumb: string;
};

type DemoData = {
  generatedAt: string;
  syncedAt: string;
  snapshotDate: string;
  totalClips: number;
  sources: DemoSource[];
  clips: DemoClip[];
};

const DATA = demoClips as DemoData;
const CLIPS = DATA.clips.filter((clip) => Boolean(clip.thumb));
const SOURCES = DATA.sources.filter((source) =>
  CLIPS.some((clip) => clip.sourceId === source.id),
);

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function formatSnapshotDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Current snapshot";
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
}

function countFor(sourceId: string) {
  return CLIPS.filter((clip) => clip.sourceId === sourceId).length;
}

function cutLabel(position: number) {
  return `Cut ${String(position).padStart(2, "0")}`;
}

export default function RelatiVInAction() {
  const [activeSource, setActiveSource] = useState("all");
  const [selected, setSelected] = useState<DemoClip | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);

  const visibleClips =
    activeSource === "all"
      ? CLIPS
      : CLIPS.filter((clip) => clip.sourceId === activeSource);
  const activeSourceEntry =
    activeSource === "all"
      ? null
      : SOURCES.find((source) => source.id === activeSource) ?? null;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (selected && !dialog.open) dialog.showModal();
    if (!selected && dialog.open) dialog.close();
  }, [selected]);

  useEffect(() => {
    if (!selected) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [selected]);

  if (CLIPS.length === 0) return null;

  const snapshot =
    DATA.snapshotDate || formatSnapshotDate(DATA.syncedAt || DATA.generatedAt);

  return (
    <section
      id="in-action"
      className={styles.section}
      aria-labelledby="in-action-title"
    >
      <header className={styles.header}>
        <div className={styles.headerCopy}>
          <p className={styles.eyebrow}>
            <span aria-hidden="true" className={styles.eyebrowLine} />
            RelatiV in action
          </p>
          <h2 id="in-action-title" className={`${styles.heading} font-display`}>
            The clips,{" "}
            <span className={styles.headingAccent}>not the promise.</span>
          </h2>
          <p className={styles.deck}>
            These are real cuts from the demo sources in this batch: actual
            thumbnails, exact source ranges, and the durations that came out of
            the render. No stock frames, no mockups.
          </p>
        </div>
        <div className={styles.headerMeta}>
          <span>
            {CLIPS.length} cuts · {SOURCES.length} sources
          </span>
          <span aria-hidden="true" className={styles.metaRule} />
          <span>Snapshot {snapshot}</span>
        </div>
      </header>

      <div className={styles.toolbar}>
        <div
          className={styles.tabs}
          role="group"
          aria-label="Filter clips by source"
        >
          <button
            type="button"
            className={styles.tab}
            aria-pressed={activeSource === "all"}
            onClick={() => setActiveSource("all")}
          >
            <span>All</span>
            <span className={styles.count}>{CLIPS.length}</span>
          </button>
          {SOURCES.map((source) => (
            <button
              key={source.id}
              type="button"
              className={styles.tab}
              aria-pressed={activeSource === source.id}
              onClick={() => setActiveSource(source.id)}
              title={source.title}
            >
              <span className={styles.tabTitle}>{source.shortTitle}</span>
              <span className={styles.count}>{countFor(source.id)}</span>
            </button>
          ))}
        </div>
        <p className={styles.syncNote}>
          <span aria-hidden="true" className={styles.liveDot} />
          Synced from the render output
        </p>
      </div>

      <p className={styles.visuallyHidden} role="status">
        Showing {visibleClips.length} of {CLIPS.length} cuts
        {activeSourceEntry ? ` from ${activeSourceEntry.title}` : ""}.
      </p>

      <div
        key={activeSource}
        className={styles.grid}
      >
        {visibleClips.map((clip) => (
          <article key={clip.id} className={styles.card}>
            <button
              type="button"
              className={styles.cardButton}
              onClick={() => setSelected(clip)}
              aria-label={`Open ${cutLabel(clip.position)}: ${clip.title}, from ${clip.sourceTitle}`}
            >
              <span className={styles.thumbFrame}>
                <Image
                  src={clip.thumb}
                  alt=""
                  fill
                  sizes="(min-width: 1280px) 19vw, (min-width: 1024px) 24vw, (min-width: 640px) 31vw, 46vw"
                  className={styles.thumb}
                />
                <span className={styles.durationBadge}>
                  <Clock3 size={11} aria-hidden="true" />
                  {clip.durationLabel}
                </span>
                <span aria-hidden="true" className={styles.expandGlyph}>
                  <Maximize2 size={13} strokeWidth={2} />
                </span>
              </span>
              <span className={styles.cardBody}>
                <span className={styles.sourceLine}>
                  {clip.sourceShortTitle}
                </span>
                <span className={styles.cardTitle}>{clip.title}</span>
                {clip.hook ? (
                  <span className={styles.cardHook}>{clip.hook}</span>
                ) : null}
              </span>
            </button>
          </article>
        ))}
      </div>

      <div className={styles.footer}>
        <p className={styles.footerNote}>
          <Info size={13} aria-hidden="true" />
          Thumbnails only. The full demo renders stay on the render server.
        </p>
        <p className={styles.footerCount}>
          {visibleClips.length} of {CLIPS.length} cuts
        </p>
      </div>

      <dialog
        ref={dialogRef}
        className={styles.modal}
        aria-labelledby="in-action-modal-title"
        onClose={() => setSelected(null)}
        onClick={(event) => {
          if (event.target === event.currentTarget) setSelected(null);
        }}
      >
        {selected ? (
          <div className={styles.modalPanel}>
            <button
              type="button"
              className={styles.close}
              onClick={() => setSelected(null)}
              aria-label="Close clip detail"
            >
              <X size={17} />
            </button>

            <div className={styles.modalMedia}>
              <div className={styles.modalFrame}>
                <Image
                  src={selected.thumb}
                  alt={`${selected.title} — vertical clip thumbnail from ${selected.sourceTitle}`}
                  fill
                  sizes="(min-width: 900px) 360px, 82vw"
                  className={styles.modalImage}
                />
              </div>
              <span className={styles.modalDuration}>
                <Clock3 size={12} aria-hidden="true" />
                {selected.durationLabel}
              </span>
            </div>

            <div className={styles.modalBody}>
              <p className={styles.modalKicker}>
                {cutLabel(selected.position)}
                <span aria-hidden="true">/</span>
                {selected.sourceShortTitle}
              </p>
              <h3
                id="in-action-modal-title"
                className={`${styles.modalTitle} font-display`}
              >
                {selected.title}
              </h3>
              {selected.hook ? (
                <blockquote className={styles.modalHook}>
                  “{selected.hook}”
                </blockquote>
              ) : null}

              <dl className={styles.metaGrid}>
                <div className={styles.metaRow}>
                  <dt>
                    <Film size={12} aria-hidden="true" /> Source
                  </dt>
                  <dd>{selected.sourceTitle}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt>
                    <Clock3 size={12} aria-hidden="true" /> Duration
                  </dt>
                  <dd>{selected.durationLabel}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt>Source range</dt>
                  <dd>
                    {selected.startLabel} – {selected.endLabel}
                  </dd>
                </div>
                <div className={styles.metaRow}>
                  <dt>Format</dt>
                  <dd>9:16 vertical</dd>
                </div>
              </dl>

              <Link href="/dashboard" className={styles.studioLink}>
                Open in Studio
                <ArrowUpRight size={15} aria-hidden="true" />
              </Link>
              <p className={styles.modalNote}>
                <Info size={12} aria-hidden="true" />
                Thumbnail only — the full render is not bundled with this page.
              </p>
            </div>
          </div>
        ) : null}
      </dialog>
    </section>
  );
}
