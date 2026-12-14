export function estimateInitialGenerationSeconds(
  clipCount: number,
  enableEditing = true,
): number {
  const count = Math.max(1, Math.min(10, Math.round(clipCount || 2)));
  const pipelineBase = 45;
  const perClip = enableEditing ? 45 : 25;
  const padded = Math.ceil((pipelineBase + count * perClip) * 1.35 + 15);
  return Math.max(45, Math.ceil(padded / 5) * 5);
}

export function formatEstimatedDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  if (mins <= 0) return `${secs}s`;
  if (secs === 0) return `${mins}m`;
  return `${mins}m ${secs}s`;
}
