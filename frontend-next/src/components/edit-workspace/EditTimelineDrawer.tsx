"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Layers, Lock } from "lucide-react";
import type { EditDocumentInput } from "@/lib/edit-studio";
import styles from "./edit-studio.module.css";

interface EditTimelineDrawerProps {
  doc: EditDocumentInput;
  currentFrame: number;
  highlightedRange: [number, number] | null;
  selectedGraphicId: string | null;
  onSeekFrame: (frame: number) => void;
  onSelectGraphic: (id: string) => void;
}

interface TrackItem {
  id: string;
  label: string;
  t0: number;
  t1: number;
  locked?: boolean;
  selectableGraphicId?: string;
}

export default function EditTimelineDrawer({
  doc,
  currentFrame,
  highlightedRange,
  selectedGraphicId,
  onSeekFrame,
  onSelectGraphic,
}: EditTimelineDrawerProps) {
  // Collapsed by default per motion study ("Expose frames and tracks on demand").
  const [open, setOpen] = useState(false);

  const fps = Math.max(1, doc.fps || 30);
  const duration = Math.max(0.1, doc.duration || 12);
  const totalFrames = Math.max(1, Math.round(duration * fps));
  const playheadPct = Math.max(0, Math.min(100, (currentFrame / Math.max(1, totalFrames - 1)) * 100));

  const captionsTrack: TrackItem[] = (doc.captions || []).map((c, idx) => ({
    id: `cap-${idx}`,
    label: c.words.map((w) => w.w).join(" "),
    t0: c.t0,
    t1: c.t1,
  }));
  const overlaysTrack: TrackItem[] = (doc.graphics || [])
    .filter((g) => g.kind === "overlay" && g.enabled !== false)
    .map((g) => ({
      id: g.id,
      label: g.spec_id,
      t0: g.t0,
      t1: g.t1,
      locked: g.locked,
      selectableGraphicId: g.id,
    }));
  const personTrack: TrackItem[] = (doc.matte_ranges || []).map((m, idx) => ({
    id: `matte-${idx}`,
    label: m.enabled && m.qc?.accepted ? "Accepted matte" : "Matte unverified",
    t0: m.t0,
    t1: m.t1,
  }));
  const backdropTrack: TrackItem[] = (doc.graphics || [])
    .filter((g) => g.kind === "backdrop" && g.enabled !== false)
    .map((g) => ({
      id: g.id,
      label: g.spec_id,
      t0: g.t0,
      t1: g.t1,
      locked: g.locked,
      selectableGraphicId: g.id,
    }));
  const brollTrack: TrackItem[] = (doc.meta?.style_overrides?.broll_cutaways || []).map((c, idx) => ({
    id: c.id || `broll-${idx}`,
    label: c.label || c.src,
    t0: c.t0,
    t1: c.t1,
  }));
  const sourceTrack: TrackItem[] = (doc.scenes || []).map((s) => ({
    id: s.id,
    label: s.label || s.id,
    t0: s.frames[0] / fps,
    t1: s.frames[1] / fps,
    locked: s.locked,
  }));

  const bands: Array<{ key: string; label: string; items: TrackItem[] }> = [
    { key: "captions", label: "Captions", items: captionsTrack },
    { key: "overlays", label: "Overlays", items: overlaysTrack },
    { key: "person", label: "Person cutout", items: personTrack },
    { key: "backdrops", label: "Backdrops", items: backdropTrack },
    { key: "broll", label: "B-roll", items: brollTrack },
    { key: "source", label: "Source", items: sourceTrack },
  ];

  return (
    <section className={styles.drawerCard} aria-label="6-band layer timeline">
      <button
        type="button"
        className={styles.drawerToggle}
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
      >
        {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
        <Layers size={13} className={styles.cobaltIcon} aria-hidden="true" />
        <span>Timeline tracks &amp; frame ruler</span>
        <span className={styles.drawerMeta}>
          6 bands · {totalFrames} frames · {fps} fps
        </span>
      </button>

      {open && (
        <div className={styles.drawerBody}>
          {bands.map((band) => (
            <div key={band.key} className={styles.trackRow}>
              <span className={styles.trackLabel}>{band.label}</span>
              <div
                className={styles.trackLane}
                onClick={(event) => {
                  const rect = event.currentTarget.getBoundingClientRect();
                  const pct = Math.max(0, Math.min(1, (event.clientX - rect.left) / Math.max(1, rect.width)));
                  onSeekFrame(Math.round(pct * (totalFrames - 1)));
                }}
              >
                {highlightedRange && (
                  <div
                    className={styles.trackHighlight}
                    style={{
                      left: `${(highlightedRange[0] / totalFrames) * 100}%`,
                      width: `${((highlightedRange[1] - highlightedRange[0]) / totalFrames) * 100}%`,
                    }}
                  />
                )}
                {band.items.map((item) => {
                  const leftPct = (item.t0 / duration) * 100;
                  const widthPct = Math.max(2, ((item.t1 - item.t0) / duration) * 100);
                  const isSelected = Boolean(item.selectableGraphicId && item.selectableGraphicId === selectedGraphicId);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation();
                        onSeekFrame(Math.round(item.t0 * fps));
                        if (item.selectableGraphicId) {
                          onSelectGraphic(item.selectableGraphicId);
                        }
                      }}
                      className={`${styles.trackClip} ${isSelected ? styles.trackClipSelected : ""}`}
                      style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                      title={`${item.label}: ${item.t0.toFixed(2)}s–${item.t1.toFixed(2)}s`}
                    >
                      {item.locked && <Lock size={9} aria-hidden="true" />}
                      <span>{item.label}</span>
                    </button>
                  );
                })}
                <div className={styles.playheadLine} style={{ left: `${playheadPct}%` }} />
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
