import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  ATLAS_COLS,
  ATLAS_INSET_PAD,
  ATLAS_ROWS,
  ATLAS_TOTAL_CELLS,
  LOGIN_ATLAS_CLIPS,
  LOGIN_ATLAS_MEDIA,
  LOGIN_STEVE_MEDIA_HOOKS,
  atlasCellUvRect,
  selectAtlasVideoSrc,
  splitColumnCellIndex,
} from "./loginMontageMedia";

const publicDir = path.resolve(process.cwd(), "public");

describe("auth split-screen R2 video atlas", () => {
  it("curates 15 unique R2 demo clips into a 5x3 atlas", () => {
    expect(ATLAS_TOTAL_CELLS).toBe(15);
    expect(LOGIN_ATLAS_CLIPS).toHaveLength(ATLAS_TOTAL_CELLS);
    expect(new Set(LOGIN_ATLAS_CLIPS.map((c) => c.sourceId)).size).toBe(ATLAS_TOTAL_CELLS);
    expect(new Set(LOGIN_ATLAS_CLIPS.map((c) => c.r2Url)).size).toBe(ATLAS_TOTAL_CELLS);
    for (const clip of LOGIN_ATLAS_CLIPS) {
      expect(clip.r2Url).toMatch(/^https:\/\/media\.relativclips\.com\/demo\/.+\.preview\.mp4$/);
    }
  });

  it("ships generated atlas assets and the glossy agent logo under public/", () => {
    for (const rel of [
      LOGIN_ATLAS_MEDIA.desktopVideoSrc,
      LOGIN_ATLAS_MEDIA.phoneVideoSrc,
      LOGIN_ATLAS_MEDIA.posterSrc,
      "/editor-buddy/agent.png",
    ]) {
      const file = path.join(publicDir, rel.replace(/^\//, ""));
      expect(fs.existsSync(file), `missing asset: ${rel}`).toBe(true);
      expect(fs.statSync(file).size).toBeGreaterThan(10_000);
    }
    expect(selectAtlasVideoSrc(1440)).toBe(LOGIN_ATLAS_MEDIA.desktopVideoSrc);
    expect(selectAtlasVideoSrc(390)).toBe(LOGIN_ATLAS_MEDIA.phoneVideoSrc);
  });

  it("assigns disjoint 3-clip reels to each of the 5 diagonal columns", () => {
    const seen = new Set<number>();
    const perCol: Set<number>[] = [];
    for (let col = 0; col < ATLAS_COLS; col++) {
      const set = new Set<number>();
      for (let row = 0; row < ATLAS_ROWS; row++) {
        const idx = splitColumnCellIndex(col, row);
        set.add(idx);
        seen.add(idx);
      }
      expect(set.size).toBe(ATLAS_ROWS);
      perCol.push(set);
    }
    expect(seen.size).toBe(ATLAS_TOTAL_CELLS);
    for (let a = 0; a < perCol.length; a++) {
      for (let b = a + 1; b < perCol.length; b++) {
        for (const id of perCol[a]) {
          expect(perCol[b].has(id)).toBe(false);
        }
      }
    }
  });

  it("slices inset atlas UV rects without crossing neighbor cell borders", () => {
    for (let i = 0; i < ATLAS_TOTAL_CELLS; i++) {
      const { u0, v0, uSpan, vSpan } = atlasCellUvRect(i);
      const col = i % ATLAS_COLS;
      const row = Math.floor(i / ATLAS_COLS);
      expect(u0).toBeGreaterThan(col / ATLAS_COLS);
      expect(u0 + uSpan).toBeLessThan((col + 1) / ATLAS_COLS);
      expect(v0).toBeGreaterThan((ATLAS_ROWS - 1 - row) / ATLAS_ROWS);
      expect(v0 + vSpan).toBeLessThan((ATLAS_ROWS - row) / ATLAS_ROWS);
      expect(uSpan).toBeCloseTo((1 - ATLAS_INSET_PAD * 2) / ATLAS_COLS);
      expect(vSpan).toBeCloseTo((1 - ATLAS_INSET_PAD * 2) / ATLAS_ROWS);
    }
  });

  it("maps flanking eye-level SteveWillDoIt replacement hooks cleanly", () => {
    expect(LOGIN_STEVE_MEDIA_HOOKS.map((h) => h.hookId)).toEqual(["steve-1", "steve-2"]);
    expect(LOGIN_STEVE_MEDIA_HOOKS.map((h) => h.atlasCellIndex)).toEqual([5, 9]);
  });
});
