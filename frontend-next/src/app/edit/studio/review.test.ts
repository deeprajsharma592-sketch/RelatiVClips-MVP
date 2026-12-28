import { expect, it } from "vitest";
import { reviewText, timestamp } from "./review";
it("keeps timeline and source distinct and excludes private context", () => {
  const entry = {
    time: 59.99,
    source: 85.2,
    scene: 3,
    version: 4,
    preview: true,
    projectType: "tutorial",
    tier: "go",
    effect: "push",
    skill: "TH1",
    score: 2,
    category: "Pacing",
    note: "Hold longer",
    brief: "SECRET",
    name: "private.mp4",
    messages: ["SECRET"],
  };
  const text = reviewText([entry]);
  expect(text).toContain("v4 preview · Scene 3 · 1:00.0 (source 1:25.2)");
  expect(text).toContain("TH1 · tutorial · push · Selected Riv GO");
  expect(text).toContain("Pacing · 2/5 — Hold longer");
  expect(text).not.toMatch(/SECRET|private.mp4/);
  expect(timestamp(0)).toBe("0:00.0");
});

import { cleanReview, editorialMemory } from "./review";
const sample = {
  time: 4,
  source: 6,
  scene: 1,
  version: 2,
  preview: true,
  projectType: "general",
  tier: "go",
  effect: "rail",
  skill: "Faceless",
  score: 2,
  category: "Pacing",
  note: "Give the train more time",
};
it("learns only relevant creative feedback and respects corrections", () => {
  const rows = [
    { ...sample, score: 5, note: "This pace works" },
    sample,
    { ...sample, category: "Bug" },
    { ...sample, category: "Export" },
    { ...sample, skill: "TH1", effect: "push" },
    { ...sample, projectType: "interview", effect: "focus" },
  ];
  expect(editorialMemory(rows, "story", "Faceless")).toEqual([
    {
      area: "Pacing",
      effect: "rail",
      interpretation: "keep what worked",
      rating: 5,
      feedback: "This pace works",
    },
  ]);
  expect(editorialMemory([sample], "story", "TH3")).toEqual([]);
  expect(
    editorialMemory([sample], "general", "Faceless")[0].interpretation,
  ).toBe("correct the problem");
});
it("discards private fields and malformed reviews", () => {
  expect(
    cleanReview({ ...sample, owner_id: "spoof", script: "private" }),
  ).toEqual(sample);
  for (const bad of [
    { score: 0 },
    { note: " " },
    { time: NaN },
    { tier: "x" },
    { category: "test" },
    { skill: "other" },
  ])
    expect(cleanReview({ ...sample, ...bad })).toBeNull();
});
