import type { Clip } from "@/types";
import { extractYouTubeVideoId } from "./youtube";
import { apiPath } from "./apiBase";

export interface CloudClipFields {
  storage_url?: string | null;
  thumb_storage_url?: string | null;
  storage_key?: string | null;
}

export type VaultClip = Clip & CloudClipFields;

export interface StoredProject {
  id: string;
  title: string;
  createdAt: number;
  expiresAt: number; // 7-day local TTL (cloud-backed vault projects persist across restarts)
  status: "processing" | "ready" | "failed";
  progress?: number;
  taskId?: string;
  faceless?: boolean;
  folderTaskId?: string;
  sourceVideoId?: string;
  sourceThumbnailUrl?: string;
  clips: Clip[];
}

const LEGACY_STORAGE_KEY = "relativ_studio_projects_v2";
const STORAGE_KEY_PREFIX = "relativ_studio_projects_v3:";
const RETENTION_MS = 7 * 24 * 60 * 60 * 1000;

/** Raw shape of a clip read back from storage or the Vault API. */
type RawClip = Record<string, unknown>;

function normalizeOwnerId(ownerId?: string | null): string | null {
  const clean = typeof ownerId === "string" ? ownerId.trim() : "";
  return clean || null;
}

function storageKeyForOwner(ownerId?: string | null): string | null {
  const owner = normalizeOwnerId(ownerId);
  return owner ? `${STORAGE_KEY_PREFIX}${owner}` : null;
}

// The account the vault currently belongs to. A sync that started for another
// account must never merge its server clips into this one.
let verifiedVaultOwner: string | null = null;

/**
 * Declares which account owns the Clip Vault right now. Sign-out calls it with
 * `null`. `syncVaultProjects` then refuses to merge or persist a response that
 * comes back after the account changed, so one account's clips can never land
 * in another account's storage.
 */
export function setActiveVaultOwner(ownerId?: string | null): void {
  verifiedVaultOwner = normalizeOwnerId(ownerId);
}

export function purgeLegacyUnscopedProjects(): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem(LEGACY_STORAGE_KEY);
  } catch {}
}

function isHttpUrl(value: unknown): value is string {
  return typeof value === "string" && /^https?:\/\//i.test(value.trim());
}

export function getClipCloudUrl(clip?: Clip | null): string | undefined {
  if (!clip) return undefined;
  const vaultClip = clip as VaultClip;
  if (isHttpUrl(vaultClip.storage_url)) return vaultClip.storage_url.trim();
  if (isHttpUrl(clip.download_url)) return clip.download_url.trim();
  return undefined;
}

export function getClipCloudThumbnailUrl(clip?: Clip | null): string | undefined {
  if (!clip) return undefined;
  const vaultClip = clip as VaultClip;
  if (isHttpUrl(vaultClip.thumb_storage_url)) return vaultClip.thumb_storage_url.trim();
  if (isHttpUrl(clip.thumbnail_url)) return clip.thumbnail_url.trim();
  return undefined;
}

export function normalizeVaultClip(raw: RawClip): VaultClip {
  const storageUrl = typeof raw.storage_url === "string" && raw.storage_url.trim()
    ? raw.storage_url.trim()
    : undefined;
  const thumbStorageUrl = typeof raw.thumb_storage_url === "string" && raw.thumb_storage_url.trim()
    ? raw.thumb_storage_url.trim()
    : undefined;
  const storageKey = typeof raw.storage_key === "string" && raw.storage_key.trim()
    ? raw.storage_key.trim()
    : undefined;

  const downloadUrl = isHttpUrl(storageUrl)
    ? storageUrl
    : typeof raw.download_url === "string" && raw.download_url.trim()
    ? raw.download_url.trim()
    : raw.clip_id
    ? `/download/${String(raw.clip_id)}`
    : undefined;

  const thumbnailUrl = isHttpUrl(thumbStorageUrl)
    ? thumbStorageUrl
    : typeof raw.thumbnail_url === "string" && raw.thumbnail_url.trim()
    ? raw.thumbnail_url.trim()
    : raw.clip_id
    ? `/thumbnail/${String(raw.clip_id)}`
    : undefined;

  return {
    ...(raw as unknown as Clip),
    file_path: typeof raw.file_path === "string" ? raw.file_path : "",
    ...(storageUrl ? { storage_url: storageUrl } : {}),
    ...(thumbStorageUrl ? { thumb_storage_url: thumbStorageUrl } : {}),
    ...(storageKey ? { storage_key: storageKey } : {}),
    ...(downloadUrl ? { download_url: downloadUrl } : {}),
    ...(thumbnailUrl ? { thumbnail_url: thumbnailUrl } : {}),
  };
}

