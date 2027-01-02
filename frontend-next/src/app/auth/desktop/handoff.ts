import { apiPath } from "@/lib/apiBase";
import { authPageHref } from "@/lib/auth-destination";

export type DesktopMode = "profile" | "sync";
export type DesktopRequest = { port: string; state: string; mode?: DesktopMode };
export type Profile = { id: string; name: string; email: string };

const PLATFORMS = new Set(["youtube", "instagram", "tiktok", "linkedin", "facebook"]);
const POST_STATUSES = new Set([
  "scheduled",
  "queued",
  "publishing",
  "partial",
  "published",
  "failed",
  "cancelled",
]);
const MAX_SNAPSHOT_BYTES = 180 * 1024;

export interface DesktopAnalyticsSummary {
  views: number | null;
  watch_time_minutes: number | null;
  avg_retention_pct: number | null;
  published_count: number;
  subscribers: number;
  likes: number;
  comments: number;
}

export interface DesktopSnapshot {
  version: 1;
  synced_at: string;
  analytics: {
    connected: boolean;
    accounts: Array<{ platform: string }>;
    summary: DesktopAnalyticsSummary | null;
    daily: Array<{ date: string; views: number; watch_time_minutes: number | null }>;
    videos: Array<{
      id: string;
      platform: string;
      title: string;
      published_at: string | null;
      views: number | null;
      likes: number;
      comments: number;
    }>;
    notes: string[];
  } | null;
  jobs: Array<{
    task_id: string;
    status: string;
    queue_position: number | null;
    progress: number;
    source_name: string;
    clips_requested: number | null;
    time_estimate_seconds: number | null;
    created_at: string | null;
  }> | null;
  accounts: Array<{
    id: string;
    platform: string;
    name: string;
    handle: string;
    followers: string;
    auto_publish: boolean;
    has_oauth: boolean;
    can_publish: boolean;
    connected_at: string | null;
  }> | null;
  oauth_available: Record<string, boolean> | null;
  schedule: Array<{
    id: string;
    clip_id: string | null;
    title: string;
    caption: string;
    hashtags: string | null;
    platforms: string[];
    scheduled_at: string;
    timezone_name: string | null;
    privacy_status: string | null;
    status: string;
    error_message: string | null;
    published_at: string | null;
  }> | null;
  vault: Array<{
    id: string;
    task_id: string;
    title: string;
    status: string;
    task_status: string;
    progress: number;
    created_at: string | null;
    clip_count: number;
    clips: Array<{
      clip_id: string;
      viral_title: string;
      duration_s: number | null;
      story_score: number | null;
      file_size_mb: number;
      created_at: string | null;
    }>;
  }> | null;
}

function cleanText(value: unknown, max: number): string {
  if (typeof value !== "string") return "";
  return value.replace(/[\x00-\x1f\x7f\ufffd]/g, " ").trim().slice(0, max);
}

