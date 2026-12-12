"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Download,
  Film,
  X,
} from "lucide-react";
import { clipVideoUrl, cutLabel, type DemoClip } from "@/lib/demo-clips";
import styles from "../RelatiVInAction.module.css";

type DemoClipModalProps = {
  clip: DemoClip | null;
  clips?: DemoClip[];
  onClose: () => void;
  onSelectClip?: (clip: DemoClip) => void;
};

export default function DemoClipModal({
  clip,
  clips = [],
  onClose,
  onSelectClip,
}: DemoClipModalProps) {
  const [failedClipId, setFailedClipId] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const playbackError = Boolean(clip && failedClipId === clip.id);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (clip && !dialog.open) dialog.showModal();
    if (!clip && dialog.open) dialog.close();
  }, [clip]);

  useEffect(() => {
    if (!clip) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [clip]);

  const currentIndex = clip ? clips.findIndex((item) => item.id === clip.id) : -1;
  const hasSiblings = currentIndex >= 0 && clips.length > 1 && Boolean(onSelectClip);
  const prevClip = hasSiblings && currentIndex > 0 ? clips[currentIndex - 1] : null;
  const nextClip =
    hasSiblings && currentIndex < clips.length - 1 ? clips[currentIndex + 1] : null;

  return (
    <dialog
      ref={dialogRef}
      className={styles.modal}
      aria-labelledby="in-action-modal-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      {clip ? (
        <div className={styles.modalPanel}>
          <button
            type="button"
            className={styles.close}
            onClick={onClose}
            aria-label="Close clip detail"
          >
            <X size={17} />
          </button>

          <div className={styles.modalMedia}>
            <div className={styles.modalFrame}>
              {playbackError ? (
                <p role="alert" className={styles.error}>
                  This clip couldn’t play.{" "}
                  <button type="button" onClick={() => setFailedClipId(null)}>
                    Try again
                  </button>
                </p>
              ) : (
                <video
                  key={clip.id}
                  className={styles.player}
                  aria-label={clip.title}
                  src={clipVideoUrl(clip)}
                  poster={clip.thumb}
                  controls
                  playsInline
                  autoPlay
                  onError={() => setFailedClipId(clip.id)}
                />
              )}
            </div>
          </div>

          <div className={styles.modalBody}>
            <p className={styles.modalKicker}>
              {cutLabel(clip.position)}
              <span aria-hidden="true">/</span>
              {currentIndex >= 0 && clips.length > 0
                ? `Clip ${currentIndex + 1} of ${clips.length}`
                : clip.sourceShortTitle}
            </p>
            <h3
              id="in-action-modal-title"
              className={`${styles.modalTitle} font-display`}
            >
              {clip.title}
            </h3>
            {clip.hook ? (
              <blockquote className={styles.modalHook}>“{clip.hook}”</blockquote>
            ) : null}

            <dl className={styles.metaGrid}>
              <div className={styles.metaRow}>
                <dt>
                  <Film size={12} aria-hidden="true" /> Source
                </dt>
                <dd>{clip.sourceTitle}</dd>
              </div>
              <div className={styles.metaRow}>
                <dt>
                  <Clock3 size={12} aria-hidden="true" /> Duration
                </dt>
                <dd>{clip.durationLabel}</dd>
              </div>
              <div className={styles.metaRow}>
                <dt>Source range</dt>
                <dd>
                  {clip.startLabel} – {clip.endLabel}
                </dd>
              </div>
              <div className={styles.metaRow}>
                <dt>Format</dt>
                <dd>9:16 vertical</dd>
              </div>
            </dl>

            <div className={styles.modalActions}>
              <Link href="/dashboard" className={styles.studioLink}>
                Open in Studio
                <ArrowUpRight size={15} aria-hidden="true" />
              </Link>
              <a
                href={clipVideoUrl(clip)}
                download={`${clip.id}.mp4`}
                target="_blank"
                rel="noopener noreferrer"
                className={styles.downloadLink}
              >
                <Download size={15} aria-hidden="true" />
                Download
              </a>
            </div>

            {hasSiblings ? (
              <div className={styles.modalNav} aria-label="Clip navigation">
                <button
                  type="button"
                  className={styles.modalNavBtn}
                  disabled={!prevClip}
                  onClick={() => prevClip && onSelectClip?.(prevClip)}
                >
                  <ChevronLeft size={15} aria-hidden="true" />
                  Previous clip
                </button>
                <button
                  type="button"
                  className={styles.modalNavBtn}
                  disabled={!nextClip}
                  onClick={() => nextClip && onSelectClip?.(nextClip)}
                >
                  Next clip
                  <ChevronRight size={15} aria-hidden="true" />
                </button>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </dialog>
  );
}
