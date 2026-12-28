import { expect, it } from "vitest";
import { revise, locate, tighten, duration } from "./cut";
const original = [{ start: 2, end: 8, title: "", muted: false, zoom: 1 }];
it("uses source coordinates for split, trim, jump and playback", () => {
  const split = revise(original, 0, { splitAt: 3 });
  const cut = revise(split, 1, { trimStart: 1, title: "B", muted: true });
  expect(duration(cut)).toBe(5);
  expect(locate(cut, 3)).toEqual({ i: 1, source: 6, offset: 3 });
  expect(cut[0]).toBe(split[0]);
  expect(original[0].end).toBe(8);
  expect(revise(cut, 0, { remove: true })).toEqual([cut[1]]);
});
it("prevents invalid edits and deletion of the only scene", () => {
  for (const change of [
    { trimEnd: 6 },
    { splitAt: 0.01 },
    { zoom: Infinity },
    { remove: true },
    { title: "x".repeat(81) },
    { trimStart: -1 },
  ])
    expect(() => revise(original, 0, change)).toThrow();
});
it("detects sustained silence with handles and preserves other shots", () => {
  const base = revise(original, 0, { splitAt: 3 });
  const data = new Float32Array(8000).fill(0.2);
  data.fill(0, 3000, 4000);
  const next = tighten(base, 0, data, 1000)!;
  expect(next[0].end).toBeCloseTo(3.15);
  expect(next[1].start).toBeCloseTo(3.85);
  expect(next[2]).toBe(base[1]);
  expect(tighten(base, 1, data, 1000)).toBeNull();
  expect(tighten(base, 0, data.fill(0), 1000)).toBeNull();
});
import { directCommand } from "./cut";
it("uses deterministic local changes only for exact instructions", () => {
  expect(directCommand("Split here", 1.25)).toEqual({ splitAt: 1.25 });
  expect(directCommand("Trim last 1.2 seconds", 0)).toEqual({ trimEnd: 1.2 });
  expect(directCommand("Zoom to 125%", 0)).toEqual({ zoom: 1.25 });
  expect(directCommand("Don't mute this", 0)).toBeNull();
});
