import { describe, expect, it, vi } from "vitest";
import {
  JOB_RECONNECTING_STEP,
  MISSING_JOB_MESSAGE,
  UNAUTHORIZED_JOB_MESSAGE,
  classifyJobStatusFailure,
  elapsedSecondsFromStatus,
  freshJobView,
  hasLiveJobStatus,
  isActiveJobLimitError,
  isCheckingJob,
  isSettledCancelError,
  progressFromStatus,
  reopenedJobView,
  releaseInflight,
  resumedJobView,
  shareInflight,
} from "./jobRestore";
import { TaskStatusError } from "./task-status";

describe("reloaded job confirmation", () => {
  it("holds a linked job as unverified until the API answers", () => {
    expect(isCheckingJob("checking")).toBe(true);
    expect(isCheckingJob("live")).toBe(false);
    expect(hasLiveJobStatus("checking")).toBe(false);
    expect(hasLiveJobStatus("live")).toBe(true);
  });

  it("opens a restored link with no invented progress, clock or ETA", () => {
    const view = reopenedJobView();
    expect(view.phase).toBe("checking");
    expect(view.isGenerating).toBe(false);
    expect(view.resetNumbers).toBe(true);
    expect(view.progress).toBeNull();
    expect(view.elapsedSeconds).toBeNull();
    expect(view.estimatedTotalSeconds).toBeNull();
    expect(view.stepName).toBe(JOB_RECONNECTING_STEP);
  });

  it("lets a fresh submit own its clock and submit-time estimate", () => {
    const view = freshJobView(420);
    expect(view.phase).toBe("live");
    expect(view.isGenerating).toBe(true);
    expect(view.resetNumbers).toBe(true);
    expect(view.elapsedSeconds).toBe(0);
    expect(view.estimatedTotalSeconds).toBe(420);
    expect(view.stepName).toBeNull();
  });

  it("keeps the numbers of a task this page already polls", () => {
    const view = resumedJobView();
    expect(view.phase).toBe("live");
    expect(view.isGenerating).toBe(true);
    expect(view.resetNumbers).toBe(false);
    expect(view.progress).toBeNull();
    expect(view.elapsedSeconds).toBeNull();
    expect(view.estimatedTotalSeconds).toBeNull();
  });

  it("never carries a reopened job's numbers into a fresh submit", () => {
    expect(reopenedJobView().estimatedTotalSeconds).toBeNull();
    expect(freshJobView(90).progress).toBeGreaterThan(0);
  });
});

describe("server progress", () => {
  it("normalises fractions and percentages", () => {
    expect(progressFromStatus({ progress: 0.42 })).toBe(42);
    expect(progressFromStatus({ progress: 62 })).toBe(62);
    expect(progressFromStatus({ progress: 0 })).toBe(0);
  });

  it("never invents progress the server did not publish", () => {
    expect(progressFromStatus({ progress: null })).toBeNull();
    expect(progressFromStatus({ progress: undefined })).toBeNull();
    expect(progressFromStatus({ progress: Number.NaN })).toBeNull();
    expect(progressFromStatus({ progress: -5 })).toBeNull();
  });

  it("clamps overrun progress instead of showing a finished job", () => {
    expect(progressFromStatus({ progress: 140 })).toBe(100);
  });
});

describe("server elapsed time", () => {
  const now = Date.parse("2026-12-22T10:05:00Z");

  it("prefers the server clock over a timestamp from another timezone", () => {
    // started_at is written in server-local time; a naive parse can be hours off.
    expect(
      elapsedSecondsFromStatus({ time_elapsed_seconds: 480, started_at: "2026-12-22T05:05:00" }, now),
    ).toBe(480);
  });

  it("falls back to started_at only when the elapsed field is missing", () => {
    expect(
      elapsedSecondsFromStatus({ time_elapsed_seconds: null, started_at: "2026-12-22T10:04:00Z" }, now),
    ).toBe(60);
  });

  it("discards impossible timestamps rather than showing a bogus clock", () => {
    expect(
      elapsedSecondsFromStatus({ time_elapsed_seconds: null, started_at: "2026-12-23T10:05:00Z" }, now),
    ).toBeNull();
    expect(
      elapsedSecondsFromStatus({ time_elapsed_seconds: null, started_at: "2026-12-21T10:05:00Z" }, now),
    ).toBeNull();
    expect(elapsedSecondsFromStatus({ time_elapsed_seconds: null, started_at: "not-a-date" }, now)).toBeNull();
    expect(elapsedSecondsFromStatus({ time_elapsed_seconds: null, started_at: null }, now)).toBeNull();
  });

  it("ignores a negative elapsed value", () => {
    expect(elapsedSecondsFromStatus({ time_elapsed_seconds: -8, started_at: null }, now)).toBeNull();
  });
});

