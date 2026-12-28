import { expect, it } from "vitest";
import { directShots } from "./shots";
import { modes } from "./plan";
it("stages the explanation in narration order and preserves the entire duration", () => {
  const result = directShots(
    [
      "Traffic jams",
      "Trains move",
      "A cargo ship",
      "Gears rotate",
      "Connected paths",
    ].map((text, i) => ({ text, start: i * 2 })),
    "map_explainer",
    10,
  );
  expect(result.map((t) => t.kind)).toEqual([
    "corridor",
    "rail",
    "waterway",
    "mechanism",
    "network",
  ]);
  expect(result.at(-1)?.end).toBe(10);
  expect(directShots([{ text: "a ship", start: 0 }], "th1", 6)).toEqual([]);
});
it("avoids back-to-back repeats and splits long holds without inventing subjects", () => {
  for (const mode of Object.keys(modes) as (keyof typeof modes)[]) {
    const shots = directShots(
      [
        { text: "An idea", start: 0 },
        { text: "takes shape", start: 0.7 },
      ],
      mode,
      12,
    );
    expect(shots.length).toBe(4);
    for (const [i, t] of shots.entries()) {
      expect(t.end - t.start).toBeLessThanOrEqual(3.5);
      expect(t.start).toEqual(shots[i - 1]?.end ?? 0);
      expect(t.kind).not.toEqual(shots[i - 1]?.kind);
    }
  }
});
