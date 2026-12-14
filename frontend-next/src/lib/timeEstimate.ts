// Worst-case processing budgets, mirroring backend/utils/time_estimate.py.
// step: [fixed seconds, seconds per source minute, seconds per clip]
const STAGE_WORST_CASE: Record<number, [number, number, number]> = {
  1: [75, 1.6, 0], // fetch + captions/audio
  2: [15, 0.5, 0], // audio analysis
  3: [30, 3.2, 0], // transcript (whisper worst case)
  4: [25, 0, 12], // LLM selection + critic
  5: [20, 2.2, 0], // face tracking
  6: [70, 0.7, 70], // render (per clip)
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
  for (let step = 1; step <= 6; step++) {
    const [fixed, perMinute, perClip] = STAGE_WORST_CASE[step];
    total += step === 6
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
