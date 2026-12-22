import { expect, it } from "vitest";
import { jobDelivery } from "./jobDelivery";

const job = { status: "complete", attempts: 1, clips_requested: 2 };
it("distinguishes completed processing from full delivery", () => {
  expect(jobDelivery({ ...job, clips_saved: 1 })).toEqual({ label: "partial", count: "1 of 2 saved" });
  expect(jobDelivery({ ...job, clips_saved: 0 }).label).toBe("no clips");
  expect(jobDelivery({ ...job, clips_saved: 2 }).label).toBe("complete");
});
it("preserves legacy and running states", () => {
  expect(jobDelivery(job).count).toBeNull();
  expect(jobDelivery({ ...job, status: "processing", attempts: 2, clips_saved: 1 }).label).toBe("retrying");
});
