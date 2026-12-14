import { expect, it } from "vitest";
import { estimateInitialGenerationSeconds, formatEstimatedDuration } from "./timeEstimate";

it("scales worst-case initial estimate with requested clip count", () => {
  const one = estimateInitialGenerationSeconds(1, true);
  const two = estimateInitialGenerationSeconds(2, true);
  const four = estimateInitialGenerationSeconds(4, true);
  expect(one).toBeLessThan(two);
  expect(two).toBeLessThan(four);
  expect(two).toBeGreaterThan(135);
});

it("formats durations cleanly", () => {
  expect(formatEstimatedDuration(45)).toBe("45s");
  expect(formatEstimatedDuration(120)).toBe("2m");
  expect(formatEstimatedDuration(195)).toBe("3m 15s");
});
