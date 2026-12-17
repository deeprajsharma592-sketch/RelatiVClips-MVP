import { expect, it } from "vitest";
import { createJobDeadline, jobStartMillis, estimateInitialGenerationSeconds, formatEstimatedDuration } from "./timeEstimate";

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

it("holds a stalled stage deadline and accepts a new stage estimate", () => {
  const deadline = createJobDeadline();
  const status = { status: "processing", step_number: 8, time_elapsed_seconds: 120, time_estimate_seconds: 60 };
  expect(deadline(status)).toBe(180);
  expect(deadline({ ...status, time_elapsed_seconds: 200 })).toBe(180);
  expect(deadline({ ...status, step_number: 9, time_elapsed_seconds: 200 })).toBe(260);
  expect(deadline({ ...status, step_number: 9, time_elapsed_seconds: 220, time_estimate_seconds: 0 })).toBe(220);
  expect(createJobDeadline()({ ...status, time_elapsed_seconds: 300 })).toBe(360);
});

it("retains elapsed time after resuming and ticking", () => {
  const start = jobStartMillis(1000000, 480);
  expect((1001000 - start) / 1000).toBe(481);
});
