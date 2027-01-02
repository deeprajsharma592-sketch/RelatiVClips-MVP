"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Trash2 } from "lucide-react";
import {
  analyzeUnifiedReference,
  confirmUnifiedReference,
  deleteUnifiedReference,
  listUnifiedReferences,
  unifiedMediaUrl,
  type UnifiedContentType,
  type UnifiedReferenceRecord,
  type UploadedMediaItem,
} from "@/lib/unified-edit-api";
import styles from "./unified-talking-head.module.css";

export interface ReferenceReviewProps {
  uploadedMedia: UploadedMediaItem[];
  contentType: UnifiedContentType;
  selectedReferenceId: string | null;
  onSelectReference: (
    referenceId: string | null,
    record?: UnifiedReferenceRecord | null,
  ) => void;
  disabled?: boolean;
}

const ALIGN_TOLERANCE_SEC = 0.1;

function parseTimingPairsText(
  text: string,
  rawDuration: number,
  editedDuration: number,
): Array<[number, number]> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("Timing pairs must be valid JSON, e.g. [[1.0, 4.2], [3.5, 9.8]].");
  }
  if (!Array.isArray(parsed) || parsed.length < 1 || parsed.length > 12) {
    throw new Error("Provide 1 to 12 [edited_sec, raw_sec] timing pairs.");
  }
  let lastEdited = -1;
  const out: Array<[number, number]> = [];
  for (const row of parsed) {
    if (!Array.isArray(row) || row.length !== 2) {
      throw new Error("Each timing pair must be [edited_sec, raw_sec].");
    }
    const [ed, raw] = row;
    if (
      typeof ed !== "number" ||
      typeof raw !== "number" ||
      !Number.isFinite(ed) ||
      !Number.isFinite(raw)
    ) {
      throw new Error("Timing pairs must contain finite numbers.");
    }
    if (ed < 0 || ed <= lastEdited || (editedDuration > 0 && ed >= editedDuration)) {
      throw new Error("Use strictly increasing edited timestamps inside the edited duration.");
    }
    if (raw < 0 || (rawDuration > 0 && raw >= rawDuration)) {
      throw new Error("Raw timestamps must lie within the raw recording duration.");
    }
    lastEdited = ed;
    out.push([Number(ed.toFixed(3)), Number(raw.toFixed(3))]);
  }
  return out;
}

