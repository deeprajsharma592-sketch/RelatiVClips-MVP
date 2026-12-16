import { apiPath } from "./apiBase";
import { fetchVaultProjects, getClipCloudUrl } from "./projectStorage";

export type SocialPlatform =
  | "youtube"
  | "instagram"
  | "tiktok"
  | "linkedin"
  | "facebook";

export type YouTubeUploadMode = "off" | "private" | "unlisted" | "public";

export interface ConnectedAccount {
  youtube_auto_upload?: YouTubeUploadMode;
  id: string;
  platform: SocialPlatform;
  platform_account_id?: string | null;
  name: string;
  handle: string;
  followers: string;
  avatar_url?: string | null;
  status: "connected";
  auto_publish: boolean;
  has_oauth: boolean;
  has_api_key: boolean;
  can_publish: boolean;
  connected_at?: string | null;
}

export interface AccountsResponse {
  success: boolean;
  accounts: ConnectedAccount[];
  total_connected: number;
  oauth_available: {
    youtube: boolean;
    instagram: boolean;
    tiktok: boolean;
    linkedin: boolean;
    facebook: boolean;
  };
}

export interface ScheduledPost {
  id: string;
  clip_id?: string | null;
  video_url?: string | null;
  title: string;
  caption: string;
  hashtags?: string | null;
  platforms: SocialPlatform[];
  scheduled_at: string;
  timezone_name?: string | null;
  privacy_status?: "public" | "unlisted" | "private";
  status: "scheduled" | "queued" | "publishing" | "partial" | "published" | "failed" | "cancelled";
  publish_results?: Record<string, { status: string; post_url?: string; error?: string }>;
  error_message?: string | null;
  published_at?: string | null;
  created_at?: string | null;
}

export interface AnalyticsVideoItem {
  id: string;
  platform: SocialPlatform;
  title: string;
  description?: string | null;
  duration_seconds?: number | null;
  visibility?: "public" | "private" | "unlisted" | string | null;
  published_at?: string | null;
  thumbnail_url?: string | null;
  views: number | null;
  likes: number;
  comments: number;
  url?: string | null;
}

