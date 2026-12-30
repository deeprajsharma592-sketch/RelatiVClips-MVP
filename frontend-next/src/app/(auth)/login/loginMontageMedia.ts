import demoClipsData from "@/data/demoClips.json";

export const ATLAS_COLS = 5;
export const ATLAS_ROWS = 3;
export const ATLAS_TOTAL_CELLS = ATLAS_COLS * ATLAS_ROWS;
export const ATLAS_INSET_PAD = 0.014;
export const ATLAS_CELL_SPAN = 1 - ATLAS_INSET_PAD * 2;
export const REVERSE_FISHEYE_DESKTOP = 0.42;
export const REVERSE_FISHEYE_MOBILE = 0.24;

export const LOGIN_ATLAS_MEDIA = {
  desktopVideoSrc: "/login-montage/r2-atlas.mp4",
  phoneVideoSrc: "/login-montage/r2-atlas-phone.mp4",
  posterSrc: "/login-montage/r2-atlas-poster.jpg",
  desktopWidth: 1600,
  desktopHeight: 1440,
  phoneWidth: 960,
  phoneHeight: 864,
  cols: ATLAS_COLS,
  rows: ATLAS_ROWS,
  phoneMaxWidthPx: 900,
  /** Throttle GPU video frame uploads (~26 fps max, single-atlas playback technique). */
  uploadIntervalMs: 38,
} as const;

export interface AtlasClipEntry {
  cellIndex: number;
  row: number;
  col: number;
  sourceId: string;
  clipId: string;
  r2Url: string;
  posterThumb: string;
  category: string;
}

export interface LoginMediaHookSpec {
  hookId: "steve-1" | "steve-2";
  atlasCellIndex: number;
  expectedVideoSrc: string;
  status: "awaiting_source";
  notes: string;
}

/**
 * Curated 5 x 3 set of 15 unique RelatiV R2 demo clips baked into
 * `/login-montage/r2-atlas.mp4` (320x480 per cell, zero repeats on screen).
 * Excludes text-heavy screenshots, PDFs, white slides, and cluttered HUD overlays.
 */
export const CURATED_ATLAS_CLIPS: readonly (readonly [sourceId: string, clipId: string])[] = [
  // Row 0 — top curved arch
  ["tjfaAsbaayc", "tjfaAsbaayc_1_328s"],
  ["NQ6gWHMvna8", "NQ6gWHMvna8_2_401s"],
  ["FUtgcOxRrqY", "FUtgcOxRrqY_1_24s"],
  ["QGIY1frbVik", "QGIY1frbVik_1_0s"],
  ["s1Zt8lA8c7E", "s1Zt8lA8c7E_2_240s"],
  // Row 1 — flanks the opaque centered login card (cell 7 sits behind card)
  ["psF4pveajSI", "psF4pveajSI_3_2166s"],
  ["xWk9MP4ed-4", "xWk9MP4ed-4_3_294s"],
  ["bASwlpgUBR8", "bASwlpgUBR8_1_108s"],
  ["xGoQcOIONVs", "xGoQcOIONVs_1_30s"],
  ["4IOAbfXuv9s", "4IOAbfXuv9s_1_45s"],
  // Row 2 — bottom curved arch
  ["E9P8rXGnzHc", "E9P8rXGnzHc_1_1391s"],
  ["MpftE7RwQnM", "MpftE7RwQnM_1_77s"],
  ["_w_bjzQ3yV0", "_w_bjzQ3yV0_1_100s"],
  ["moRYAnvYBYw", "moRYAnvYBYw_1_97s"],
  ["AhP7zqoNbe8", "AhP7zqoNbe8_fill_7_245s"],
];

const R2_BASE = "https://media.relativclips.com";

export const LOGIN_ATLAS_CLIPS: readonly AtlasClipEntry[] = CURATED_ATLAS_CLIPS.map(
  ([sourceId, clipId], cellIndex) => {
    const source = demoClipsData.sources.find((s) => s.id === sourceId);
    const clip = demoClipsData.clips.find(
      (c) => c.sourceId === sourceId && c.id === clipId,
    );
    if (!source || !clip) {
      throw new Error(`Missing R2 demo clip metadata: ${sourceId}/${clipId}`);
    }
    return {
      cellIndex,
      row: Math.floor(cellIndex / ATLAS_COLS),
      col: cellIndex % ATLAS_COLS,
      sourceId,
      clipId,
      r2Url: `${R2_BASE}/demo/${sourceId}/${clipId}.preview.mp4`,
      posterThumb: clip.thumb,
      category: source.category,
    };
  },
);

/**
 * Optional replacement slots once SteveWillDoIt footage is sourced and cleared.
 * Currently no SteveWillDoIt clip exists locally or in R2 `demoClips.json`, so all
 * 15 atlas cells hold curated RelatiV R2 clips (zero 404s, zero AI animation).
 */
export const LOGIN_STEVE_MEDIA_HOOKS: readonly LoginMediaHookSpec[] = [
  {
    hookId: "steve-1",
    atlasCellIndex: 5,
    expectedVideoSrc: "/login-montage/steve-1.mp4",
    status: "awaiting_source",
    notes: "Left eye-level flank slot (row 1, col 0) — drop sourced clip and re-bake atlas.",
  },
  {
    hookId: "steve-2",
    atlasCellIndex: 9,
    expectedVideoSrc: "/login-montage/steve-2.mp4",
    status: "awaiting_source",
    notes: "Right eye-level flank slot (row 1, col 4) — drop sourced clip and re-bake atlas.",
  },
];

export function selectAtlasVideoSrc(viewportWidth: number): string {
  return viewportWidth <= LOGIN_ATLAS_MEDIA.phoneMaxWidthPx
    ? LOGIN_ATLAS_MEDIA.phoneVideoSrc
    : LOGIN_ATLAS_MEDIA.desktopVideoSrc;
}

export function atlasCellUvRect(cellIndex: number): {
  u0: number;
  v0: number;
  uSpan: number;
  vSpan: number;
} {
  const clamped = Math.max(0, Math.min(ATLAS_TOTAL_CELLS - 1, Math.floor(cellIndex)));
  const col = clamped % ATLAS_COLS;
  const row = Math.floor(clamped / ATLAS_COLS);
  return {
    u0: (col + ATLAS_INSET_PAD) / ATLAS_COLS,
    v0: (ATLAS_ROWS - 1 - row + ATLAS_INSET_PAD) / ATLAS_ROWS,
    uSpan: ATLAS_CELL_SPAN / ATLAS_COLS,
    vSpan: ATLAS_CELL_SPAN / ATLAS_ROWS,
  };
}

/**
 * Maps a tilted showcase column & scrolling row into one of the 15 unique atlas
 * cells. Each of the 5 columns owns 3 disjoint clips, so alternating columns
 * can stream continuously in opposite directions without repeating clips across
 * neighboring columns at any timestamp.
 */
export function splitColumnCellIndex(col: number, row: number): number {
  const c = ((Math.floor(col) % ATLAS_COLS) + ATLAS_COLS) % ATLAS_COLS;
  const r = ((Math.floor(row) % ATLAS_ROWS) + ATLAS_ROWS) % ATLAS_ROWS;
  return c * ATLAS_ROWS + r;
}

/**
 * Reverse-fisheye (concave / pincushion) radial mapping utility.
 */
export function computeReverseFisheyeUV(
  px: number,
  py: number,
  strength = REVERSE_FISHEYE_DESKTOP,
): { wx: number; wy: number } {
  const r2 = px * px + py * py;
  const denom = 1 + strength * r2;
  return { wx: px / denom, wy: py / denom };
}
