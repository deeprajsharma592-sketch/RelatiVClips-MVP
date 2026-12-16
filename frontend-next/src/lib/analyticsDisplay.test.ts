import { expect, it } from "vitest";
import { analyticsDisplay } from "./analyticsDisplay";
import type { AnalyticsResponse } from "./socials";

const now = new Date("2026-12-15T18:00:00Z");
const data: AnalyticsResponse = {
  accounts: [], connected: true, summary: null, notes: [],
  daily: [{ date: "2026-12-12", views: 0 }],
  videos: [133, 123, 67, 9].map((views, i) => ({
    id: String(i), title: String(i), platform: "youtube", views, likes: 0, comments: 0,
    published_at: i === 3 ? "2026-09-18T10:00:00Z" : now.toISOString(),
  })),
};

it("shows current uploads separately while YouTube daily reporting lags", () => {
  const display = analyticsDisplay(data, 7, "all", now);
  expect(display.useUploads).toBe(true);
  expect(display.value).toBe(323);
  expect(display.items).toHaveLength(3);
});

it("never adds lifetime upload views to daily channel counts", () => {
  const display = analyticsDisplay({ ...data, daily: [
    {date: "2026-12-08", views: 999}, {date: "2026-12-09", views: 20},
  ] }, 7, "youtube", now);
  expect(display.useUploads).toBe(false);
  expect(display.value).toBe(20);
});

it("distinguishes missing data from a reported zero", () => {
  expect(analyticsDisplay(null, 7, "all", now).value).toBeNull();
  expect(analyticsDisplay({...data, videos: []}, 7, "all", now).value).toBe(0);
});

it("lists older YouTube uploads without adding their lifetime views to the period", () => {
  const display = analyticsDisplay(data, 7, "youtube", now);
  expect(display.listed).toHaveLength(4);
  expect(display.items).toHaveLength(3);
  expect(display.value).toBe(323);
});

it("includes uploads after the twentieth in the recent upload fallback", () => {
  const videos = Array.from({ length: 23 }, (_, i) => ({
    ...data.videos[0], id: String(i), views: i < 20 ? 1 : 1000,
  }));
  const display = analyticsDisplay({ ...data, videos }, 7, "all", now);
  expect(display.items).toHaveLength(23);
  expect(display.value).toBe(3020);
});
