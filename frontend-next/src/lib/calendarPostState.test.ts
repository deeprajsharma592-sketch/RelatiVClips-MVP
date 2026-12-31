import { describe, expect, it } from "vitest";
import type { ScheduledPost } from "./socials";
import { buildHeldCalendarItems, canRetry, isActivelyPublishing, needsClipReview, postState, summarizeDay } from "./calendarPostState";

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
    expect(canRetry(post({ status: "failed", platforms: ["instagram"] }), true, NOW)).toBe(true);
    expect(canRetry(post({ status: "queued", platforms: ["instagram"], scheduled_at: "2026-12-16T08:10:00Z" }), true, NOW)).toBe(true);
    expect(canRetry(post({ status: "published" }), true, NOW)).toBe(false);
    const missing = post({ status: "failed", clip_id: null, error_message: "youtube: A video URL or clip file is required to publish." });
    expect(needsClipReview(missing, true)).toBe(true);
    expect(canRetry(missing, true, NOW)).toBe(false);
    // YouTube retries need a new per-upload confirmation, not the generic retry.
    expect(canRetry(post({ status: "failed", platforms: ["youtube"] }), true, NOW)).toBe(false);
    expect(canRetry(post({ status: "failed", platforms: ["instagram"] }), true, NOW)).toBe(true);
  });

  it("counts a day by what the creator needs to act on", () => {
    const counts = summarizeDay([
      post({ status: "failed" }), post({ status: "failed" }), post({ status: "published" }),
      post({ status: "queued", scheduled_at: "2026-12-16T08:10:00Z" }),
    ], NOW);
    expect(counts).toMatchObject({ failed: 2, published: 1, waiting: 1, scheduled: 0 });
  });
});


describe("held copyright clips on calendar", () => {
  it("surfaces held vault clips not already on the calendar and flags held cancelled posts", () => {
    const heldCancelled = post({
      id: "c1", clip_id: "clip-cancelled", status: "cancelled",
      error_message: "Automatic upload held. Review this clip in Clip Vault.",
    });
    expect(postState(heldCancelled, NOW)).toBe("held");

    const items = buildHeldCalendarItems([
      {
        id: "clip-held", title: "Held Clip", createdAt: NOW,
        copyrightCheck: { risk: "uncertain", hold: true, shortened: true, reference_count: 0, measured_seconds: 58.5, reasons: ["Music detected."] },
      },
      {
        id: "clip-cancelled", title: "Already Shown", createdAt: NOW,
        copyrightCheck: { risk: "high", hold: true, shortened: false, reference_count: 0, measured_seconds: 30, reasons: ["Claimed."] },
      },
      {
        id: "clip-clean", title: "Clean Clip", createdAt: NOW,
        copyrightCheck: { risk: "lower", hold: false, shortened: false, reference_count: 0, measured_seconds: 62, reasons: ["Owned."] },
      },
    ], [heldCancelled]);

    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ id: "clip-held", reasons: ["Music detected."] });
  });
});

it("distinguishes the immediate private transfer from a confirmed YouTube release", () => {
  const slot = "2026-12-16T03:30:00Z";
  const queued = post({status:"queued", scheduled_at:slot, youtube_publish_at:slot});
  expect(postState(queued, NOW)).toBe("publishing");
  const accepted = post({...queued, status:"youtube_scheduled"});
  expect(postState(accepted, NOW)).toBe("scheduled");
  expect(canRetry(accepted, true, NOW)).toBe(false);
  expect(postState(accepted, Date.parse(slot))).toBe("youtube_check");
});
