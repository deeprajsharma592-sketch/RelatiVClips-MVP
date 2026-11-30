import { describe, expect, it } from "vitest";
import { canRetryTaskStatus, TaskStatusError } from "./task-status";

describe("job status recovery", () => {
  it.each([408, 429, 500, 502, 503, 504])("reconnects after HTTP %i", (status) => {
    expect(canRetryTaskStatus(new TaskStatusError("unavailable", status))).toBe(true);
  });
  it.each([400, 401, 403, 404])("stops for HTTP %i", (status) => {
    expect(canRetryTaskStatus(new TaskStatusError("unavailable", status))).toBe(false);
  });
  it("reconnects after network failures and request timeouts", () => {
    expect(canRetryTaskStatus(new TypeError("Failed to fetch"))).toBe(true);
    expect(canRetryTaskStatus(new DOMException("Timed out", "TimeoutError"))).toBe(true);
  });
});
