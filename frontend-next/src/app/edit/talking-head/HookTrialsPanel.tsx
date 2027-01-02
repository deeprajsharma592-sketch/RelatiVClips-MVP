"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Layers } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import { unifiedMediaUrl } from "@/lib/unified-edit-api";
import styles from "./unified-talking-head.module.css";

export interface HookTrialCandidate {
  take_id: string;
  source_id: string;
  span_id: string | null;
  source_start: number;
  source_end: number;
  duration: number;
  text: string;
  reason: string;
  word_count: number;
  eligible: boolean;
  ineligible_reason: string | null;
  media_url: string | null;
}

export interface HookTrialCandidatesResponse {
  session_id: string;
  eligible: boolean;
  blocker_code: string | null;
  min_trials: number;
  max_trials: number;
  eligible_count: number;
  approved: boolean;
  approved_version_id: string | null;
  current_version_id: string;
  timeline_hash: string;
  source_map_hash: string;
  body_span_count: number;
  body_duration_sec: number;
  locked_opening_scene_ids: string[];
  locked_body_scene_ids: string[];
  candidates: HookTrialCandidate[];
}

export interface HookTrialItem {
  trial_id: string;
  slot_index: number;
  label: string;
  alternate_source_id: string;
  download_url: string;
  contact_sheet_url: string | null;
  hook_duration_sec: number;
  body_duration_sec: number;
  total_duration_sec: number;
  delta_from_baseline_sec: number;
  width: number;
  height: number;
  boundary_transition_style: string;
  body_timing_lock: { passed: boolean; issues: string[] };
  audio_lock: {
    passed: boolean;
    av_sync_delta_ms: number;
    body_audio_corr: number | null;
    body_audio_checked: boolean;
    body_audio_reference: string | null;
    issues: string[];
  };
  qa_report: { passed: boolean; error_count?: number };
  warnings: string[];
  ok: boolean;
  issues: string[];
}

export interface HookTrialPack {
  ok: boolean;
  pack_id: string;
  approved_version_id: string;
  approved_timeline_hash: string;
  baseline_opening_duration_sec: number;
  body_duration_sec: number;
  polish_audio: boolean;
  reused_existing_pack: boolean;
  trial_count: number;
  trials: HookTrialItem[];
  issues: string[];
}

export interface HookTrialsPanelProps {
  sessionId: string;
  versionId: string;
  timelineHash: string;
  approvedVersionId: string | null;
  disabled?: boolean;
}