function optText(value: unknown, max: number): string | null {
  const s = cleanText(value, max);
  return s ? s : null;
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function intOrZero(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.max(0, Math.round(value)) : 0;
}

export function parseRequest({ port, state, mode }: Record<string, unknown>): DesktopRequest | null {
  if (
    typeof port !== "string" ||
    !/^[1-9]\d{3,4}$/.test(port) ||
    Number(port) < 1024 ||
    Number(port) > 65535 ||
    typeof state !== "string" ||
    !/^[A-Za-z0-9_-]{43}$/.test(state)
  ) {
    return null;
  }
  if (mode === undefined) return { port, state };
  if (mode === "sync") return { port, state, mode: "sync" };
  return null;
}

export function loginUrl({ port, state, mode }: DesktopRequest) {
  const params = new URLSearchParams({ port, state });
  if (mode === "sync") params.set("mode", "sync");
  return authPageHref("/login", `/auth/desktop?${params.toString()}`);
}

export async function loadProfile(signal: AbortSignal): Promise<Profile | null> {
  const response = await fetch(apiPath("/api/v1/auth/me"), {
    credentials: "include",
    cache: "no-store",
    redirect: "error",
    referrerPolicy: "origin",
    signal,
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("Profile unavailable");
  const { id, name, email } = (await response.json()).user;
  if (![id, name, email].every((value) => typeof value === "string" && value.trim())) {
    throw new Error("Incomplete profile");
  }
  return { id, name, email };
}

async function fetchJson(path: string, signal: AbortSignal): Promise<Record<string, unknown> | null> {
  try {
    const response = await fetch(apiPath(path), {
      credentials: "include",
      cache: "no-store",
      redirect: "error",
      referrerPolicy: "origin",
      signal,
    });
    if (!response.ok) return null;
    const data = await response.json();
    return data && typeof data === "object" ? (data as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function sanitizeAnalytics(raw: Record<string, unknown> | null): DesktopSnapshot["analytics"] {
  if (!raw) return null;
  const rawAccounts = Array.isArray(raw.accounts) ? raw.accounts : [];
  const rawDaily = Array.isArray(raw.daily) ? raw.daily : [];
  const rawVideos = Array.isArray(raw.videos) ? raw.videos : [];
  const rawNotes = Array.isArray(raw.notes) ? raw.notes : [];
  const s = raw.summary && typeof raw.summary === "object" ? (raw.summary as Record<string, unknown>) : null;
  return {
    connected: raw.connected === true,
    accounts: rawAccounts
      .map((a) => (a && typeof a === "object" ? cleanText((a as Record<string, unknown>).platform, 24).toLowerCase() : ""))
      .filter((p) => PLATFORMS.has(p))
      .map((platform) => ({ platform })),
    summary: s
      ? {
          views: num(s.views),
          watch_time_minutes: num(s.watch_time_minutes),
          avg_retention_pct: num(s.avg_retention_pct),
          published_count: intOrZero(s.published_count),
          subscribers: intOrZero(s.subscribers),
          likes: intOrZero(s.likes),
          comments: intOrZero(s.comments),
        }
      : null,
    daily: rawDaily
      .slice(-90)
      .map((d) => {
        if (!d || typeof d !== "object") return null;
        const row = d as Record<string, unknown>;
        const date = cleanText(row.date, 16);
        if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
        const views = num(row.views);
        if (views === null) return null;
        return { date, views, watch_time_minutes: num(row.watch_time_minutes) };
      })
      .filter((d): d is NonNullable<typeof d> => d !== null),
    videos: rawVideos
      .slice(0, 25)
      .map((v) => {
        if (!v || typeof v !== "object") return null;
        const row = v as Record<string, unknown>;
        const platform = cleanText(row.platform, 24).toLowerCase();
        if (!PLATFORMS.has(platform)) return null;
        return {
          id: cleanText(row.id, 80),
          platform,
          title: cleanText(row.title, 180) || "Untitled upload",
          published_at: optText(row.published_at, 40),
          views: num(row.views),
          likes: intOrZero(row.likes),
          comments: intOrZero(row.comments),
        };
      })
      .filter((v): v is NonNullable<typeof v> => v !== null),
    notes: rawNotes.slice(0, 6).map((n) => cleanText(n, 200)).filter(Boolean),
  };
}

export function sanitizeJobs(raw: Record<string, unknown> | null): DesktopSnapshot["jobs"] {
  if (!raw || !Array.isArray(raw.tasks)) return null;
  return raw.tasks
    .slice(0, 25)
    .map((t) => {
      if (!t || typeof t !== "object") return null;
      const row = t as Record<string, unknown>;
      const task_id = cleanText(row.task_id, 80);
      if (!task_id) return null;
      const progress = Math.max(0, Math.min(100, Math.round(num(row.progress) ?? 0)));
      return {
        task_id,
        status: cleanText(row.status, 32) || "queued",
        queue_position: num(row.queue_position),
        progress,
        source_name: cleanText(row.source_name, 160) || "Processing job",
        clips_requested: num(row.clips_requested),
        time_estimate_seconds: num(row.time_estimate_seconds),
        created_at: optText(row.created_at, 40),
      };
    })
    .filter((t): t is NonNullable<typeof t> => t !== null);
}

export function sanitizeAccounts(
  raw: Record<string, unknown> | null,
): Pick<DesktopSnapshot, "accounts" | "oauth_available"> {
  if (!raw || !Array.isArray(raw.accounts)) return { accounts: null, oauth_available: null };
  const accounts = raw.accounts
    .slice(0, 20)
    .map((a) => {
      if (!a || typeof a !== "object") return null;
      const row = a as Record<string, unknown>;
      const platform = cleanText(row.platform, 24).toLowerCase();
      const id = cleanText(row.id, 80);
      if (!PLATFORMS.has(platform) || !id) return null;
      return {
        id,
        platform,
        name: cleanText(row.name, 120) || platform,
        handle: cleanText(row.handle, 120),
        followers: cleanText(row.followers, 32),
        auto_publish: row.auto_publish === true,
        has_oauth: row.has_oauth === true,
        can_publish: row.can_publish === true,
        connected_at: optText(row.connected_at, 40),
      };
    })
    .filter((a): a is NonNullable<typeof a> => a !== null);
  const avail: Record<string, boolean> = {};
  if (raw.oauth_available && typeof raw.oauth_available === "object") {
    for (const plat of PLATFORMS) {
      avail[plat] = (raw.oauth_available as Record<string, unknown>)[plat] === true;
    }
  }
  return { accounts, oauth_available: Object.keys(avail).length ? avail : null };
}

export function sanitizeSchedule(raw: Record<string, unknown> | null): DesktopSnapshot["schedule"] {
  if (!raw || !Array.isArray(raw.posts)) return null;
  return raw.posts
    .slice(0, 60)
    .map((p) => {
      if (!p || typeof p !== "object") return null;
      const row = p as Record<string, unknown>;
      const id = cleanText(row.id, 80);
      const scheduled_at = cleanText(row.scheduled_at, 40);
      if (!id || !scheduled_at) return null;
      const platforms = (Array.isArray(row.platforms) ? row.platforms : [])
        .map((x) => cleanText(x, 24).toLowerCase())
        .filter((x) => PLATFORMS.has(x));
      const status = cleanText(row.status, 24).toLowerCase();
      const privacy = cleanText(row.privacy_status, 16).toLowerCase();
      return {
        id,
        clip_id: optText(row.clip_id, 80),
        title: cleanText(row.title, 160) || "Scheduled post",
        caption: cleanText(row.caption, 280),
        hashtags: optText(row.hashtags, 160),
        platforms: Array.from(new Set(platforms)),
        scheduled_at,
        timezone_name: optText(row.timezone_name, 64),
        privacy_status: ["public", "unlisted", "private"].includes(privacy) ? privacy : null,
        status: POST_STATUSES.has(status) ? status : "scheduled",
        error_message: optText(row.error_message, 180),
        published_at: optText(row.published_at, 40),
      };
    })
    .filter((p): p is NonNullable<typeof p> => p !== null);
}

export function sanitizeVault(raw: Record<string, unknown> | null): DesktopSnapshot["vault"] {
  if (!raw || !Array.isArray(raw.projects)) return null;
  return raw.projects
    .slice(0, 25)
    .map((p) => {
      if (!p || typeof p !== "object") return null;
      const row = p as Record<string, unknown>;
      const task_id = cleanText(row.task_id, 80);
      const id = cleanText(row.id, 96) || (task_id ? `task-${task_id}` : "");
      if (!id || !task_id) return null;
      const rawClips = Array.isArray(row.clips) ? row.clips : [];
      const clips = rawClips
        .slice(0, 10)
        .map((c) => {
          if (!c || typeof c !== "object") return null;
          const item = c as Record<string, unknown>;
          const clip_id = cleanText(item.clip_id, 80);
          if (!clip_id) return null;
          return {
            clip_id,
            viral_title: cleanText(item.viral_title, 160) || "Untitled clip",
            duration_s: num(item.duration_s),
            story_score: num(item.story_score),
            file_size_mb: num(item.file_size_mb) ?? 0,
            created_at: optText(item.created_at, 40),
          };
        })
        .filter((c): c is NonNullable<typeof c> => c !== null);
      return {
        id,
        task_id,
        title: cleanText(row.title, 180) || "Project",
        status: cleanText(row.status, 24) || "ready",
        task_status: cleanText(row.task_status, 24) || "complete",
        progress: Math.max(0, Math.min(100, Math.round(num(row.progress) ?? 0))),
        created_at: optText(row.created_at, 40),
        clip_count: rawClips.length,
        clips,
      };
    })
    .filter((p): p is NonNullable<typeof p> => p !== null);
}

export function serializeSnapshot(snapshot: DesktopSnapshot): string {
  const copy: DesktopSnapshot = structuredClone(snapshot);
  let json = JSON.stringify(copy);
  const enc = new TextEncoder();
  while (enc.encode(json).length > MAX_SNAPSHOT_BYTES) {
    if (copy.vault && copy.vault.length > 0) {
      copy.vault.pop();
    } else if (copy.schedule && copy.schedule.length > 10) {
      copy.schedule.pop();
    } else if (copy.analytics && copy.analytics.videos.length > 5) {
      copy.analytics.videos.pop();
    } else if (copy.analytics && copy.analytics.daily.length > 7) {
      copy.analytics.daily.shift();
    } else {
      break;
    }
    json = JSON.stringify(copy);
  }
  return json;
}

export async function loadSyncSnapshot(signal: AbortSignal): Promise<DesktopSnapshot> {
  const [analyticsRaw, jobsRaw, accountsRaw, scheduleRaw, vaultRaw] = await Promise.all([
    fetchJson("/api/v1/socials/analytics?days=7&platform=all", signal),
    fetchJson("/api/v1/process/active", signal),
    fetchJson("/api/v1/socials/accounts", signal),
    fetchJson("/api/v1/socials/schedule", signal),
    fetchJson("/api/v1/vault?limit=25", signal),
  ]);
  const { accounts, oauth_available } = sanitizeAccounts(accountsRaw);
  return {
    version: 1,
    synced_at: new Date().toISOString(),
    analytics: sanitizeAnalytics(analyticsRaw),
    jobs: sanitizeJobs(jobsRaw),
    accounts,
    oauth_available,
    schedule: sanitizeSchedule(scheduleRaw),
    vault: sanitizeVault(vaultRaw),
  };
}
