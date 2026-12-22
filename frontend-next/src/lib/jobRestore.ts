// Reload/reconnect rules for a clip job opened from a dashboard URL.
//
// A `?taskId=` (or a saved job behind `?url=`) is only a claim until the API
// answers. Until then the dashboard must not invent progress, an elapsed time,
// an ETA, a cancel target or an expiry — it may only hold a neutral
// "reconnecting" state. Once a status arrives, every one of those numbers comes
// from the server so a mid-job reload looks identical to a job never closed.

import type { StatusResponse } from "@/types";
import { canRetryTaskStatus, TaskStatusError } from "./task-status";

/** How long a bare `started_at` fallback is still believable. */
const MAX_TRUSTED_START_AGE_SECONDS = 6 * 60 * 60;

/**
 * idle: no job link on screen.
 * checking: the link has not been confirmed by the API yet.
 * live: the API confirmed a running job; server numbers may be shown.
 * missing: the API says this account has no such job.
 */
export type JobPhase = "idle" | "checking" | "live" | "missing";

/** Neutral copy shown while a linked job is being confirmed. */
export const JOB_RECONNECTING_STEP = "Reconnecting to your job…";

export interface JobStartView {
  phase: JobPhase;
  isGenerating: boolean;
  /** true: drop numbers left over from another job before showing anything. */
  resetNumbers: boolean;
  /** null means "unknown": keep the last value instead of inventing one. */
  progress: number | null;
  elapsedSeconds: number | null;
  estimatedTotalSeconds: number | null;
  stepName: string | null;
}

/**
 * A job reopened from a URL or a saved intake. Nothing about it is known yet,
 * so progress, elapsed time, ETA and cancel ownership stay empty; the panel
 * shows a neutral reconnect state until the API answers.
 */
export function reopenedJobView(): JobStartView {
  return {
    phase: "checking",
    isGenerating: false,
    resetNumbers: true,
    progress: null,
    elapsedSeconds: null,
    estimatedTotalSeconds: null,
    stepName: JOB_RECONNECTING_STEP,
  };
}

/**
 * A job submitted from this page. Its clock genuinely starts at zero and the
 * client estimate is the submit-time budget, so both may be shown immediately.
 */
export function freshJobView(estimateSeconds: number): JobStartView {
  return {
    phase: "live",
    isGenerating: true,
    resetNumbers: true,
    progress: 20,
    elapsedSeconds: 0,
    estimatedTotalSeconds: estimateSeconds,
    stepName: null,
  };
}

/**
 * A task this page is already polling (its own URL update re-ran the intake
 * effect). Keep the numbers on screen instead of rewinding them.
 */
export function resumedJobView(): JobStartView {
  return {
    phase: "live",
    isGenerating: true,
    resetNumbers: false,
    progress: null,
    elapsedSeconds: null,
    estimatedTotalSeconds: null,
    stepName: null,
  };
}

/** A linked job is unverified, so the processing panel must stay neutral. */
export function isCheckingJob(phase: JobPhase): boolean {
  return phase === "checking";
}

/** Only a confirmed job may publish progress, elapsed time or an ETA. */
export function hasLiveJobStatus(phase: JobPhase): boolean {
  return phase === "live";
}

/**
 * Progress straight from the server response, normalised to 0–100.
 * Returns null when the server has no opinion, so the caller keeps the last
 * value instead of falling back to a fabricated percentage.
 */
export function progressFromStatus(status: Pick<StatusResponse, "progress">): number | null {
  const raw = status.progress;
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw < 0) return null;
  const percent = raw <= 1 ? raw * 100 : raw;
  return Math.min(100, Math.max(0, Math.round(percent)));
}

export function parseServerTimestamp(value?: string | null): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * Elapsed job seconds according to the server.
 *
 * `time_elapsed_seconds` is authoritative. `started_at` is only a fallback: the
 * API writes it in server-local time, so a browser in another zone would
 * otherwise invent an offset. Out-of-range derived values are discarded rather
 * than shown as a bogus clock.
 */
export function elapsedSecondsFromStatus(
  status: Pick<StatusResponse, "time_elapsed_seconds" | "started_at">,
  now: number,
): number | null {
  const reported = status.time_elapsed_seconds;
  if (typeof reported === "number" && Number.isFinite(reported) && reported >= 0) {
    return Math.floor(reported);
  }
  const started = parseServerTimestamp(status.started_at);
  if (started == null) return null;
  const seconds = Math.floor((now - started) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0 || seconds > MAX_TRUSTED_START_AGE_SECONDS) return null;
  return seconds;
}

export type JobStatusFailure = "retry" | "missing" | "unauthorized" | "failed";

export const MISSING_JOB_MESSAGE =
  "This job isn’t available in your account. It may have expired, or it was started under a different sign-in.";

export const UNAUTHORIZED_JOB_MESSAGE =
  "Your session can’t see this job. Sign in again to reopen it.";

/**
 * Decide what a status lookup failure means.
 *
 * `retry` keeps polling through transient faults. `missing` and `unauthorized`
 * are the API's ownership answers — they must be reported honestly instead of
 * being dressed up as a processing job or a failed render.
 */
export function classifyJobStatusFailure(error: unknown): {
  kind: JobStatusFailure;
  message: string | null;
} {
  if (canRetryTaskStatus(error)) return { kind: "retry", message: null };
  if (error instanceof TaskStatusError) {
    if (error.status === 404) return { kind: "missing", message: MISSING_JOB_MESSAGE };
    if (error.status === 401 || error.status === 403) {
      return { kind: "unauthorized", message: UNAUTHORIZED_JOB_MESSAGE };
    }
  }
  return { kind: "failed", message: error instanceof Error ? error.message : null };
}

/**
 * A submit rejected because the plan already has a job running. The dashboard
 * should reattach to that job instead of reporting an error or retrying.
 */
export function isActiveJobLimitError(error: unknown): boolean {
  const message = error instanceof Error ? error.message.toLowerCase() : "";
  if (!message) return false;
  return (
    message.includes("active processing task") ||
    message.includes("processing slots are in use") ||
    message.includes("already have an active") ||
    message.includes("job limit reached")
  );
}

/**
 * A cancel that arrives after the worker already settled the job is not a
 * failure — the job simply finished first. The API answers 409 with
 * "This video has already finished processing." / "This job is no longer running."
 * and 404 when the row is gone, so match on the returned message.
 */
export function isSettledCancelError(error: unknown): boolean {
  const message = error instanceof Error ? error.message.toLowerCase() : "";
  if (!message) return false;
  return (
    message.includes("already finished") ||
    message.includes("already completed") ||
    message.includes("no longer running") ||
    message.includes("task not found")
  );
}

/**
 * One shared in-flight request per intake key, so a re-run of the intake effect
 * (React strict mode, a fast re-render) cannot submit the same job twice.
 * Callers release the entry after it settles.
 */
export function shareInflight<T>(
  inflight: Map<string, Promise<T>>,
  key: string,
  run: () => Promise<T>,
): Promise<T> {
  const existing = inflight.get(key);
  if (existing) return existing;
  const promise = run();
  inflight.set(key, promise);
  return promise;
}

export function releaseInflight<T>(
  inflight: Map<string, Promise<T>>,
  key: string,
  promise: Promise<T>,
): void {
  if (inflight.get(key) === promise) inflight.delete(key);
}
