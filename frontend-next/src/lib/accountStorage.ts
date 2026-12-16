import { clearPreferenceQueue } from "./preferences";
import { clearAllStoredProjects, purgeLegacyUnscopedProjects } from "./projectStorage";

const LAST_USER_KEY = "relativ:last-user-id";
const LEGACY_ACTIVE_JOB_KEY = "relativ:active-job";
const ACTIVE_JOB_PREFIX = "relativ:active-job:";
const EDIT_EXPORT_PREFIX = "relativ:edit-export:";
const COPIED_FORMAT_PREFIX = "relativ:copied-format:";
const PUBLISH_CLIP_PREFIX = "relativ:publish-clip:";
const YOUTUBE_UPLOAD_PREFIX = "relativ:youtube-upload:";

function removeKeysWithPrefix(store: Storage | undefined, prefix: string): void {
  if (!store) return;
  try {
    const keys: string[] = [];
    for (let i = 0; i < store.length; i += 1) {
      const key = store.key(i);
      if (key && key.startsWith(prefix)) keys.push(key);
    }
    for (const key of keys) {
      store.removeItem(key);
    }
  } catch {
    // Ignore storage access errors (private browsing / restricted storage).
  }
}

export function activeJobStorageKey(ownerId?: string | null): string | null {
  const clean = typeof ownerId === "string" ? ownerId.trim() : "";
  return clean ? `${ACTIVE_JOB_PREFIX}${clean}` : null;
}

export function purgeLegacyUnscopedClientStorage(): void {
  if (typeof window === "undefined") return;
  purgeLegacyUnscopedProjects();
  try {
    window.localStorage.removeItem(LEGACY_ACTIVE_JOB_KEY);
    window.localStorage.removeItem("relativ:home-batch:undefined");
  } catch {}
  try {
    window.sessionStorage.removeItem(`${PUBLISH_CLIP_PREFIX}undefined`);
  } catch {}
}

/**
 * Clears browser-cached user data so switching accounts on the same device
 * never carries projects, active jobs, or editor drafts across accounts.
 */
export function clearUserClientStorage(options?: { onlyUserId?: string | null }): void {
  if (typeof window === "undefined") return;
  const onlyUserId = options?.onlyUserId?.trim() || null;

  purgeLegacyUnscopedClientStorage();
  clearPreferenceQueue();

  removeKeysWithPrefix(window.localStorage, EDIT_EXPORT_PREFIX);
  removeKeysWithPrefix(window.sessionStorage, COPIED_FORMAT_PREFIX);

  if (onlyUserId) {
    clearAllStoredProjects(onlyUserId);
    try {
      window.localStorage.removeItem(`${ACTIVE_JOB_PREFIX}${onlyUserId}`);
      window.localStorage.removeItem(`${YOUTUBE_UPLOAD_PREFIX}${onlyUserId}`);
      window.localStorage.removeItem(`${YOUTUBE_UPLOAD_PREFIX}${onlyUserId}:pending`);
    } catch {}
    try {
      window.sessionStorage.removeItem(`${PUBLISH_CLIP_PREFIX}${onlyUserId}`);
    } catch {}
    return;
  }

  clearAllStoredProjects();
  removeKeysWithPrefix(window.localStorage, ACTIVE_JOB_PREFIX);
  removeKeysWithPrefix(window.localStorage, YOUTUBE_UPLOAD_PREFIX);
  removeKeysWithPrefix(window.sessionStorage, PUBLISH_CLIP_PREFIX);
  try {
    window.localStorage.removeItem(LAST_USER_KEY);
  } catch {}
}

/**
 * Called whenever an authenticated user is resolved (login, OAuth callback,
 * or session refresh). Purges legacy unscoped keys and clears previous-account
 * caches if the browser switched to a different user without clicking sign out.
 */
export function reconcileClientStorageForUser(userId?: string | null): void {
  if (typeof window === "undefined") return;
  const clean = typeof userId === "string" ? userId.trim() : "";
  if (!clean) return;

  purgeLegacyUnscopedClientStorage();

  try {
    const previous = window.localStorage.getItem(LAST_USER_KEY)?.trim() || "";
    if (previous && previous !== clean) {
      clearUserClientStorage({ onlyUserId: previous });
    }
    window.localStorage.setItem(LAST_USER_KEY, clean);
  } catch {
    // Ignore storage access errors.
  }
}