// Keep IDs in storage so metadata recovery can still look up the source.
export function formatProjectTitle(title?: string): string {
  const stored = normalizeProjectTitle(title);
  if (isUnresolvedTitle(stored) && /^youtube video/i.test(stored)) {
    return "YouTube video";
  }
  return stored.match(/^youtube video\s*:\s*"(.+)"$/i)?.[1] ?? stored;
}

function normalizeProjectTitle(title?: string): string {
  if (!title || !title.trim() || title === "My Clips Project") {
    return "Youtube Video";
  }
  const clean = title.trim();
  // If already in Youtube Video : "..." format
  if (/^Youtube Video\s*:\s*".*"/i.test(clean)) {
    return clean;
  }
  // Matches "YouTube video · <ID>" or "YouTube video - <ID>"
  const match = clean.match(/^YouTube video\s*[·•-]\s*([A-Za-z0-9_-]{11})$/i);
  if (match) {
    return `Youtube Video : "${match[1]}"`;
  }
  return clean;
}

export function getStoredProjects(ownerId?: string | null): StoredProject[] {
  if (typeof window === "undefined") return [];
  const storageKey = storageKeyForOwner(ownerId);
  if (!storageKey) return [];
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return [];
    const list = JSON.parse(raw);
    if (!Array.isArray(list)) return [];
    const now = Date.now();

    // Sanitize and normalize every project item
    const valid: StoredProject[] = list
      .filter((p): p is RawClip => Boolean(p && typeof p === "object"))
      .map((p) => {
        const id = typeof p.id === "string" && p.id.trim() ? p.id : `proj-${Math.random().toString(36).slice(2, 9)}`;
        const rawTitle = typeof p.title === "string" && p.title.trim() ? p.title : "Short Form Video";
        const title = normalizeProjectTitle(rawTitle);
        const createdAt = typeof p.createdAt === "number" && !isNaN(p.createdAt) ? p.createdAt : now;
        const expiresAt = typeof p.expiresAt === "number" && !isNaN(p.expiresAt) ? p.expiresAt : now + RETENTION_MS;
        const status: StoredProject["status"] =
          p.status === "ready" || p.status === "failed" ? p.status : "processing";
        const progress = typeof p.progress === "number" ? p.progress : 100;
        const clips = Array.isArray(p.clips)
          ? p.clips
              .filter((c: unknown): c is RawClip => Boolean(c && typeof c === "object"))
              .map((c) => normalizeVaultClip(c))
          : [];

        return {
          id,
          title,
          createdAt,
          expiresAt,
          status,
          progress,
          folderTaskId: typeof p.folderTaskId === "string" ? p.folderTaskId : undefined,
          sourceVideoId: typeof p.sourceVideoId === "string" ? p.sourceVideoId : undefined,
          faceless: p.faceless === true || undefined,
          taskId: typeof p.taskId === "string" ? p.taskId : undefined,
          sourceThumbnailUrl: typeof p.sourceThumbnailUrl === "string" ? p.sourceThumbnailUrl : undefined,
          clips,
        };
      })
      .filter(
        (p) =>
          (p.expiresAt > now || p.clips.some((c) => Boolean(getClipCloudUrl(c)))) &&
          (p.clips.length > 0 || (p.status === "processing" && now - p.createdAt < 30 * 60 * 1000)) &&
          !p.id.startsWith("proj-demo-")
      );

    const byTaskId = new Map<string, StoredProject>();
    const withoutTaskId: StoredProject[] = [];
    for (const project of valid) {
      if (!project.taskId) {
        withoutTaskId.push(project);
        continue;
      }
      const previous = byTaskId.get(project.taskId);
      if (!previous || project.clips.length > previous.clips.length ||
        (project.clips.length === previous.clips.length && project.createdAt > previous.createdAt)) {
        byTaskId.set(project.taskId, project);
      }
    }
    const unique = [...byTaskId.values(), ...withoutTaskId].sort((a, b) => b.createdAt - a.createdAt);
    if (unique.length !== list.length || valid.length !== list.length) {
      localStorage.setItem(storageKey, JSON.stringify(unique));
    }
    return unique;
  } catch (e) {
    console.warn("Could not read stored projects:", e);
    return [];
  }
}

