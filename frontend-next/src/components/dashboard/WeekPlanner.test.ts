import { expect, it } from "vitest";
import { unposted, weekOf } from "./WeekPlanner";
import type { ScheduledPost } from "@/lib/socials";

it("uses seven local days across a year boundary", () => {
  const days = weekOf(new Date(2026, 11, 31, 20));
  expect(days.map((day) => day.getDate())).toEqual([27, 28, 29, 30, 31, 1, 2]);
  expect(days[6].getFullYear()).toBe(2027);
});
it("keeps unsent renders once, identifies planned posts and excludes successful uploads", () => {
  const clips = [
    "new",
    "failed",
    "cancelled",
    "planned",
    "partial",
    "sent",
    "url",
    "new",
  ].map((id) => ({ id, title: id, videoUrl: "https://example.org/" + id }));
  const posts = [
    { clip_id: "failed", status: "failed" },
    { clip_id: "cancelled", status: "cancelled" },
    { clip_id: "planned", status: "scheduled" },
    { clip_id: "partial", status: "partial" },
    { clip_id: "sent", status: "published" },
    { video_url: "https://example.org/url", status: "published" },
  ] as ScheduledPost[];
  expect(unposted(clips, posts).map((x) => [x.clip.id, x.planned])).toEqual([
    ["new", false],
    ["failed", false],
    ["cancelled", false],
    ["planned", true],
  ]);
});
