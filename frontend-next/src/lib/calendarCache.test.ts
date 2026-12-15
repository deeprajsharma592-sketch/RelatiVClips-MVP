import { expect, it, vi } from "vitest";
import { createCalendarCache } from "./calendarCache";
import { fetchScheduledPosts, fetchSocialAccounts, fetchSocialAnalytics } from "./socials";

vi.mock("./socials", () => ({
  fetchScheduledPosts: vi.fn(),
  fetchSocialAccounts: vi.fn(),
  fetchSocialAnalytics: vi.fn(),
}));

const empty = { success: true, posts: [] };

it("shares pending requests and shows posts while accounts are still loading", async () => {
  vi.mocked(fetchSocialAccounts).mockReturnValueOnce(new Promise(() => {}));
  vi.mocked(fetchScheduledPosts).mockResolvedValueOnce(empty);
  vi.mocked(fetchSocialAnalytics).mockResolvedValueOnce({
    connected: true, accounts: [], summary: null, daily: [], videos: [], notes: [],
  });
  const cache = createCalendarCache();
  cache.preload();
  await cache.schedule.refresh();
  expect(fetchScheduledPosts).toHaveBeenCalledTimes(1);
  expect(fetchSocialAnalytics).toHaveBeenCalledWith(7, "all", false);
  expect(cache.schedule.read()).toBe(empty);
  expect(cache.accounts.read()).toBeUndefined();
  expect(cache.analytics.read(7, "all")?.connected).toBe(true);
  expect(createCalendarCache().schedule.read()).toBeUndefined();
});

it("keeps the last schedule after a failed refresh and allows retry", async () => {
  const cache = createCalendarCache();
  cache.schedule.replace(empty);
  vi.mocked(fetchScheduledPosts).mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ ...empty, resolves_clip_ids: true });
  await expect(cache.schedule.refresh()).rejects.toThrow("offline");
  expect(cache.schedule.read()).toBe(empty);
  await cache.schedule.refresh();
  expect(cache.schedule.read()?.resolves_clip_ids).toBe(true);
});

it("discards a read started before a successful edit", async () => {
  const cache = createCalendarCache();
  vi.mocked(fetchScheduledPosts).mockResolvedValueOnce(empty);
  const pending = cache.schedule.refresh();
  cache.updatePosts(() => []);
  const edited = cache.schedule.read();
  await pending;
  expect(cache.schedule.read()).toBe(edited);
});