export function saveProject(project: StoredProject, ownerId?: string | null): void {
  if (typeof window === "undefined" || !project) return;
  const storageKey = storageKeyForOwner(ownerId);
  if (!storageKey) return;
  try {
    const normalizedClips = Array.isArray(project.clips)
      ? project.clips.map((c) => normalizeVaultClip(c as unknown as RawClip))
      : [];
    const safeProject: StoredProject = {
      ...project,
      title: project.title || "Short Form Video",
      clips: normalizedClips,
      createdAt: project.createdAt || Date.now(),
      expiresAt: project.expiresAt || Date.now() + RETENTION_MS,
    };
    const existing = getStoredProjects(ownerId).filter((p) => p.id !== safeProject.id);
    existing.unshift(safeProject);
    localStorage.setItem(storageKey, JSON.stringify(existing));
  } catch {}
}

export function createNewProject(
  title: string,
  taskId?: string,
  folderTaskId?: string,
  ownerId?: string | null,
): StoredProject {
  const project = createPendingProject(title, taskId, folderTaskId);
  saveProject(project, ownerId);
  return project;
}

/**
 * A project for a job this page has not confirmed yet.
 *
 * A `?taskId=` link is only a claim until `/status` says the job belongs to this
 * account. Persisting it up front leaves a ghost "Uploaded Video · 0 clips ·
 * processing" card in the Clip Vault when the API answers 404/401, so the caller
 * keeps this object in memory and only calls `saveProject` once the API answers.
 */
export function createPendingProject(
  title: string,
  taskId?: string,
  folderTaskId?: string,
): StoredProject {
  const now = Date.now();
  return {
    id: "proj-" + Math.random().toString(36).substring(2, 9),
    title: title || "Short Form Video",
    createdAt: now,
    expiresAt: now + RETENTION_MS,
    status: "processing",
    progress: 10,
    taskId,
    folderTaskId,
    clips: [],
  };
}

export function updateProjectTaskId(id: string, taskId: string, ownerId?: string | null): void {
  if (typeof window === "undefined" || !id || !taskId) return;
  const project = getStoredProjects(ownerId).find((item) => item.id === id);
  if (project) saveProject({ ...project, taskId }, ownerId);
}

export function updateProjectSource(
  id: string,
  sourceName?: string | null,
  sourceThumbnailUrl?: string | null,
  sourceVideoId?: string | null,
  ownerId?: string | null,
): void {
  if (typeof window === "undefined" || !id) return;
  const project = getStoredProjects(ownerId).find((item) => item.id === id);
  if (!project) return;
  saveProject(
    {
      ...project,
      title: isUnresolvedTitle(sourceName ?? undefined) && !isUnresolvedTitle(project.title)
        ? project.title
        : sourceName?.trim() || project.title,
      sourceThumbnailUrl: sourceThumbnailUrl || project.sourceThumbnailUrl,
      sourceVideoId: sourceVideoId || project.sourceVideoId,
    },
    ownerId,
  );
}

export function updateProjectStatus(
  id: string,
  status: "processing" | "ready" | "failed",
  clips: Clip[] = [],
  progress = 100,
  ownerId?: string | null,
): void {
  if (typeof window === "undefined" || !id) return;
  try {
    const list = getStoredProjects(ownerId);
    const target = list.find((p) => p.id === id);
    if (target) {
      target.status = status;
      target.progress = progress;
      target.clips = Array.isArray(clips)
        ? clips.map((c) => normalizeVaultClip(c as unknown as RawClip))
        : [];
      saveProject(target, ownerId);
    }
  } catch {}
}

