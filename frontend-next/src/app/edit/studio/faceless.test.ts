import { it, expect } from "vitest";
import { scriptCuts } from "./faceless";
import { duration } from "./cut";
const scene = { start: 12, end: 18, title: "", zoom: 1, muted: true };
const taste = { note: "", votes: {} };
const script = "[0] A train crosses\n[2] A ship sails\n[4] Along the road";
it("keeps trimmed source time and audio, and only replaces the selected scene", () => {
  const shots = scriptCuts([scene, scene], 1, script, [], taste, "general");
  expect(shots[0]).toBe(scene);
  expect(shots.slice(1).map((s) => [s.start, s.effect, s.muted])).toEqual([
    [12, "rail", true],
    [14, "waterway", true],
    [16, "corridor", true],
  ]);
  expect(duration(shots)).toBe(12);
  for (const bad of [
    "",
    "[1] Oops",
    "[0] Start\n[6] Too late",
    "[0] Start\nNo time",
  ])
    expect(() => scriptCuts([scene], 0, bad, [], taste, "general")).toThrow();
});
it("uses the current creator's visual review and honors a learning pause", () => {
  const rows = [
    {
      id: "1",
      review: {
        scene: 1,
        version: 1,
        source: 0,
        time: 0,
        preview: false,
        effect: "rail",
        projectType: "general",
        tier: "go",
        category: "Motion graphics",
        score: 1,
        skill: "Faceless",
        note: "Avoid the train graphic",
      },
    },
  ];
  expect(
    scriptCuts([scene], 0, script, rows, taste, "general")[0].effect,
  ).not.toBe("rail");
  expect(
    scriptCuts(
      [scene],
      0,
      script,
      rows,
      { ...taste, enabled: false },
      "general",
    )[0].effect,
  ).toBe("rail");
});
