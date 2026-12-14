export type SourceRange = { start: number; end: number; percent?: boolean };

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

export function formatSelection(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return [minutes && `${minutes} min`, remainder && `${remainder} sec`, "selected"].filter(Boolean).join(" ");
}