export default function ReferenceReview({
  uploadedMedia,
  contentType,
  selectedReferenceId,
  onSelectReference,
  disabled = false,
}: ReferenceReviewProps) {
  const [references, setReferences] = useState<UnifiedReferenceRecord[]>([]);
  const [activeRecord, setActiveRecord] = useState<UnifiedReferenceRecord | null>(null);
  const [rawMediaId, setRawMediaId] = useState("");
  const [editedMediaId, setEditedMediaId] = useState("");
  const [maxSamples, setMaxSamples] = useState(4);
  const [timingPairsText, setTimingPairsText] = useState("");
  const [rightsConfirmed, setRightsConfirmed] = useState(false);

  const [approvedTimes, setApprovedTimes] = useState<number[]>([]);
  const [humanConfirmed, setHumanConfirmed] = useState(false);
  const [savePreference, setSavePreference] = useState(false);
  const [memoryScope, setMemoryScope] = useState<
    "creator_defaults" | "content_type_prefs"
  >("creator_defaults");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listUnifiedReferences()
      .then((items) => {
        if (!active) return;
        setReferences(items);
        if (selectedReferenceId) {
          const hit = items.find((item) => item.reference_id === selectedReferenceId);
          if (hit) {
            setActiveRecord(hit);
            setApprovedTimes(hit.approved_times);
          }
        }
      })
      .catch(() => {
        // Keep the intake bench usable even if references endpoint is unavailable.
      });
    return () => {
      active = false;
    };
  }, [selectedReferenceId]);

  const rawMedia = useMemo(
    () => uploadedMedia.find((m) => m.media_id === rawMediaId) ?? null,
    [uploadedMedia, rawMediaId],
  );
  const editedMedia = useMemo(
    () => uploadedMedia.find((m) => m.media_id === editedMediaId) ?? null,
    [uploadedMedia, editedMediaId],
  );
  const needsExplicitPairs = Boolean(
    rawMedia &&
      editedMedia &&
      rawMedia.duration > 0 &&
      editedMedia.duration > 0 &&
      Math.abs(rawMedia.duration - editedMedia.duration) > ALIGN_TOLERANCE_SEC,
  );

  function loadRecord(record: UnifiedReferenceRecord) {
    setActiveRecord(record);
    setApprovedTimes(record.approved_times);
    setHumanConfirmed(false);
    setSavePreference(false);
    setError(null);
  }

  function toggleSampleTime(at: number) {
    setApprovedTimes((prev) =>
      prev.includes(at)
        ? prev.filter((item) => item !== at)
        : [...prev, at].sort((a, b) => a - b),
    );
    setHumanConfirmed(false);
  }

  async function handleAnalyze() {
    setError(null);
    setNotice(null);
    if (!rawMediaId || !editedMediaId) {
      setError("Choose both a raw and an edited recording you uploaded.");
      return;
    }
    if (rawMediaId === editedMediaId) {
      setError("Choose two distinct recordings for the raw and edited pair.");
      return;
    }
    if (!rightsConfirmed) {
      setError("Confirm ownership or permission for both recordings first.");
      return;
    }

    let timingPairs: Array<[number, number]> | undefined;
    if (timingPairsText.trim() || needsExplicitPairs) {
      try {
        timingPairs = parseTimingPairsText(
          timingPairsText.trim(),
          rawMedia?.duration ?? 0,
          editedMedia?.duration ?? 0,
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Invalid timing pairs.");
        return;
      }
    }

    setBusy(true);
    try {
      const created = await analyzeUnifiedReference({
        raw_media_id: rawMediaId,
        edited_media_id: editedMediaId,
        rights_confirmed: true,
        timing_pairs: timingPairs,
        max_samples: maxSamples,
      });
      setReferences((prev) => [
        created,
        ...prev.filter((item) => item.reference_id !== created.reference_id),
      ]);
      loadRecord(created);
      setNotice(
        `Sampled ${created.observations.length} paired frame(s). Review below before confirming.`,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not analyze reference pair.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    if (!activeRecord) return;
    setError(null);
    setNotice(null);
    if (!rightsConfirmed) {
      setError("Confirm ownership or permission before approving guidance.");
      return;
    }
    if (!humanConfirmed) {
      setError("Check the human-review confirmation box before applying.");
      return;
    }
    if (!approvedTimes.length) {
      setError("Select at least one clear sampled frame to confirm.");
      return;
    }

    setBusy(true);
    try {
      const updated = await confirmUnifiedReference(activeRecord.reference_id, {
        confirmed: true,
        rights_confirmed: true,
        approved_times: approvedTimes,
        save_preference: savePreference,
        memory_scope: memoryScope,
        content_type:
          memoryScope === "content_type_prefs" ? contentType : undefined,
      });
      setReferences((prev) =>
        prev.map((item) =>
          item.reference_id === updated.reference_id ? updated : item,
        ),
      );
      setActiveRecord(updated);
      onSelectReference(updated.reference_id, updated);
      const savedKeys = Object.keys(updated.saved_preferences ?? {});
      setNotice(
        savedKeys.length
          ? `Approved ${updated.approved_times.length} clear frame(s) and saved opt-in preference: ${savedKeys.join(", ")}.`
          : `Approved ${updated.approved_times.length} clear frame(s) for this edit only (nothing saved to memory).`,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not confirm reference guidance.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(referenceId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await deleteUnifiedReference(referenceId);
      setReferences((prev) =>
        prev.filter((item) => item.reference_id !== referenceId),
      );
      if (activeRecord?.reference_id === referenceId) {
        setActiveRecord(null);
        setApprovedTimes([]);
        setHumanConfirmed(false);
      }
      if (selectedReferenceId === referenceId) {
        onSelectReference(null, null);
      }
      setNotice("Deleted paired reference analysis.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not delete reference analysis.",
      );
    } finally {
      setBusy(false);
    }
  }

  const controlsDisabled = disabled || busy;
  const derivedEntries = Object.entries(
    activeRecord?.derived_preferences_preview ?? {},
  );

  return (
    <details className={styles.panelBox} data-testid="paired-reference-review">
      <summary className={styles.sectionHeading} style={{ cursor: "pointer" }}>
        Paired reference analysis (opt-in)
      </summary>
      <p className={styles.hint} style={{ margin: 0 }}>
        Compare a raw and edited recording you own. Only explicitly confirmed,
        fixed editing techniques reach the director prompt — raw model prose and
        external notes are never sent.
      </p>

      {error ? (
        <div className={styles.bannerError} role="alert">
          <AlertTriangle size={15} aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {notice ? (
        <div className={styles.bannerInfo} role="status">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>{notice}</span>
        </div>
      ) : null}

      {selectedReferenceId ? (
        <div className={styles.transportRow}>
          <span className={styles.statusPillOk}>
            Active reference: {selectedReferenceId.slice(0, 12)}
          </span>
          <button
            type="button"
            className={styles.ghostBtn}
            disabled={controlsDisabled}
            onClick={() => onSelectReference(null, null)}
          >
            Clear reference
          </button>
        </div>
      ) : null}

      <div className={styles.fieldRow}>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="ref-raw-media">
            Raw source recording
          </label>
          <select
            id="ref-raw-media"
            className={styles.select}
            value={rawMediaId}
            disabled={controlsDisabled}
            onChange={(e) => setRawMediaId(e.target.value)}
          >
            <option value="">Select owned raw video</option>
            {uploadedMedia.map((m) => (
              <option key={m.media_id} value={m.media_id}>
                {m.filename} ({m.duration ? `${m.duration.toFixed(1)}s` : "ready"})
              </option>
            ))}
          </select>
        </div>

        <div className={styles.field}>
          <label className={styles.label} htmlFor="ref-edited-media">
            Edited reference recording
          </label>
          <select
            id="ref-edited-media"
            className={styles.select}
            value={editedMediaId}
            disabled={controlsDisabled}
            onChange={(e) => setEditedMediaId(e.target.value)}
          >
            <option value="">Select owned edited video</option>
            {uploadedMedia.map((m) => (
              <option key={m.media_id} value={m.media_id}>
                {m.filename} ({m.duration ? `${m.duration.toFixed(1)}s` : "ready"})
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className={styles.fieldRow}>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="ref-sample-count">
            Sample pairs (1–12)
          </label>
          <input
            id="ref-sample-count"
            type="number"
            min={1}
            max={12}
            className={styles.input}
            value={maxSamples}
            disabled={controlsDisabled || Boolean(timingPairsText.trim())}
            onChange={(e) =>
              setMaxSamples(Math.max(1, Math.min(12, Number(e.target.value) || 4)))
            }
          />
        </div>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="ref-timing-pairs">
            Timing pairs {needsExplicitPairs ? "(required for recut)" : "(optional JSON)"}
          </label>
          <input
            id="ref-timing-pairs"
            className={styles.input}
            value={timingPairsText}
            disabled={controlsDisabled}
            onChange={(e) => setTimingPairsText(e.target.value)}
            placeholder="[[1.0, 4.2], [3.5, 9.8]]"
          />
        </div>
      </div>

      <label className={styles.checkboxRow}>
        <input
          type="checkbox"
          checked={rightsConfirmed}
          disabled={controlsDisabled}
          onChange={(e) => setRightsConfirmed(e.target.checked)}
        />
        <span>I own or have permission to analyze both reference recordings.</span>
      </label>

      <div className={styles.transportRow}>
        <span className={styles.hint}>
          {needsExplicitPairs
            ? "Durations differ — supply [edited_sec, raw_sec] pairs."
            : "Equal-length pairs sample aligned midpoints locally."}
        </span>
        <button
          type="button"
          className={styles.secondaryBtn}
          disabled={controlsDisabled || !rawMediaId || !editedMediaId || !rightsConfirmed}
          onClick={() => void handleAnalyze()}
        >
          {busy ? "Analyzing…" : "Analyze pair"}
        </button>
      </div>

      {references.length > 0 ? (
        <div className={styles.field}>
          <span className={styles.label}>Your analyzed references</span>
          {references.map((item) => (
            <div key={item.reference_id} className={styles.transportRow}>
              <button
                type="button"
                className={styles.ghostBtn}
                disabled={controlsDisabled}
                onClick={() => loadRecord(item)}
              >
                <span className={styles.mono}>{item.reference_id.slice(0, 12)}</span>
                <span>
                  {item.status === "approved"
                    ? `Approved (${item.approved_times.length})`
                    : "Pending review"}
                </span>
              </button>
              <div className={styles.topLeft}>
                {item.status === "approved" ? (
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    disabled={controlsDisabled}
                    onClick={() => onSelectReference(item.reference_id, item)}
                  >
                    {selectedReferenceId === item.reference_id ? "Selected" : "Use"}
                  </button>
                ) : null}
                <button
                  type="button"
                  className={styles.ghostBtn}
                  disabled={controlsDisabled}
                  aria-label={`Delete reference ${item.reference_id}`}
                  onClick={() => void handleDelete(item.reference_id)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {activeRecord ? (
        <div className={styles.panelBox} data-testid="reference-draft-detail">
          <div className={styles.transportRow}>
            <span className={styles.sectionHeading}>
              Review {activeRecord.reference_id.slice(0, 12)}
            </span>
            <span
              className={
                activeRecord.status === "approved"
                  ? styles.statusPillOk
                  : styles.statusPillWarn
              }
            >
              {activeRecord.status === "approved" ? "Approved" : "Pending review"}
            </span>
          </div>

          <span className={`${styles.hint} ${styles.mono}`}>
            Raw {activeRecord.timing_summary.raw_duration_sec.toFixed(2)}s → Edited{" "}
            {activeRecord.timing_summary.edited_duration_sec.toFixed(2)}s ·{" "}
            {activeRecord.timing_summary.pacing_profile} ·{" "}
            {activeRecord.timing_summary.alignment_mode}
          </span>

          <div className={styles.field}>
            {activeRecord.observations.map((obs) => {
              const checked = approvedTimes.includes(obs.at);
              const rawUrl = unifiedMediaUrl(obs.raw_frame_url);
              const editedUrl = unifiedMediaUrl(obs.edited_frame_url);
              return (
                <div key={`${activeRecord.reference_id}:${obs.index}`} className={styles.panelBox}>
                  <div className={styles.transportRow}>
                    <label className={styles.checkboxRow}>
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={controlsDisabled || !obs.eligible_for_guidance}
                        onChange={() => toggleSampleTime(obs.at)}
                      />
                      <span className={styles.mono}>
                        edited {obs.at.toFixed(2)}s · raw {obs.source_at.toFixed(2)}s
                      </span>
                    </label>
                    <span
                      className={
                        obs.eligible_for_guidance
                          ? styles.statusPillOk
                          : styles.statusPillWarn
                      }
                    >
                      {obs.technique} · {obs.issue.replace(/_/g, " ")}
                    </span>
                  </div>

                  <div className={styles.fieldRow}>
                    {rawUrl ? (
                      <figure style={{ margin: 0 }}>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={rawUrl}
                          alt={`Raw frame at ${obs.source_at.toFixed(2)} seconds`}
                          className={styles.sheetPreview}
                        />
                        <figcaption className={styles.hint}>Raw</figcaption>
                      </figure>
                    ) : null}
                    {editedUrl ? (
                      <figure style={{ margin: 0 }}>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={editedUrl}
                          alt={`Edited frame at ${obs.at.toFixed(2)} seconds`}
                          className={styles.sheetPreview}
                        />
                        <figcaption className={styles.hint}>Edited</figcaption>
                      </figure>
                    ) : null}
                  </div>

                  <span className={styles.hint}>
                    <strong>Human review note (never sent to prompts):</strong>{" "}
                    {obs.evidence}
                  </span>
                  {obs.eligible_for_guidance && obs.fixed_guidance_preview ? (
                    <span className={styles.hint}>
                      <strong>Fixed rule if approved:</strong>{" "}
                      {obs.fixed_guidance_preview}
                    </span>
                  ) : (
                    <span className={styles.hint}>
                      Excluded from director guidance (must be clear &amp; supported).
                    </span>
                  )}
                </div>
              );
            })}
          </div>

          <label className={styles.checkboxRow}>
            <input
              type="checkbox"
              checked={humanConfirmed}
              disabled={controlsDisabled}
              onChange={(e) => setHumanConfirmed(e.target.checked)}
            />
            <span>
              I inspected the sampled frame pairs and confirm only the checked clear
              techniques may guide this edit.
            </span>
          </label>

          <label className={styles.checkboxRow}>
            <input
              type="checkbox"
              checked={savePreference}
              disabled={controlsDisabled || derivedEntries.length === 0}
              onChange={(e) => setSavePreference(e.target.checked)}
            />
            <span>
              Also save derived preference to memory (opt-in
              {derivedEntries.length
                ? `: ${derivedEntries.map(([k, v]) => `${k}=${v}`).join(", ")}`
                : ""}
              )
            </span>
          </label>

          {savePreference ? (
            <select
              aria-label="Reference preference scope"
              className={styles.select}
              value={memoryScope}
              disabled={controlsDisabled}
              onChange={(e) =>
                setMemoryScope(
                  e.target.value as "creator_defaults" | "content_type_prefs",
                )
              }
            >
              <option value="creator_defaults">Creator defaults</option>
              <option value="content_type_prefs">
                Content type ({contentType})
              </option>
            </select>
          ) : null}

          <div className={styles.transportRow}>
            <span className={styles.hint}>
              {approvedTimes.length} sample(s) checked
            </span>
            <button
              type="button"
              className={styles.primaryBtn}
              disabled={
                controlsDisabled ||
                !rightsConfirmed ||
                !humanConfirmed ||
                approvedTimes.length === 0
              }
              onClick={() => void handleConfirm()}
            >
              {busy ? "Confirming…" : "Confirm reference guidance"}
            </button>
          </div>
        </div>
      ) : null}
    </details>
  );
}
