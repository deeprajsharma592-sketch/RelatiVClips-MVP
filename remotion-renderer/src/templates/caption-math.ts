/**
 * Pure caption grouping helpers for the refined CaptionKinetic lane.
 * No React/Remotion imports so tests can bundle this module directly.
 */

export interface CaptionWordLike {
  w: string;
  t0: number;
  t1: number;
}

export interface CaptionChunk<T extends CaptionWordLike = CaptionWordLike> {
  words: T[];
  /** Original indices into the caption word list (for emphasis lookup). */
  indices: number[];
  start: number;
  end: number;
}

/**
 * Splits a caption's words into contiguous chunks of at most `maxWords`
 * (2–3 for Nightfall) while preserving each word's original timing. Chunk
 * windows are bridged so the lane stays continuous from first word to last.
 */
export function splitCaptionChunks<T extends CaptionWordLike>(
  words: readonly T[],
  maxWords: number,
  captionStart?: number,
  captionEnd?: number,
): CaptionChunk<T>[] {
  const list = (words || []).filter((word) => word && typeof word === "object");
  if (list.length === 0) return [];
  const cap = Math.max(1, Math.min(6, Math.round(Number.isFinite(maxWords) ? maxWords : 3)));
  const chunks: CaptionChunk<T>[] = [];
  for (let i = 0; i < list.length; i += cap) {
    const slice = list.slice(i, i + cap);
    const indices = slice.map((_, j) => i + j);
    const first = slice[0];
    const last = slice[slice.length - 1];
    let start = Number.isFinite(Number(first.t0)) ? Number(first.t0) : 0;
    let end = Number.isFinite(Number(last.t1)) ? Number(last.t1) : start + 0.2;
    if (i === 0 && Number.isFinite(Number(captionStart))) {
      start = Math.min(start, Number(captionStart));
    }
    if (i + cap >= list.length && Number.isFinite(Number(captionEnd))) {
      end = Math.max(end, Number(captionEnd));
    }
    end = Math.max(end, start + 0.05);
    chunks.push({ words: slice, indices, start, end });
  }
  // Bridge any tiny gap between consecutive chunks so the lane stays continuous.
  for (let i = 0; i < chunks.length - 1; i += 1) {
    const current = chunks[i];
    const next = chunks[i + 1];
    if (next.start > current.end && next.start - current.end < 0.12) {
      current.end = next.start;
    } else if (next.start < current.end) {
      // Slight overlap: next chunk takes over at its first word start.
      current.end = Math.max(current.start + 0.05, next.start);
    }
  }
  return chunks;
}

/** Picks the chunk active at time `t` (falls back to the nearest started chunk). */
export function activeCaptionChunk<T extends CaptionWordLike>(
  chunks: readonly CaptionChunk<T>[],
  t: number,
): CaptionChunk<T> | null {
  if (!chunks.length) return null;
  for (const chunk of chunks) {
    if (t >= chunk.start - 0.0005 && t < chunk.end + 0.0005) return chunk;
  }
  let lastStarted: CaptionChunk<T> | null = null;
  for (const chunk of chunks) {
    if (t >= chunk.start) lastStarted = chunk;
  }
  return lastStarted;
}
