import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Clip } from "@/types";
import {
  createNewProject,
  createPendingProject,
  getStoredProjects,
  groupFolders,
  saveProject,
  setActiveVaultOwner,
  syncVaultProjects,
  updateProjectStatus,
  type StoredProject,
} from "./projectStorage";

const STORAGE_KEY_A = "relativ_studio_projects_v3:user-a";
const STORAGE_KEY_B = "relativ_studio_projects_v3:user-b";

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

function makeClip(clipId: string, taskId?: string): Clip {
  const now = Date.now();
  return {
    clip_id: clipId,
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
    download_url: `https://cdn.example.com/${clipId}.mp4`,
  };
}

function makeProject(id: string, taskId: string, overrides: Partial<StoredProject> = {}): StoredProject {
  const now = Date.now();
  return {
    id,
    title: `Project ${id}`,
    createdAt: now,
    expiresAt: now + 7 * 24 * 60 * 60 * 1000,
    status: "ready",
    progress: 100,
    taskId,
    clips: [makeClip(`clip-${id}`, taskId)],
    ...overrides,
  };
}

/** A Vault API row, shaped the way `fetchVaultProjects` reads it. */
function serverProject(taskId: string, clipId: string) {
  return {
    id: `server-${taskId}`,
    task_id: taskId,
    title: "Server Project",
    status: "ready",
    created_at_ms: Date.now(),
    clips: [{ clip_id: clipId, storage_url: `https://cdn.example.com/${clipId}.mp4` }],
  };
}

describe("ghost project guard for reopened ?taskId= links", () => {
  let localStore: Storage;

  beforeEach(() => {
    localStore = createMemoryStorage();
    vi.stubGlobal("localStorage", localStore);
    vi.stubGlobal("window", { localStorage: localStore });
    setActiveVaultOwner(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setActiveVaultOwner(null);
  });

  it("keeps an unconfirmed reopened project out of storage", () => {
    const pending = createPendingProject("Uploaded Video", "task-ghost");

    expect(pending.status).toBe("processing");
    expect(pending.taskId).toBe("task-ghost");
    expect(pending.clips).toEqual([]);
    // Nothing may reach localStorage before /status confirms the job.
    expect(localStore.getItem(STORAGE_KEY_A)).toBeNull();
    expect(getStoredProjects("user-a")).toEqual([]);
  });

  it("stores a freshly submitted project immediately", () => {
    const submitted = createNewProject("Uploaded Video", "task-fresh", undefined, "user-a");

    expect(getStoredProjects("user-a").map((project) => project.id)).toEqual([submitted.id]);
  });

  it("writes a confirmed reopened project cleanly when it is saved", () => {
    const pending = createPendingProject("Uploaded Video", "task-reopened");
    saveProject({ ...pending, title: "Real Video Title" }, "user-a");

    const stored = getStoredProjects("user-a");
    expect(stored).toHaveLength(1);
    expect(stored[0]).toMatchObject({
      id: pending.id,
      title: "Real Video Title",
      taskId: "task-reopened",
      status: "processing",
    });
  });

  it("never creates a card for a status update on an unconfirmed placeholder", () => {
    // A 404 for a mismatched session must not leave "Uploaded Video · 0 clips"
    // behind, whichever status the dashboard tries to settle it with.
    updateProjectStatus("proj-never-saved", "failed", [], 0, "user-a");
    updateProjectStatus("proj-never-saved", "ready", [makeClip("clip-x")], 100, "user-a");

    expect(getStoredProjects("user-a")).toEqual([]);
    expect(localStore.getItem(STORAGE_KEY_A)).toBeNull();
  });

  it("leaves a stored processing project untouched when a local settle is skipped", () => {
    const running = makeProject("proj-running", "task-running", {
      status: "processing",
      progress: 40,
      clips: [],
    });
    saveProject(running, "user-a");

    // What the dashboard now does for an unverified 404: nothing at all.
    expect(getStoredProjects("user-a")[0]).toMatchObject({ status: "processing", progress: 40 });
  });
});

describe("syncVaultProjects account scoping", () => {
  let localStore: Storage;

  beforeEach(() => {
    localStore = createMemoryStorage();
    vi.stubGlobal("localStorage", localStore);
    vi.stubGlobal("window", { localStorage: localStore });
    setActiveVaultOwner(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setActiveVaultOwner(null);
  });

  it("refuses to run for an account that no longer owns the vault", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    saveProject(makeProject("b-1", "task-b-1"), "user-b");
    setActiveVaultOwner("user-a");

    const synced = await syncVaultProjects("user-b");

    expect(fetchMock).not.toHaveBeenCalled();
    expect(synced.map((project) => project.id)).toEqual(["b-1"]);
  });

  it("never merges or persists a response that lands after an account change", async () => {
    let resolveFetch: (value: unknown) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise((resolve) => {
            resolveFetch = resolve;
          }),
      ),
    );
    saveProject(makeProject("a-1", "task-a-1"), "user-a");
    setActiveVaultOwner("user-a");

    const pending = syncVaultProjects("user-a");
    // The browser switches accounts while the Vault request is in flight.
    setActiveVaultOwner("user-b");
    resolveFetch({ ok: true, json: async () => ({ projects: [serverProject("task-a-2", "clip-a-2")] }) });

    const synced = await pending;

    expect(synced.map((project) => project.id)).toEqual(["a-1"]);
    // The late response never reached storage: no server task, no server clip.
    const raw = localStore.getItem(STORAGE_KEY_A) ?? "[]";
    const storedTasks = JSON.parse(raw).map((project: { taskId?: string }) => project.taskId);
    expect(storedTasks).toEqual(["task-a-1"]);
    expect(raw).not.toContain("clip-a-2");
    expect(localStore.getItem(STORAGE_KEY_B)).toBeNull();
  });

  it("still merges server clips for the verified owner", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ projects: [serverProject("task-a-1", "clip-a-2")] }),
      }),
    );
    saveProject(makeProject("a-1", "task-a-1"), "user-a");
    setActiveVaultOwner("user-a");

    const synced = await syncVaultProjects("user-a");

    expect(synced).toHaveLength(1);
    expect(synced[0].status).toBe("ready");
    expect(synced[0].clips.map((clip) => clip.clip_id).sort()).toEqual(["clip-a-1", "clip-a-2"]);
    expect(getStoredProjects("user-a")[0].clips).toHaveLength(2);
  });

  it("keeps the groupFolders contract for folder children", () => {
    const parent = makeProject("parent", "task-parent", { clips: [] });
    const child = makeProject("child", "task-child", {
      folderTaskId: "task-parent",
      clips: [makeClip("clip-child", "task-child")],
    });
    const grouped = groupFolders([parent, child]);

    expect(grouped).toHaveLength(1);
    expect(grouped[0]).toMatchObject({ id: "parent", taskId: "task-parent" });
    expect(grouped[0].clips.map((clip) => clip.clip_id)).toEqual(["clip-child"]);
  });
});