export function deleteProject(id: string, ownerId?: string | null): void {
  if (typeof window === "undefined" || !id) return;
  const storageKey = storageKeyForOwner(ownerId);
  if (!storageKey) return;
  try {
    const projects = getStoredProjects(ownerId);
    const taskId = projects.find(p => p.id === id)?.taskId;
    const list = projects.filter(p => p.id !== id && (!taskId || p.folderTaskId !== taskId));
    localStorage.setItem(storageKey, JSON.stringify(list));
  } catch {}
}

export function clearAllStoredProjects(ownerId?: string | null): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem(LEGACY_STORAGE_KEY);
    const scoped = storageKeyForOwner(ownerId);
    if (scoped) {
      localStorage.removeItem(scoped);
      return;
    }
    const keysToRemove: string[] = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key && key.startsWith(STORAGE_KEY_PREFIX)) {
        keysToRemove.push(key);
      }
    }
    for (const key of keysToRemove) {
      localStorage.removeItem(key);
    }
  } catch {}
}

export function getRemainingTimeFormatted(expiresAt: number): string {
  if (!expiresAt) return "4d";
  const diff = expiresAt - Date.now();
  if (diff <= 0) return "Expired";
  const days = Math.floor(diff / (24 * 60 * 60 * 1000));
  const hours = Math.floor((diff % (24 * 60 * 60 * 1000)) / (60 * 60 * 1000));
  if (days > 0) {
    return `${days}d ${hours}h`;
  }
  return `${Math.max(1, hours)}h`;
}

export async function resolveYouTubeVideoTitles(ownerId?: string | null): Promise<boolean> {
  if (typeof window === "undefined") return false;
  const storageKey = storageKeyForOwner(ownerId);
  if (!storageKey) return false;
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return false;
    const list = JSON.parse(raw);
    if (!Array.isArray(list)) return false;

    let updated = false;
    for (const proj of list) {
      if (!proj || typeof proj.title !== "string") continue;
      // If title is Youtube Video : "3CzfMXQs0rA" or YouTube video · 3CzfMXQs0rA (raw 11-char ID)
      const match =
        proj.title.match(/^Youtube Video\s*:\s*"([A-Za-z0-9_-]{11})"$/i) ||
        proj.title.match(/^YouTube video\s*[·•-]\s*([A-Za-z0-9_-]{11})$/i);
      if (match) {
        const videoId = match[1];
        try {
          const res = await fetch(`https://noembed.com/embed?url=https://www.youtube.com/watch?v=${videoId}`);
          if (res.ok) {
            const data = await res.json();
            if (data && data.title) {
              proj.title = `Youtube Video : "${data.title.trim()}"`;
              updated = true;
            }
          }
        } catch {}
      }
    }
    if (updated) {
      localStorage.setItem(storageKey, JSON.stringify(list));
    }
    return updated;
  } catch {
    return false;
  }
}

function isUnresolvedTitle(title?: string): boolean {
  if (!title || !title.trim()) return true;
  const trimmed = title.trim();
  if (
    /^youtube video$/i.test(trimmed) ||
    trimmed === "Short Form Video" ||
    trimmed === "Uploaded Video" ||
    trimmed === "My Clips Project"
  ) {
    return true;
  }
  return (
    /^Youtube Video\s*:\s*"[A-Za-z0-9_-]{11}"$/i.test(trimmed) ||
    /^YouTube video\s*[·•-]\s*[A-Za-z0-9_-]{11}$/i.test(trimmed)
  );
}

