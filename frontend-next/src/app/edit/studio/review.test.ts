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
