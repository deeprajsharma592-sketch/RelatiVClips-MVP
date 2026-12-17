// Worst-case processing budgets, mirroring backend/utils/time_estimate.py.
// step: [fixed seconds, seconds per source minute, seconds per clip]
const STAGE_WORST_CASE: Record<number, [number, number, number]> = {
  1: [30, 1.6, 0], // analyze source
  2: [10, 0.5, 0], // energy peaks
  3: [15, 1.5, 0], // hooks / moment candidates
  4: [15, 1, 0], // surgical extraction
  5: [15, 3.2, 0], // transcription (whisper worst case)
  6: [15, 0, 12], // taste / LLM selection
  7: [15, 2.2, 0], // face tracking
  8: [60, 0.7, 60], // render (per clip)
  9: [15, 0.5, 0], // captions / finalize
};

// Matches the backend default before the real source duration is known.
const DEFAULT_SOURCE_MINUTES = 30;

/**
 * Worst-case seconds for a whole job, from source duration + clip count.
 * Deliberately mirrors the backend stage budget so the pre-poll estimate
 * never disagrees with the first server value.
 */
export function estimateInitialGenerationSeconds(
  clipCount: number,
  _enableEditing = true,
  sourceDurationS = 0,
): number {
  const n = Math.max(1, Math.min(4, Math.round(clipCount || 2)));
  const minutes =
    sourceDurationS > 0
      ? Math.min(90, sourceDurationS / 60)
      : DEFAULT_SOURCE_MINUTES;
  let total = 0;
  for (let step = 1; step <= 9; step++) {
    const [fixed, perMinute, perClip] = STAGE_WORST_CASE[step];
    total += step === 8
      ? fixed * n + perMinute * minutes
      : fixed + perMinute * minutes + perClip * n;
  }
  return Math.max(45, Math.ceil(total / 5) * 5);
}

export function formatEstimatedDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  if (mins <= 0) return `${secs}s`;
  if (secs === 0) return `${mins}m`;
  return `${mins}m ${secs}s`;
}

/** Rounded-up wording for an upper bound: never shows a shrinking promise. */
export function formatWorstCaseDuration(seconds: number): string {
  if (seconds <= 0) return "finishing";
  if (seconds < 60) return "under 1 min";
  return `${Math.ceil(seconds / 60)} min`;
}

/** A deadline in job seconds. Repeated polls of a stalled stage cannot extend it. */
export function createJobDeadline() {
  let stage = "";
  let deadline: number | null = null;
  return (status: {
    status: string;
    step_number?: number | null;
    time_elapsed_seconds?: number | null;
    time_estimate_seconds?: number | null;
    time_estimate_total_seconds?: number | null;
  }) => {
    const nextStage = `${status.status}/${status.step_number ?? 0}`;
    const elapsed = status.time_elapsed_seconds;
    const remaining = status.time_estimate_seconds;
    const candidate = elapsed != null && elapsed >= 0 && remaining != null && remaining >= 0
      ? elapsed + remaining
      : status.time_estimate_total_seconds;
    if (candidate == null || !Number.isFinite(candidate) || candidate < 0) return deadline;
    deadline = stage === nextStage && deadline != null ? Math.min(deadline, candidate) : candidate;
    stage = nextStage;
    return deadline;
  };
}

export function jobStartMillis(now: number, elapsedSeconds: number): number {
  return now - Math.max(0, elapsedSeconds) * 1000;
}
