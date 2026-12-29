export type SourceRange = { start: number; end: number; percent?: boolean };

export const MAX_SELECTION_SECONDS = 3600;

export function formatTime(seconds: number) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return [Math.floor(seconds / 3600), pad(Math.floor(seconds / 60) % 60), pad(seconds % 60)].join(":");
}

export function readTime(value: string) {
  const parts = value.trim().split(":");
  if (parts.length > 3 || parts.some((p, i) => !/^\d+$/.test(p) || (i > 0 && Number(p) >= 60))) return NaN;
  const seconds = parts.reduce((sum, p) => sum * 60 + Number(p), 0);
  return Number.isSafeInteger(seconds) ? seconds : NaN;
}

export function validRange(start: number, end: number, duration?: number) {
  return Number.isSafeInteger(start) && Number.isSafeInteger(end) && start >= 0 && start < end &&
    (duration === undefined || end <= duration);
}

export function initialModalSourceRange(
  hasYouTubeId: boolean,
  initialPreview?: { duration?: number } | null,
  saved?: SourceRange,
): SourceRange | null | undefined {
  if (saved) return saved;
  if (!hasYouTubeId) return null;
  const duration = initialPreview?.duration;
  if (typeof duration === "number" && Number.isSafeInteger(duration) && duration > 0) {
    return duration <= MAX_SELECTION_SECONDS ? undefined : null;
  }
  // Keep Generate locked until duration is analyzed and confirmed <= 60 min (or trimmed).
  return null;
}

export function isSourceSelectionReady(params: {
  duration?: number;
  full: boolean;
  valid: boolean;
  overLimit: boolean;
  awaitingEnd: boolean;
  hasPercentTrim?: boolean;
}): boolean {
  const { duration, full, valid, overLimit, awaitingEnd, hasPercentTrim } = params;
  if (overLimit || awaitingEnd) return false;
  if (full) {
    return Boolean(duration && duration <= MAX_SELECTION_SECONDS);
  }
  return valid || Boolean(!duration && hasPercentTrim);
}

export function formatSelection(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return [minutes && `${minutes} min`, remainder && `${remainder} sec`, "selected"].filter(Boolean).join(" ");
}
