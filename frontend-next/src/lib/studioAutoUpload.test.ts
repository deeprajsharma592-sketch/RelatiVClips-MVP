import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  armStudioUpload,
  browserMode,
  finishStudioUpload,
  setBrowserMode,
  type StudioYouTubeUploadCandidate,
} from "./studioAutoUpload";
import type { ConnectedAccount } from "./socials";

const api = vi.hoisted(() => ({
  reports: {} as Record<string, { hold: boolean; risk?: string; channel_id?: string; measured_seconds?: number; reported?: boolean }>,
  fetchSocialAccounts: vi.fn(),
  fetchScheduledPosts: vi.fn(),
  generateClipSocialCopy: vi.fn(),
}));
vi.mock("./socials", () => api);
vi.mock("./projectStorage", () => ({
  fetchVaultProjects: async () => [
    {
      taskId: "job",
      clips: [
        { clip_id: "a", copyright_check: api.reports.a },
        {
          clip_id: "b",
          duration_s: 30,
          copyright_check: api.reports.b,
          description: "A short summary.",
          hashtags: "#Audio #Editing",
        },
      ],
    },
  ],
  getClipCloudUrl: (clip: { clip_id: string }) => "https://example.org/" + clip.clip_id,
}));

const account = {
  id: "link",
  platform_account_id: "UC1",
  platform: "youtube",
  can_publish: true,
} as ConnectedAccount;

let prepared: StudioYouTubeUploadCandidate[] = [];
const finish = () =>
  finishStudioUpload("user", "job", ["a", "b"], vi.fn(), (items) => {
    prepared.push(...items);
  });

beforeEach(() => {
  api.reports = {};
  prepared = [];
  const values = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    setItem: (k: string, v: string) => values.set(k, v),
    getItem: (k: string) => values.get(k) ?? null,
    removeItem: (k: string) => values.delete(k),
  });
  vi.stubGlobal("navigator", {});
  api.fetchSocialAccounts.mockResolvedValue({ accounts: [account] });
  api.fetchScheduledPosts.mockResolvedValue({ posts: [] });
  api.generateClipSocialCopy.mockResolvedValue({
    description: "Auto-generated description for clip a.",
    hashtags: "#Productivity #DailyHabits",
    viral_title: "Daily Habits That Compound",
  });
  setBrowserMode("user", account, "private");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

it("only prepares newly armed tasks once, scoped to the correct owner and channel", async () => {
  expect(browserMode("other", account)).toBe("off");
  await finish();
  expect(prepared).toEqual([]);

  armStudioUpload("user", "job");
  await Promise.all([finish(), finish()]);

  expect(prepared).toHaveLength(2);
  expect(prepared[0]).toMatchObject({
    clipId: "a",
    visibility: "private",
    videoUrl: "https://example.org/a",
    title: "Daily Habits That Compound",
    description: "Auto-generated description for clip a.",
    hashtags: "#Productivity #DailyHabits",
  });
  expect(prepared[1]).toMatchObject({
    clipId: "b",
    visibility: "private",
    videoUrl: "https://example.org/b",
    description: "A short summary.",
    hashtags: "#Audio #Editing",
  });
});

it.each([
  { platform_account_id: "UC2" },
  { youtube_auto_upload: "off" },
  { can_publish: false },
])("stops when the channel changes or permissions are revoked: %o", async (change) => {
  armStudioUpload("user", "job");
  api.fetchSocialAccounts.mockResolvedValue({ accounts: [{ ...account, ...change }] });
  await finish();
  expect(prepared).toEqual([]);
});

it("holds clips when copyright check fails or requires manual review", async () => {
  api.reports.a = { hold: true, risk: "uncertain", channel_id: "UC1", measured_seconds: 30 };
  api.reports.b = { hold: false, risk: "lower", channel_id: "UC1", measured_seconds: 30 };
  armStudioUpload("user", "job", true);
  await finish();
  expect(prepared.map((c) => c.clipId)).toEqual(["b"]);
});
