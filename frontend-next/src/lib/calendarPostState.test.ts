import { describe, expect, it } from "vitest";
import type { ScheduledPost } from "./socials";
import { canRetry, isActivelyPublishing, needsClipReview, postState, summarizeDay } from "./calendarPostState";

const NOW = Date.parse("2026-12-15T12:00:00Z");

function post(overrides: Partial<ScheduledPost>): ScheduledPost {
  return {
    id: "p", title: "Clip", caption: "", platforms: ["youtube"], status: "scheduled",
    scheduled_at: "2026-12-15T12:00:00Z", clip_id: "clip", ...overrides,
  };
}

describe("calendar post state", () => {
  it("separates a queued upload from one waiting for YouTube to reset", () => {
    expect(postState(post({ status: "queued" }), NOW)).toBe("publishing");
    expect(postState(post({ status: "queued", scheduled_at: "2026-12-16T08:10:00Z" }), NOW)).toBe("waiting");
    expect(isActivelyPublishing(post({ status: "queued", scheduled_at: "2026-12-16T08:10:00Z" }), NOW)).toBe(false);
    expect(isActivelyPublishing(post({ status: "publishing" }), NOW)).toBe(true);
  });

  it("allows retries for failed and waiting posts but not ones that need the clip again", () => {
    expect(canRetry(post({ status: "failed" }), true, NOW)).toBe(true);
    expect(canRetry(post({ status: "queued", scheduled_at: "2026-12-16T08:10:00Z" }), true, NOW)).toBe(true);
    expect(canRetry(post({ status: "published" }), true, NOW)).toBe(false);
    const missing = post({ status: "failed", clip_id: null, error_message: "youtube: A video URL or clip file is required to publish." });
    expect(needsClipReview(missing, true)).toBe(true);
    expect(canRetry(missing, true, NOW)).toBe(false);
  });

  it("counts a day by what the creator needs to act on", () => {
    const counts = summarizeDay([
      post({ status: "failed" }), post({ status: "failed" }), post({ status: "published" }),
      post({ status: "queued", scheduled_at: "2026-12-16T08:10:00Z" }),
    ], NOW);
    expect(counts).toMatchObject({ failed: 2, published: 1, waiting: 1, scheduled: 0 });
  });
});
