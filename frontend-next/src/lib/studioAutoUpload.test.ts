import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { armStudioUpload, browserMode, finishStudioUpload, setBrowserMode } from "./studioAutoUpload";
import type { ConnectedAccount } from "./socials";

const api = vi.hoisted(() => ({
  fetchSocialAccounts: vi.fn(), fetchScheduledPosts: vi.fn(), createScheduledPost: vi.fn(), generateClipSocialCopy: vi.fn(),
}));
vi.mock("./socials", () => api);
vi.mock("./projectStorage", () => ({
  fetchVaultProjects: async () => [{ taskId: "job", clips: [{ clip_id: "a" }, { clip_id: "b", description: "A short summary.", hashtags: "#Audio #Editing" }] }],
  getClipCloudUrl: (clip: { clip_id: string }) => "https://example.org/" + clip.clip_id,
}));
const account = { id: "link", platform_account_id: "UC1", platform: "youtube", can_publish: true } as ConnectedAccount;
const finish = () => finishStudioUpload("user", "job", ["a", "b"], vi.fn());

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    setItem: (k: string, v: string) => values.set(k, v),
    getItem: (k: string) => values.get(k) ?? null,
    removeItem: (k: string) => values.delete(k),
  });
  vi.stubGlobal("navigator", {});
  api.fetchSocialAccounts.mockResolvedValue({ accounts: [account] });
  api.fetchScheduledPosts.mockResolvedValue({ posts: [] });
  api.createScheduledPost.mockResolvedValue({ post: { status: "published" } });
  api.generateClipSocialCopy.mockResolvedValue({
    description: "Auto-generated description for clip a.",
    hashtags: "#Productivity #DailyHabits",
    viral_title: "Daily Habits That Compound",
  });
  setBrowserMode("user", account, "private");
});
afterEach(() => { vi.unstubAllGlobals(); vi.resetAllMocks(); });

it("only submits new tasks once, scoped to the correct owner and channel", async () => {
  expect(browserMode("other", account)).toBe("off");
  await finish();
  expect(api.createScheduledPost).not.toHaveBeenCalled();
  armStudioUpload("user", "job");
  await Promise.all([finish(), finish()]);
  expect(api.createScheduledPost).toHaveBeenCalledTimes(2);
  expect(api.createScheduledPost).toHaveBeenCalledWith(expect.objectContaining({
    platforms: ["youtube"], privacy_status: "private", clip_id: "a",
    video_url: "https://example.org/a", publish_now: true,
    title: "Daily Habits That Compound", caption: "Auto-generated description for clip a.", hashtags: "#Productivity #DailyHabits",
  }));
  expect(api.createScheduledPost).toHaveBeenCalledWith(expect.objectContaining({
    platforms: ["youtube"], privacy_status: "private", clip_id: "b",
    video_url: "https://example.org/b", publish_now: true, caption: "A short summary.", hashtags: "#Audio #Editing",
  }));
});

it.each([{ platform_account_id: "UC2" }, { youtube_auto_upload: "off" }, { can_publish: false }])(
  "stops when the account changes or native support arrives: %o", async change => {
    armStudioUpload("user", "job");
    api.fetchSocialAccounts.mockResolvedValue({ accounts: [{ ...account, ...change }] });
    await finish();
    expect(api.createScheduledPost).not.toHaveBeenCalled();
  },
);

it("respects a disabled preference even after re-enabling it", async () => {
  armStudioUpload("user", "job");
  setBrowserMode("user", account, "off");
  setBrowserMode("user", account, "public");
  await finish();
  expect(api.createScheduledPost).not.toHaveBeenCalled();
});

it("skips clips already on the calendar", async () => {
  armStudioUpload("user", "job");
  api.fetchScheduledPosts.mockResolvedValue({ posts: [{ clip_id: "a", platforms: ["youtube"], status: "published" }] });
  await finish();
  expect(api.createScheduledPost).toHaveBeenCalledTimes(1);
  expect(api.createScheduledPost).toHaveBeenCalledWith(expect.objectContaining({ clip_id: "b" }));
});
