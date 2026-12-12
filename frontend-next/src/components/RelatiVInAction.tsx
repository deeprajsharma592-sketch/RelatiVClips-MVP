"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowUpRight,
  Clock3,
  Film,
  Play,
  X,
} from "lucide-react";
import demoClips from "@/data/demoClips.json";
import styles from "./RelatiVInAction.module.css";

type DemoSource = {
  category: string;
  thumb: string;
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
  videoUrl?: string;
};

const DEFAULT_DEMO_MEDIA_BASE = "https://media.relativclips.com";
const DEMO_MEDIA_BASE = (
  process.env.NEXT_PUBLIC_DEMO_MEDIA_BASE?.trim() || DEFAULT_DEMO_MEDIA_BASE
).replace(/\/+$/, "");

function clipVideoUrl(clip: DemoClip): string {
  return clip.videoUrl || `${DEMO_MEDIA_BASE}/demo/${clip.sourceId}/${clip.id}.preview.mp4`;
}

type DemoData = {
  sources: DemoSource[];
  clips: DemoClip[];
};

const DATA = demoClips as DemoData;
const CLIPS = DATA.clips.filter((clip) => Boolean(clip.thumb));
const SOURCES = DATA.sources.map((source) => ({
  ...source,
  clips: CLIPS.filter((clip) => clip.sourceId === source.id),
})).filter((source) => source.clips.length > 0);

function clipCount(count: number) {
  return `${count} ${count === 1 ? "clip" : "clips"}`;
}

function cutLabel(position: number) {
  return `Cut ${String(position).padStart(2, "0")}`;
}

export default function RelatiVInAction() {
  const [activeSource, setActiveSource] = useState<(typeof SOURCES)[number] | null>(null);
  const [selected, setSelected] = useState<DemoClip | null>(null);
  const [playbackError, setPlaybackError] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  const returnId = useRef<string | null>(null);

  useEffect(() => {
    if (activeSource) {
      returnId.current = activeSource.id;
      backRef.current?.focus({ preventScroll: true });
      backRef.current?.scrollIntoView({ block: "start" });
    } else if (returnId.current) {
      const card = document.getElementById(`demo-${returnId.current}`);
      card?.focus({ preventScroll: true });
      card?.scrollIntoView({ block: "center" });
      returnId.current = null;
    }
  }, [activeSource]);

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

  if (!SOURCES.length) return null;

  return (
    <section
      id="in-action"
      className={styles.section}
      aria-labelledby="in-action-title"
      onKeyDown={(event) => {
        if (event.key === "Escape" && !selected) setActiveSource(null);
      }}
    >
      <header className={styles.header}>
        <p className={styles.eyebrow}>
          <span aria-hidden="true" className={styles.eyebrowLine} />
          RelatiV in action
        </p>
        <h2 id="in-action-title" className={`${styles.heading} font-display`}>
          The clips,{" "}
          <span className={styles.headingAccent}>not the promise.</span>
        </h2>
        <p className={styles.deck}>
          Choose an original video to see the clips RelatiV made from it,
          including each hook, duration, and exact source range.
        </p>
      </header>

      {!activeSource ? (
        <div className={styles.sources}>
          {SOURCES.map((source) => (
            <button
              key={source.id}
              id={`demo-${source.id}`}
              type="button"
              className={styles.cardButton}
              onClick={() => setActiveSource(source)}
            >
              <span className={styles.original}>
                <Image
                  src={source.thumb}
                  alt=""
                  fill
                  sizes="(min-width: 1024px) 25vw, (min-width: 640px) 50vw, 100vw"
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
                  <span>View {clipCount(source.clips.length)}</span>
                </span>
              </span>
            </button>
          ))}
        </div>
      ) : (
        <>
          <button
            ref={backRef}
            type="button"
            className={styles.back}
            onClick={() => setActiveSource(null)}
          >
            <ArrowLeft size={16} aria-hidden="true" /> All videos
          </button>
          <div className={styles.sourceHeader}>
            <div className={styles.original}>
              <Image
                src={activeSource.thumb}
                alt=""
                fill
                sizes="(max-width: 600px) 94vw, 280px"
                className={styles.thumb}
              />
              {activeSource.durationS > 0 && (
                <span className={styles.durationBadge}>{activeSource.durationLabel}</span>
              )}
            </div>
            <div>
              <h3 id="demo-source-title" className={styles.sourceTitle}>
                {activeSource.title}
              </h3>
              <p className={styles.summary}>
                {activeSource.category} · {clipCount(activeSource.clips.length)}
              </p>
            </div>
          </div>
          <div className={styles.grid} role="group" aria-labelledby="demo-source-title">
            {activeSource.clips.map((clip) => (
              <article key={clip.id} className={styles.card}>
                <button
                  type="button"
                  className={styles.cardButton}
                  onClick={() => {
                    setPlaybackError(false);
                    setSelected(clip);
                  }}
                  aria-label={`Play ${cutLabel(clip.position)}: ${clip.title}, from ${clip.sourceTitle}`}
                >
                  <span className={styles.thumbFrame}>
                    <Image
                      src={clip.thumb}
                      alt=""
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
        </>
      )}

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
                {playbackError ? (
                  <p role="alert" className={styles.error}>
                    This clip couldn’t play.{' '}
                    <button type="button" onClick={() => setPlaybackError(false)}>
                      Try again
                    </button>
                  </p>
                ) : (
                  <video
                    key={selected.id}
                    className={styles.player}
                    aria-label={selected.title}
                    src={clipVideoUrl(selected)}
                    poster={selected.thumb}
                    controls
                    playsInline
                    autoPlay
                    onError={() => setPlaybackError(true)}
                  />
                )}
              </div>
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
            </div>
          </div>
        ) : null}
      </dialog>
    </section>
  );
}