function mergeClipLists(localClips: Clip[], serverClips: Clip[]): Clip[] {
  const byId = new Map<string, VaultClip>();
  const extra: VaultClip[] = [];

  for (const clip of localClips) {
    const normalized = normalizeVaultClip(clip as unknown as Record<string, unknown>);
    if (normalized.clip_id) {
      byId.set(normalized.clip_id, normalized);
    } else {
      extra.push(normalized);
    }
  }

  const mergedOrder: VaultClip[] = [];
  const seenIds = new Set<string>();
  for (const clip of serverClips) {
    const serverNorm = normalizeVaultClip(clip as unknown as Record<string, unknown>);
    const cid = serverNorm.clip_id;
    const localNorm = cid ? byId.get(cid) : undefined;
    const combined = localNorm
      ? normalizeVaultClip({
          ...localNorm,
          ...serverNorm,
          storage_url: serverNorm.storage_url || localNorm.storage_url,
          thumb_storage_url: serverNorm.thumb_storage_url || localNorm.thumb_storage_url,
          storage_key: serverNorm.storage_key || localNorm.storage_key,
        })
      : serverNorm;
    if (cid) seenIds.add(cid);
    mergedOrder.push(combined);
  }

  for (const [cid, localNorm] of byId.entries()) {
    if (!seenIds.has(cid)) {
      mergedOrder.push(localNorm);
    }
  }

  return [...mergedOrder, ...extra];
}

function normalizeServerVaultProject(raw: unknown): StoredProject | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const taskId = typeof item.task_id === "string" && item.task_id.trim()
    ? item.task_id.trim()
    : undefined;
  const id = typeof item.id === "string" && item.id.trim()
    ? item.id.trim()
    : taskId
    ? `task-${taskId}`
    : `proj-${Math.random().toString(36).slice(2, 9)}`;
  const now = Date.now();
  const createdAt =
    typeof item.created_at_ms === "number" && !isNaN(item.created_at_ms)
      ? item.created_at_ms
      : typeof item.created_at === "string" && !isNaN(Date.parse(item.created_at))
      ? Date.parse(item.created_at)
      : now;
  const clips = Array.isArray(item.clips)
    ? item.clips
        .filter((c: unknown): c is Record<string, unknown> => Boolean(c && typeof c === "object"))
        .map((c) => normalizeVaultClip(c))
    : [];
  const status: StoredProject["status"] =
    item.status === "ready" || item.status === "failed" ? item.status : "processing";
  const hasCloudClips = clips.some((c) => Boolean(getClipCloudUrl(c)));
  const expiresAt = hasCloudClips
    ? Math.max(createdAt + RETENTION_MS, now + RETENTION_MS)
    : createdAt + RETENTION_MS;
  const firstClipThumb = clips.map((c) => getClipCloudThumbnailUrl(c)).find(Boolean);

  return {
    id,
    title: normalizeProjectTitle(typeof item.title === "string" ? item.title : undefined),
    createdAt,
    expiresAt,
    status,
    progress: typeof item.progress === "number" ? item.progress : status === "ready" ? 100 : 0,
    taskId,
    folderTaskId: typeof item.folder_task_id === "string" ? item.folder_task_id : undefined,
    sourceVideoId: typeof item.url === "string" ? extractYouTubeVideoId(item.url) ?? undefined : undefined,
    sourceThumbnailUrl:
      typeof item.source_thumbnail_url === "string" && item.source_thumbnail_url.trim()
        ? item.source_thumbnail_url.trim()
        : firstClipThumb,
    clips,
  };
}

// Keep each job separate in storage so polling and auto-upload only touch its own clips.
export function groupFolders(projects: StoredProject[]): StoredProject[] {
  const roots = new Map(projects.filter(p => p.taskId && !p.folderTaskId).map(p => [p.taskId, p]));
  const standalone: StoredProject[] = [];
  for (const project of projects) {
    if (!project.taskId) { standalone.push(project); continue; }
    if (!project.folderTaskId) continue;
    const parent = roots.get(project.folderTaskId);
    if (!parent || project.status !== "ready") { standalone.push(project); continue; }
    roots.set(project.folderTaskId, {
      ...parent,
      clips: mergeClipLists(parent.clips, project.clips),
      expiresAt: Math.max(parent.expiresAt, project.expiresAt),
    });
  }
  return [...roots.values(), ...standalone].sort((a, b) => b.createdAt - a.createdAt);
}