export interface AnalyticsResponse {
  connected: boolean;
  accounts: ConnectedAccount[];
  summary: {
    views: number | null;
    watch_time_minutes?: number | null;
    avg_retention_pct?: number | null;
    published_count: number;
    youtube_channel_views?: number | null;
    subscribers: number;
    likes: number;
    comments: number;
  } | null;
  daily: Array<{
    date: string;
    views: number;
    watch_time_minutes?: number;
  }>;
  videos: AnalyticsVideoItem[];
  youtube_pages?: Record<string, string>;
  notes: string[];
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : detail?.message || data?.error || `Request failed (HTTP ${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export type YouTubeVisibility = "private" | "unlisted" | "public";

export interface YouTubeApproval {
  success: boolean;
  approval_token: string;
  approval_id: string;
  expires_in_seconds: number;
  expires_at: string;
  clip_id: string;
  title: string;
  description: string;
  privacy_status: YouTubeVisibility;
  channel: { id: string; name: string; handle: string };
}

// Every YouTube upload needs this two-step flow: the creator confirms one
// clip, RelatiV records what was approved, then queues exactly that upload.
export async function createYouTubeApproval(payload: {
  clip_id: string;
  title: string;
  description: string;
  privacy_status: YouTubeVisibility;
}): Promise<YouTubeApproval> {
  const res = await fetch(apiPath("/api/v1/socials/youtube/approvals"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<YouTubeApproval>(res);
}

export async function publishYouTubeClip(approvalToken: string): Promise<{ success: boolean; post: ScheduledPost }> {
  const res = await fetch(apiPath("/api/v1/socials/youtube/publish"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approval_token: approvalToken }),
  });
  return parseJsonOrThrow(res);
}

export async function fetchSocialAccounts(): Promise<AccountsResponse> {
  const res = await fetch(apiPath("/api/v1/socials/accounts"), {
    credentials: "include",
  });
  return parseJsonOrThrow<AccountsResponse>(res);
}

export async function startSocialOAuth(platform: SocialPlatform): Promise<{ auth_url: string }> {
  const res = await fetch(apiPath(`/api/v1/socials/oauth/${platform}/start`), {
    credentials: "include",
  });
  return parseJsonOrThrow<{ auth_url: string }>(res);
}

export async function connectSocialAccount(payload: {
  platform: SocialPlatform;
  channel_id?: string;
  api_key?: string;
  access_token?: string;
  refresh_token?: string;
  auto_publish?: boolean;
}): Promise<{ success: boolean; account: ConnectedAccount; message: string }> {
  const res = await fetch(apiPath("/api/v1/socials/accounts/connect"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(res);
}

export async function updateSocialAccount(
  accountId: string,
  payload: {
    youtube_auto_upload?: YouTubeUploadMode;
    expected_channel_id?: string;
    auto_publish?: boolean;
    api_key?: string;
    access_token?: string;
  }
): Promise<{ success: boolean; account: ConnectedAccount }> {
  const res = await fetch(apiPath(`/api/v1/socials/accounts/${encodeURIComponent(accountId)}`), {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(res);
}

export async function refreshSocialAccount(
  accountId: string
): Promise<{ success: boolean; account: ConnectedAccount }> {
  const res = await fetch(
    apiPath(`/api/v1/socials/accounts/${encodeURIComponent(accountId)}/refresh`),
    {
      method: "POST",
      credentials: "include",
    }
  );
  return parseJsonOrThrow(res);
}

export async function disconnectSocialAccount(accountId: string): Promise<void> {
  const res = await fetch(apiPath(`/api/v1/socials/accounts/${encodeURIComponent(accountId)}`), {
    method: "DELETE",
    credentials: "include",
  });
  await parseJsonOrThrow(res);
}

export async function fetchScheduledPosts(): Promise<{ success: boolean; resolves_clip_ids?: boolean; posts: ScheduledPost[] }> {
  const res = await fetch(apiPath("/api/v1/socials/schedule"), {
    credentials: "include",
  });
  return parseJsonOrThrow(res);
}

// Older uploaders read only video_url. A temporary URL is suitable for an
// immediate upload, never a future schedule. Local clips still use their ID.
export async function immediateClipUrl(clipId: string, cachedUrl?: string): Promise<string | undefined> {
  const vault = await fetchVaultProjects();
  const fresh = vault?.flatMap(project => project.clips).find(clip => clip.clip_id === clipId);
  const url = getClipCloudUrl(fresh) || cachedUrl;
  return url?.startsWith("https://") && url.length <= 1000 ? url : undefined;
}

export async function createScheduledPost(payload: {
  clip_id?: string;
  video_url?: string;
  title: string;
  caption: string;
  hashtags?: string;
  platforms: SocialPlatform[];
  scheduled_at?: string;
  timezone_name?: string;
  privacy_status?: "public" | "unlisted" | "private";
  publish_now?: boolean;
}): Promise<{ success: boolean; post: ScheduledPost }> {
  const res = await fetch(apiPath("/api/v1/socials/schedule"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(res);
}

export async function updateScheduledPost(
  postId: string,
  payload: {
    title?: string;
    caption?: string;
    hashtags?: string;
    platforms?: SocialPlatform[];
    scheduled_at?: string;
    status?: string;
  }
): Promise<{ success: boolean; post: ScheduledPost }> {
  const res = await fetch(apiPath(`/api/v1/socials/schedule/${encodeURIComponent(postId)}`), {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(res);
}

export async function publishScheduledPostNow(
  postId: string
): Promise<{ success: boolean; post: ScheduledPost }> {
  const res = await fetch(
    apiPath(`/api/v1/socials/schedule/${encodeURIComponent(postId)}/publish`),
    {
      method: "POST",
      credentials: "include",
    }
  );
  return parseJsonOrThrow(res);
}

export async function deleteScheduledPost(postId: string): Promise<void> {
  const res = await fetch(apiPath(`/api/v1/socials/schedule/${encodeURIComponent(postId)}`), {
    method: "DELETE",
    credentials: "include",
  });
  await parseJsonOrThrow(res);
}

export async function fetchOlderYoutubeUploads(accountId: string, pageToken: string) {
  const query = new URLSearchParams({ account_id: accountId, page_token: pageToken });
  const res = await fetch(apiPath(`/api/v1/socials/analytics/youtube/uploads?${query}`), {
    credentials: "include",
  });
  return parseJsonOrThrow<{ videos: AnalyticsVideoItem[]; next_page: string | null }>(res);
}

export async function fetchSocialAnalytics(
  days: number = 7,
  platform: string = "all",
  force: boolean = false
): Promise<AnalyticsResponse> {
  const res = await fetch(
    apiPath(
      `/api/v1/socials/analytics?days=${days}&platform=${encodeURIComponent(platform)}${force ? "&force=1" : ""}`
    ),
    { credentials: "include" }
  );
  return parseJsonOrThrow<AnalyticsResponse>(res);
}

export async function generateClipSocialCopy(
  clipId: string,
  options?: { force?: boolean; title?: string; caption?: string }
): Promise<{
  success: boolean;
  clip_id: string;
  description: string;
  hashtags: string;
  viral_title?: string;
}> {
  const res = await fetch(
    apiPath(`/api/v1/socials/clips/${encodeURIComponent(clipId)}/social-copy`),
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        force: Boolean(options?.force),
        ...(options?.title ? { title: options.title } : {}),
        ...(options?.caption ? { caption: options.caption } : {}),
      }),
    }
  );
  return parseJsonOrThrow(res);
}