describe("status lookup failures", () => {
  it("keeps polling through transient faults", () => {
    expect(classifyJobStatusFailure(new TaskStatusError("unavailable", 503)).kind).toBe("retry");
    expect(classifyJobStatusFailure(new TaskStatusError("timeout", 408)).kind).toBe("retry");
    expect(classifyJobStatusFailure(new TypeError("Failed to fetch")).kind).toBe("retry");
  });

  it("reports an ownership 404 honestly instead of as a failed render", () => {
    const result = classifyJobStatusFailure(new TaskStatusError("Task not found", 404));
    expect(result.kind).toBe("missing");
    expect(result.message).toBe(MISSING_JOB_MESSAGE);
    expect(result.message).toMatch(/account/);
    expect(result.message).not.toMatch(/generation could not be completed/i);
  });

  it("asks for a fresh sign-in on 401 and 403", () => {
    expect(classifyJobStatusFailure(new TaskStatusError("nope", 401))).toMatchObject({
      kind: "unauthorized",
      message: UNAUTHORIZED_JOB_MESSAGE,
    });
    expect(classifyJobStatusFailure(new TaskStatusError("nope", 403)).kind).toBe("unauthorized");
  });

  it("still surfaces genuine client errors once", () => {
    const result = classifyJobStatusFailure(new TaskStatusError("bad request", 400));
    expect(result.kind).toBe("failed");
    expect(result.message).toBe("bad request");
  });
});

describe("already-running job on submit", () => {
  it("recognises the API's active-job limit so the dashboard can reattach", () => {
    expect(isActiveJobLimitError(new Error("Your plan's processing slots are in use."))).toBe(true);
    expect(isActiveJobLimitError(new Error("You already have an active processing task."))).toBe(true);
  });

  it("leaves unrelated submit failures alone", () => {
    expect(isActiveJobLimitError(new Error("Could not reach the API."))).toBe(false);
    expect(isActiveJobLimitError(undefined)).toBe(false);
  });
});

describe("stale cancel", () => {  it("treats a job that finished first as settled, not broken", () => {
    expect(isSettledCancelError(new Error("This video has already finished processing."))).toBe(true);
    expect(isSettledCancelError(new Error("This job is no longer running."))).toBe(true);
    expect(isSettledCancelError(new Error("Task not found"))).toBe(true);
  });

  it("keeps real cancel errors visible", () => {
    expect(isSettledCancelError(new Error("Could not reach the API."))).toBe(false);
    expect(isSettledCancelError(null)).toBe(false);
  });
});

describe("duplicate job submits", () => {
  it("shares one in-flight submit for the same intake", async () => {
    const inflight = new Map<string, Promise<string>>();
    const run = vi.fn(async () => "task-1");
    const [first, second] = await Promise.all([
      shareInflight(inflight, "url-a|2", run),
      shareInflight(inflight, "url-a|2", run),
    ]);
    expect(first).toBe("task-1");
    expect(second).toBe("task-1");
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("keeps different intakes separate", async () => {
    const inflight = new Map<string, Promise<string>>();
    const run = vi.fn(async (id: string) => id);
    await shareInflight(inflight, "url-a|2", () => run("a"));
    await shareInflight(inflight, "url-b|2", () => run("b"));
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("submits again after the previous intake is released", async () => {
    const inflight = new Map<string, Promise<string>>();
    const run = vi.fn(async () => "task-1");
    const first = shareInflight(inflight, "url-a|2", run);
    await first;
    releaseInflight(inflight, "url-a|2", first);
    await shareInflight(inflight, "url-a|2", run);
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("shares a rejection so a duplicate retry is not fired", async () => {
    const inflight = new Map<string, Promise<string>>();
    const run = vi.fn(async () => {
      throw new Error("active processing task");
    });
    const a = shareInflight(inflight, "url-a|2", run);
    const b = shareInflight(inflight, "url-a|2", run);
    await expect(a).rejects.toThrow("active processing task");
    await expect(b).rejects.toThrow("active processing task");
    expect(run).toHaveBeenCalledTimes(1);
  });
});