const BLOCKER_COPY: Record<string, string> = {
  approval_required:
    "Approve and export the current version first to unlock opening hook trials.",
  not_multi_span_session:
    "Hook trials need an opening hook span plus at least one locked body span.",
  opening_scene_locked:
    "Unlock opening/straddling scene(s) before trying alternate opening hooks. Body scene locks stay intact.",
  insufficient_alternate_takes:
    "At least 2 distinct alternate opening takes are required.",
  invalid_session_topology:
    "Session spans are not contiguous enough to keep body timing locked.",
};

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiPath(path), {
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let message = `Request failed (HTTP ${res.status})`;
    try {
      const payload = (await res.json()) as {
        detail?: string | { message?: string };
      };
      if (typeof payload.detail === "string" && payload.detail.trim()) {
        message = payload.detail;
      } else if (
        payload.detail &&
        typeof payload.detail === "object" &&
        typeof payload.detail.message === "string"
      ) {
        message = payload.detail.message;
      }
    } catch {
      // Keep default HTTP message
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export default function HookTrialsPanel({
  sessionId,
  versionId,
  timelineHash,
  approvedVersionId,
  disabled = false,
}: HookTrialsPanelProps) {
  const [info, setInfo] = useState<HookTrialCandidatesResponse | null>(null);
  const [packs, setPacks] = useState<HookTrialPack[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [polishAudio, setPolishAudio] = useState(true);
  const [confirmed, setConfirmed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function sync() {
      try {
        const [candResp, packsResp] = await Promise.all([
          fetchJson<HookTrialCandidatesResponse>(
            `/api/v1/edit/unified/sessions/${sessionId}/hook-trials/candidates`,
          ),
          fetchJson<{ packs: HookTrialPack[] }>(
            `/api/v1/edit/unified/sessions/${sessionId}/hook-trials`,
          ),
        ]);
        if (cancelled) return;
        setLoading(false);
        setError(null);
        setConfirmed(false);
        setNotice(null);
        setInfo(candResp);
        setPacks(packsResp.packs ?? []);
        setSelectedIds((prev) => {
          const eligibleSet = new Set(
            candResp.candidates
              .filter((c) => c.eligible)
              .map((c) => c.source_id),
          );
          const kept = prev.filter((id) => eligibleSet.has(id));
          if (kept.length >= candResp.min_trials) {
            return kept.slice(0, candResp.max_trials);
          }
          return candResp.candidates
            .filter((c) => c.eligible)
            .slice(0, candResp.max_trials)
            .map((c) => c.source_id);
        });
      } catch (err) {
        if (cancelled) return;
        setLoading(false);
        setError(
          err instanceof Error ? err.message : "Could not load hook trial takes.",
        );
      }
    }
    void sync();
    return () => {
      cancelled = true;
    };
  }, [sessionId, versionId, timelineHash, approvedVersionId]);

  function toggleTake(sourceId: string) {
    setSelectedIds((prev) => {
      if (prev.includes(sourceId)) {
        return prev.filter((id) => id !== sourceId);
      }
      if (prev.length >= (info?.max_trials ?? 3)) {
        return prev;
      }
      return [...prev, sourceId];
    });
    setConfirmed(false);
  }

  async function handleExport() {
    if (!info || !confirmed) return;
    if (selectedIds.length < info.min_trials || selectedIds.length > info.max_trials) {
      setError(
        `Select ${info.min_trials}–${info.max_trials} distinct alternate opening takes.`,
      );
      return;
    }
    setExporting(true);
    setError(null);
    setNotice(null);
    try {
      const pack = await fetchJson<HookTrialPack>(
        `/api/v1/edit/unified/sessions/${sessionId}/hook-trials`,
        {
          method: "POST",
          body: JSON.stringify({
            explicit_export: true,
            approved_version_id: versionId,
            approved_timeline_hash: timelineHash,
            alternate_source_ids: selectedIds,
            polish_audio: polishAudio,
            enable_bed: false,
          }),
        },
      );
      setPacks((prev) => [
        pack,
        ...prev.filter((p) => p.pack_id !== pack.pack_id),
      ]);
      setNotice(
        pack.reused_existing_pack
          ? `Reused verified pack ${pack.pack_id} (${pack.trial_count} hook trial MP4s).`
          : `Exported ${pack.trial_count} opening hook trial MP4(s) with locked body timing and audio.`,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Opening hook trial export failed.",
      );
    } finally {
      setExporting(false);
    }
  }

  const eligibleTakes = (info?.candidates ?? []).filter((c) => c.eligible);
  const canExport =
    !disabled &&
    !exporting &&
    Boolean(info?.eligible) &&
    confirmed &&
    selectedIds.length >= (info?.min_trials ?? 2) &&
    selectedIds.length <= (info?.max_trials ?? 3);

  const activePack = packs[0] ?? null;

  return (
    <section
      className={styles.panelBox}
      data-testid="hook-trials-panel"
      aria-label="Alternative opening hook trials"
    >
      <div className={styles.transportRow}>
        <h3 className={styles.sectionHeading}>
          <Layers size={14} aria-hidden="true" /> Alternative opening hooks
        </h3>
        <span
          className={
            info?.eligible ? styles.statusPillOk : styles.statusPillWarn
          }
        >
          {info?.eligible
            ? `${info.eligible_count} takes ready`
            : loading
              ? "Checking…"
              : "Unavailable"}
        </span>
      </div>

      <span className={`${styles.hint} ${styles.mono}`}>
        Target: {versionId} · {timelineHash.slice(0, 12)}
        {info && info.body_duration_sec > 0
          ? ` · body ${info.body_duration_sec.toFixed(2)}s locked`
          : ""}
      </span>

      {info?.blocker_code ? (
        <div className={styles.bannerWarn} role="status">
          <AlertTriangle size={14} aria-hidden="true" />
          <span>
            {BLOCKER_COPY[info.blocker_code] ??
              "This session is not eligible for opening hook trials."}
          </span>
        </div>
      ) : null}

      {error ? (
        <div className={styles.bannerError} role="alert">
          <AlertTriangle size={14} aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {notice ? (
        <div className={styles.bannerInfo} role="status">
          <CheckCircle2 size={14} aria-hidden="true" />
          <span>{notice}</span>
        </div>
      ) : null}

      {eligibleTakes.length > 0 ? (
        <fieldset className={styles.field} disabled={disabled || exporting}>
          <legend className={styles.label}>
            Choose 2–3 actual alternate opening takes ({selectedIds.length}{" "}
            selected)
          </legend>
          {eligibleTakes.map((cand) => {
            const checked = selectedIds.includes(cand.source_id);
            const atLimit = !checked && selectedIds.length >= (info?.max_trials ?? 3);
            return (
              <label key={cand.take_id} className={styles.checkboxRow}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={atLimit}
                  onChange={() => toggleTake(cand.source_id)}
                />
                <span>
                  <span className={styles.mono}>
                    {cand.source_id} ({cand.duration.toFixed(2)}s)
                  </span>
                  {cand.text ? ` — ${cand.text.slice(0, 90)}` : ""}
                </span>
              </label>
            );
          })}
        </fieldset>
      ) : null}

      <label className={styles.checkboxRow}>
        <input
          type="checkbox"
          checked={polishAudio}
          disabled={disabled || exporting}
          onChange={(e) => {
            setPolishAudio(e.target.checked);
            setConfirmed(false);
          }}
        />
        <span>Apply dialogue polish &amp; locked body SFX cues</span>
      </label>

      <label className={styles.checkboxRow}>
        <input
          type="checkbox"
          checked={confirmed}
          disabled={disabled || exporting || !info?.eligible}
          onChange={(e) => setConfirmed(e.target.checked)}
        />
        <span>
          Export {selectedIds.length || "2–3"} trial MP4(s) while keeping body
          timing, audio locks, and approved baseline unchanged
        </span>
      </label>

      <button
        type="button"
        className={styles.secondaryBtn}
        disabled={!canExport}
        onClick={() => void handleExport()}
      >
        <Download size={14} aria-hidden="true" />
        <span>
          {exporting
            ? "Rendering hook trials…"
            : `Export ${selectedIds.length || 2} hook trials`}
        </span>
      </button>

      {activePack ? (
        <ul className={styles.parityList} data-testid="hook-trials-results">
          {activePack.trials.map((tr) => (
            <li key={tr.trial_id} className={styles.parityRow}>
              <div>
                <div className={styles.mono}>
                  {tr.label} · {tr.hook_duration_sec.toFixed(2)}s hook (
                  {tr.delta_from_baseline_sec >= 0 ? "+" : ""}
                  {tr.delta_from_baseline_sec.toFixed(2)}s)
                </div>
                <div className={styles.hint}>
                  <span
                    className={
                      tr.ok && tr.body_timing_lock.passed && tr.audio_lock.passed
                        ? styles.parityPass
                        : styles.parityFail
                    }
                  >
                    {tr.ok ? "Locked & verified" : "Check issues"}
                  </span>
                  {" · "}A/V {tr.audio_lock.av_sync_delta_ms.toFixed(1)}ms
                  {tr.audio_lock.body_audio_corr !== null
                    ? ` · body PCM r=${tr.audio_lock.body_audio_corr.toFixed(3)}`
                    : ""}
                </div>
              </div>
              <a
                href={unifiedMediaUrl(tr.download_url) ?? "#"}
                download={`${activePack.pack_id}_${tr.trial_id}.mp4`}
                className={styles.ghostBtn}
              >
                <Download size={13} aria-hidden="true" />
                <span>MP4</span>
              </a>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