export function mergeVaultProjects(
  localProjects: StoredProject[],
  serverProjects: StoredProject[],
): StoredProject[] {
  const byTaskId = new Map<string, StoredProject>();
  const withoutTaskId = new Map<string, StoredProject>();

  for (const local of localProjects) {
    if (local.taskId) {
      byTaskId.set(local.taskId, local);
    } else {
      withoutTaskId.set(local.id, local);
    }
  }

  for (const server of serverProjects) {
    const key = server.taskId;
    const existing = key ? byTaskId.get(key) : withoutTaskId.get(server.id);
    if (!existing) {
      if (key) {
        byTaskId.set(key, server);
      } else {
        withoutTaskId.set(server.id, server);
      }
      continue;
    }

    const mergedClips = mergeClipLists(existing.clips || [], server.clips || []);
    const mergedTitle = !isUnresolvedTitle(existing.title)
      ? existing.title
      : !isUnresolvedTitle(server.title)
      ? server.title
      : existing.title || server.title;
    const mergedSourceThumb =
      (isHttpUrl(server.sourceThumbnailUrl) ? server.sourceThumbnailUrl : undefined) ||
      (isHttpUrl(existing.sourceThumbnailUrl) ? existing.sourceThumbnailUrl : undefined) ||
      server.sourceThumbnailUrl ||
      existing.sourceThumbnailUrl;
    const mergedStatus: StoredProject["status"] =
      mergedClips.length > 0 && (server.status === "ready" || existing.status === "ready")
        ? "ready"
        : server.status;

    const mergedProject: StoredProject = {
      ...existing,
      folderTaskId: server.folderTaskId ?? existing.folderTaskId,
      sourceVideoId: server.sourceVideoId ?? existing.sourceVideoId,
      title: mergedTitle,
      status: mergedStatus,
      progress: mergedStatus === "ready" ? 100 : Math.max(existing.progress || 0, server.progress || 0),
      sourceThumbnailUrl: mergedSourceThumb,
      expiresAt: Math.max(existing.expiresAt, server.expiresAt),
      clips: mergedClips,
    };

    if (key) {
      byTaskId.set(key, mergedProject);
    } else {
      withoutTaskId.set(existing.id, mergedProject);
    }
  }

  return [...byTaskId.values(), ...withoutTaskId.values()].sort(
    (a, b) => b.createdAt - a.createdAt,
  );
}

export async function fetchVaultProjects(): Promise<StoredProject[] | null> {
  if (typeof window === "undefined") return null;
  try {
    const res = await fetch(apiPath("/api/v1/vault"), {
      credentials: "include",
      cache: "no-store",
    });
    if (!res.ok) return null;
    const data = await res.json();
    const items = Array.isArray(data?.projects) ? data.projects : [];
    return items
      .map((item: unknown) => normalizeServerVaultProject(item))
      .filter((item: StoredProject | null): item is StoredProject => item !== null);
  } catch {
    return null;
  }
}

export async function syncVaultProjects(
  ownerId?: string | null,
  onVaultTasks?: (ids: Set<string>) => void,
): Promise<StoredProject[]> {
  if (typeof window === "undefined") return [];
  purgeLegacyUnscopedProjects();
  const owner = normalizeOwnerId(ownerId);
  const storageKey = storageKeyForOwner(owner);
  if (!owner || !storageKey) return [];
  // Another account owns the vault now, so this request must not run at all.
  if (verifiedVaultOwner && verifiedVaultOwner !== owner) {
    return getStoredProjects(owner);
  }
  const server = await fetchVaultProjects();
  // A generation may finish while the Vault request is in flight.
  const local = getStoredProjects(owner);
  if (server === null) return local;
  // The account changed while the request was in flight (sign-out or switch):
  // keep the caller's own local projects and never merge or persist the answer.
  if (verifiedVaultOwner && verifiedVaultOwner !== owner) return local;
  onVaultTasks?.(new Set(server.flatMap(project => project.taskId ? [project.taskId] : [])));

  const merged = mergeVaultProjects(local, server);
  try {
    localStorage.setItem(storageKey, JSON.stringify(merged));
  } catch {}
  return merged;
}
