import { it, expect } from "vitest";
import { storyboard, revise, duration } from "./cut";
import { distance, histogram, metrics, review } from "./inspect";
import { vote, preference } from "./taste";
const shot = { start: 2, end: 12, zoom: 1, title: "", muted: false };
it("preserves source time, other scenes and audio when planning a montage", () => {
  const beats = [
    { at: 0, effect: "push", title: "Hello" },
    { at: 4, effect: "lens", title: "" },
  ];
  const next = storyboard([shot, shot], 1, beats);
  expect(next[0]).toBe(shot);
  expect(next[2].start).toBe(6);
  expect(duration(next)).toBe(20);
  for (const at of [-1, 0.1, 10, Infinity])
    expect(() =>
      storyboard([shot], 0, [beats[0], { ...beats[1], at }]),
    ).toThrow();
  expect(() => revise([shot], 0, { effect: "bad" as never })).toThrow();
});
it("detects visual changes and flags black and repeated frames", () => {
  const black = new Uint8ClampedArray(400),
    white = black.map(() => 255);
  expect(distance(histogram(black), histogram(white))).toBe(1);
  expect(metrics(white, black).difference).toBe(255);
  expect(
    review([0, 1, 2].map((time) => ({ ...metrics(black), time, image: "" }))),
  ).toHaveLength(3);
});
it("uses a reversible three-vote preference threshold", () => {
  const t = { note: "Use restraint", votes: {} };
  const learned = vote(vote(vote(t, "focus", 1), "focus", 1), "focus", 1);
  expect(preference(learned)).toContain("Focus pull");
  expect(preference(vote(learned, "focus", -1))).toBe(t.note);
  expect(t.votes).toEqual({});
});
