"use client";

import { useMemo, useState } from "react";
import { CheckCircle2, Copy, Download, ShieldAlert, ShieldCheck } from "lucide-react";
import {
  buildMeasurementSidecar,
  type EditLookId,
  type RelatiVEditProps,
} from "@/lib/edit-studio";
import styles from "./edit-studio.module.css";

interface ExportReviewPanelProps {
  props: RelatiVEditProps;
  activeLook: EditLookId;
  lowMotionExport: boolean;
  sfxVolume: number;
  sfxMuted: boolean;
  brandAccent: string;
  liveRunId?: string | null;
  exportStatus?: string | null;
  onApproveExport?: () => void;
  onToggleSidecarJson: () => void;
}

export default function ExportReviewPanel({
  props,
  activeLook,
  lowMotionExport,
  sfxVolume,
  sfxMuted,
  brandAccent,
  liveRunId,
  exportStatus,
  onApproveExport,
  onToggleSidecarJson,
}: ExportReviewPanelProps) {
  const [copied, setCopied] = useState(false);
  const sidecar = useMemo(() => buildMeasurementSidecar(props), [props]);

  const safeAreaOk = useMemo(() => {
    const sa = sidecar.safe_area;
    return Object.values(sidecar.overlay_boxes).every(([x, y, w, h]) => {
      return (
        x >= sa.x - 1e-4 &&
        y >= sa.y - 1e-4 &&
        x + w <= sa.x + sa.w + 1e-4 &&
        y + h <= sa.y + sa.h + 1e-4
      );
    });
  }, [sidecar]);

  const unverifiedBackdrops = useMemo(
    () =>
      Object.entries(sidecar.backdrop_boxes)
        .filter(([, meta]) => !meta.matte_covered)
        .map(([id]) => id),
    [sidecar.backdrop_boxes],
  );

  const handleCopyHash = async () => {
    try {
      await navigator.clipboard.writeText(sidecar.document_hash);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be blocked in non-HTTPS contexts.
    }
  };

  return (
    <section className={styles.reviewCard} aria-label="Export review and QC preflight">
      <div className={styles.reviewHead}>
        <div>
          <h2 className={styles.railHeading}>Export review</h2>
          <p className={styles.railHint}>
            Preview never triggers rendering. Export runs only when you approve below.
          </p>
        </div>
        <div className={styles.statusActions}>
          <button type="button" className={styles.secondaryBtn} onClick={onToggleSidecarJson}>
            Sidecar JSON
          </button>
          <button
            type="button"
            className={styles.primaryBtn}
            disabled={!onApproveExport}
            onClick={onApproveExport}
            title={
              liveRunId
                ? "Approve and queue final Remotion render"
                : "Attach a live Edit run to queue cloud export"
            }
          >
            <Download size={12} aria-hidden="true" />
            {liveRunId ? "Approve & export" : "Export ready (fixture)"}
          </button>
        </div>
      </div>

      <div className={styles.reviewGrid}>
        <div className={styles.reviewStat}>
          <span>Look</span>
          <strong>{activeLook}</strong>
        </div>
        <div className={styles.reviewStat}>
          <span>Canvas / FPS</span>
          <strong className={styles.tabular}>
            {sidecar.canvas[0]}×{sidecar.canvas[1]} · {sidecar.fps} fps
          </strong>
        </div>
        <div className={styles.reviewStat}>
          <span>Frames</span>
          <strong className={styles.tabular}>{sidecar.frame_count}</strong>
        </div>
        <div className={styles.reviewStat}>
          <span>Motion export</span>
          <strong>{lowMotionExport ? "Low-motion" : "Standard"}</strong>
        </div>
        <div className={styles.reviewStat}>
          <span>SFX mix</span>
          <strong className={styles.tabular}>
            {sfxMuted ? "Muted" : `${Math.round(sfxVolume * 100)}%`}
          </strong>
        </div>
        <div className={styles.reviewStat}>
          <span>Accent</span>
          <strong className={styles.tabular}>
            <span
              className={styles.swatchDot}
              style={{ background: brandAccent }}
              aria-hidden="true"
            />
            {brandAccent}
          </strong>
        </div>
      </div>

      <div className={styles.preflightRow}>
        <span className={safeAreaOk ? styles.preflightOk : styles.preflightWarn}>
          {safeAreaOk ? <ShieldCheck size={13} aria-hidden="true" /> : <ShieldAlert size={13} aria-hidden="true" />}
          {safeAreaOk ? "6% / 22% safe area clear" : "Safe area breach detected"}
        </span>
        <span className={unverifiedBackdrops.length === 0 ? styles.preflightOk : styles.preflightWarn}>
          {unverifiedBackdrops.length === 0 ? (
            <CheckCircle2 size={13} aria-hidden="true" />
          ) : (
            <ShieldAlert size={13} aria-hidden="true" />
          )}
          {unverifiedBackdrops.length === 0
            ? "Matte gates satisfied"
            : `Suppressed backdrops: ${unverifiedBackdrops.join(", ")}`}
        </span>
        <button type="button" className={styles.hashChip} onClick={handleCopyHash} title="Copy document SHA-256">
          <Copy size={11} aria-hidden="true" />
          <span className={styles.tabular}>
            {copied ? "Copied hash" : `doc ${sidecar.document_hash.slice(0, 12)}…`}
          </span>
        </button>
      </div>

      {exportStatus && (
        <p className={styles.railHint} role="status">
          {exportStatus}
        </p>
      )}
    </section>
  );
}
