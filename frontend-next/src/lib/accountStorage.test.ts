import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  activeJobStorageKey,
  clearUserClientStorage,
  reconcileClientStorageForUser,
} from "./accountStorage";
import { enqueuePreference, readPreferenceQueue } from "./preferences";
import {
  getStoredProjects,
  saveProject,
  syncVaultProjects,
  type StoredProject,
} from "./projectStorage";

function createMemoryStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() {
      return map.size;
    },
    clear: () => map.clear(),
    getItem: (key: string) => map.get(key) ?? null,
    key: (index: number) => Array.from(map.keys())[index] ?? null,
    removeItem: (key: string) => {
      map.delete(key);
    },
    setItem: (key: string, value: string) => {
      map.set(key, String(value));
    },
  };
}

function makeProject(id: string, taskId: string): StoredProject {
  const now = Date.now();
  return {
    id,
    title: `Project ${id}`,
    createdAt: now,
    expiresAt: now + 7 * 24 * 60 * 60 * 1000,
    status: "ready",
    progress: 100,
    taskId,
    clips: [
      {
        clip_id: `clip-${id}`,
        task_id: taskId,
        start: 0,
        end: 30,
        duration_s: 30,
        caption: "Hook",
        viral_title: "Viral Clip",
        hashtags: "#clip",
        file_path: "",
        file_size_mb: 5,
        created_at: new Date(now).toISOString(),
        download_url: `https://cdn.example.com/${id}.mp4`,
      },
    ],
  };
}

describe("cross-account client storage isolation", () => {
  let localStore: Storage;
  let sessionStore: Storage;

  beforeEach(() => {
    localStore = createMemoryStorage();
    sessionStore = createMemoryStorage();
    vi.stubGlobal("localStorage", localStore);
    vi.stubGlobal("sessionStorage", sessionStore);
    vi.stubGlobal("window", {
      localStorage: localStore,
      sessionStorage: sessionStore,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("isolates Clip Vault projects per user ID and never reads legacy unscoped storage", () => {
    const legacyProject = makeProject("legacy-1", "task-legacy-1");
    localStore.setItem("relativ_studio_projects_v2", JSON.stringify([legacyProject]));

    const userAProject = makeProject("a-1", "task-a-1");
    saveProject(userAProject, "user-a");

    expect(getStoredProjects("user-a").map((p) => p.id)).toEqual(["a-1"]);
    expect(getStoredProjects("user-b")).toEqual([]);
    expect(getStoredProjects(undefined)).toEqual([]);
  });

  it("does not leak previous-account projects when syncing a new account with an empty server vault", async () => {
    localStore.setItem(
      "relativ_studio_projects_v2",
      JSON.stringify([makeProject("old-1", "task-old-1")]),
    );
    saveProject(makeProject("a-1", "task-a-1"), "user-a");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ projects: [] }),
      }),
    );

    const syncedB = await syncVaultProjects("user-b");
    expect(syncedB).toEqual([]);
    expect(getStoredProjects("user-b")).toEqual([]);
    expect(localStore.getItem("relativ_studio_projects_v2")).toBeNull();
  });

  it("clears previous-account caches when switching users without explicit logout", () => {
    reconcileClientStorageForUser("user-a");
    saveProject(makeProject("a-1", "task-a-1"), "user-a");
    localStore.setItem(activeJobStorageKey("user-a")!, JSON.stringify({ taskId: "task-a-1" }));
    localStore.setItem("relativ:active-job", JSON.stringify({ taskId: "legacy-job" }));
    localStore.setItem("relativ:edit-export:clip-a-1", JSON.stringify({ status: "done" }));
    localStore.setItem("relativ:youtube-upload:user-a", JSON.stringify({ visibility: "private" }));
    sessionStore.setItem("relativ:copied-format:clip-a-1", JSON.stringify({ ok: true }));
    sessionStore.setItem("relativ:publish-clip:user-a", "clip-a-1");
    enqueuePreference({ clip_id: "clip-a-1", kind: "layer_toggle", target: "captions", enabled: true });

    reconcileClientStorageForUser("user-b");

    expect(getStoredProjects("user-a")).toEqual([]);
    expect(getStoredProjects("user-b")).toEqual([]);
    expect(localStore.getItem(activeJobStorageKey("user-a")!)).toBeNull();
    expect(localStore.getItem("relativ:active-job")).toBeNull();
    expect(localStore.getItem("relativ:edit-export:clip-a-1")).toBeNull();
    expect(localStore.getItem("relativ:youtube-upload:user-a")).toBeNull();
    expect(sessionStore.getItem("relativ:copied-format:clip-a-1")).toBeNull();
    expect(sessionStore.getItem("relativ:publish-clip:user-a")).toBeNull();
    expect(readPreferenceQueue()).toEqual([]);
  });

  it("wipes all user caches on explicit logout", () => {
    reconcileClientStorageForUser("user-a");
    saveProject(makeProject("a-1", "task-a-1"), "user-a");
    localStore.setItem(activeJobStorageKey("user-a")!, JSON.stringify({ taskId: "task-a-1" }));
    localStore.setItem("relativ:edit-export:clip-a-1", JSON.stringify({ status: "done" }));
    sessionStore.setItem("relativ:copied-format:clip-a-1", JSON.stringify({ ok: true }));
    sessionStore.setItem("relativ:publish-clip:user-a", "clip-a-1");
    enqueuePreference({ clip_id: "clip-a-1", kind: "style_change", target: "font", value: "bold" });

    clearUserClientStorage();

    expect(getStoredProjects("user-a")).toEqual([]);
    expect(localStore.getItem(activeJobStorageKey("user-a")!)).toBeNull();
    expect(localStore.getItem("relativ:edit-export:clip-a-1")).toBeNull();
    expect(localStore.getItem("relativ:last-user-id")).toBeNull();
    expect(sessionStore.getItem("relativ:copied-format:clip-a-1")).toBeNull();
    expect(sessionStore.getItem("relativ:publish-clip:user-a")).toBeNull();
    expect(readPreferenceQueue()).toEqual([]);
  });
});
