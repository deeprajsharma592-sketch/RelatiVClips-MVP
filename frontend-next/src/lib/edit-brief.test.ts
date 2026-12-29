import { afterEach, describe, expect, it, vi } from "vitest";
import {
  MAX_BRIEF_CHARS,
  buildBrief,
  buildBrollBriefItems,
  clampPrompt,
  effortLabel,
  isEditEffort,
  isEditTier,
  isScenePhoto,
  photoKeywords,
  isHttpsUrl,
  isYouTubeUrl,
  loadLocalBriefs,
  mergeBriefs,
  normalizePrompt,
  relativeTime,
  saveLocalBrief,
  tierLabel,
  updateLocalBrief,
  type EditBrief,
} from "./edit-brief";

const STORAGE_KEY = "relativ_edit_briefs_v1";

function mockWindow(initial: Record<string, string> = {}) {
  const store = new Map<string, string>(Object.entries(initial));
  const localStorage = {
    getItem: vi.fn((key: string) => store.get(key) ?? null),
    setItem: vi.fn((key: string, value: string) => {
      store.set(key, value);
    }),
    removeItem: vi.fn((key: string) => {
      store.delete(key);
    }),
    clear: vi.fn(() => {
      store.clear();
    }),
  };
  vi.stubGlobal("window", { localStorage });
  return { store, localStorage };
}

function brief(overrides: Partial<EditBrief> = {}): EditBrief {
  return {
    id: "brief_1",
    prompt: "Tighten the hook",
    tier: "go",
    effort: "medium",
    created_at: "2026-12-01T10:00:00.000Z",
    status: "draft",
    ...overrides,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("edit-brief helpers", () => {
  it("normalizes whitespace and trims prompts", () => {
    expect(normalizePrompt("  cut   the\tintro \n now  ")).toBe("cut the intro now");
    expect(normalizePrompt("")).toBe("");
    expect(normalizePrompt(undefined as unknown as string)).toBe("");
  });

  it("clamps prompts to MAX_BRIEF_CHARS", () => {
    expect(MAX_BRIEF_CHARS).toBe(2000);
    expect(clampPrompt("  hello   world ")).toBe("hello world");
    expect(clampPrompt("a".repeat(2500))).toHaveLength(2000);
    const overBoundary = `${"a".repeat(1999)} b`;
    expect(clampPrompt(overBoundary)).toBe("a".repeat(1999));
  });

  it("validates edit tiers", () => {
    expect(isEditTier("go")).toBe(true);
    expect(isEditTier("pro")).toBe(true);
    expect(isEditTier("max")).toBe(false);
    expect(isEditTier(null)).toBe(false);
    expect(isEditTier(1)).toBe(false);
  });

  it("validates edit efforts", () => {
    expect(isEditEffort("low")).toBe(true);
    expect(isEditEffort("medium")).toBe(true);
    expect(isEditEffort("high")).toBe(true);
    expect(isEditEffort("extreme")).toBe(false);
    expect(isEditEffort(undefined)).toBe(false);
  });

  it.each([
    "https://youtu.be/xGoQcOIONVs",
    "https://www.youtube.com/watch?v=xGoQcOIONVs",
    "http://youtube.com/watch?v=xGoQcOIONVs",
    "https://m.youtube.com/shorts/xGoQcOIONVs",
    "https://music.youtube.com/watch?v=xGoQcOIONVs",
    "https://studio.youtube.com/",
    "  https://youtu.be/xGoQcOIONVs  ",
  ])("accepts YouTube URL %s", (url) => {
    expect(isYouTubeUrl(url)).toBe(true);
  });

  it.each([
    "",
    "not a url",
    "https://vimeo.com/123",
    "https://notyoutube.com/watch?v=xGoQcOIONVs",
    "https://evil-youtube.com/watch?v=xGoQcOIONVs",
    "ftp://youtube.com/watch?v=xGoQcOIONVs",
  ])("rejects non-YouTube URL %s", (url) => {
    expect(isYouTubeUrl(url)).toBe(false);
  });

  it("checks https URLs", () => {
    expect(isHttpsUrl("https://example.com/reference.mp4")).toBe(true);
    expect(isHttpsUrl("  https://example.com  ")).toBe(true);
    expect(isHttpsUrl("http://example.com")).toBe(false);
    expect(isHttpsUrl("not a url")).toBe(false);
    expect(isHttpsUrl("")).toBe(false);
  });
});

describe("buildBrief", () => {
  it("applies defaults and trims optional fields", () => {
    const created = buildBrief({ prompt: "  make   it punchy  " });
    expect(created.id).toMatch(/^brief_local_[a-z0-9]+$/);
    expect(created.prompt).toBe("make it punchy");
    expect(created.tier).toBe("go");
    expect(created.effort).toBe("medium");
    expect(created.source_url).toBeNull();
    expect(created.reference_url).toBeNull();
    expect(created.reference_name).toBeNull();
    expect(created.project_id).toBeNull();
    expect(created.clip_id).toBeNull();
    expect(created.status).toBe("draft");
    expect(Number.isFinite(Date.parse(created.created_at))).toBe(true);
  });

  it("falls back on invalid tier and effort and keeps valid options", () => {
    const invalid = buildBrief({
      prompt: "x",
      tier: "max" as never,
      effort: "extreme" as never,
    });
    expect(invalid.tier).toBe("go");
    expect(invalid.effort).toBe("medium");

    const custom = buildBrief({
      prompt: "x",
      tier: "pro",
      effort: "high",
      sourceUrl: "  https://youtu.be/a  ",
      referenceUrl: "   ",
      referenceName: "  Ref  ",
      projectId: "proj_1",
      clipId: "clip_1",
    });
    expect(custom.tier).toBe("pro");
    expect(custom.effort).toBe("high");
    expect(custom.source_url).toBe("https://youtu.be/a");
    expect(custom.reference_url).toBeNull();
    expect(custom.reference_name).toBe("Ref");
    expect(custom.project_id).toBe("proj_1");
    expect(custom.clip_id).toBe("clip_1");
  });

  it("clamps long prompts", () => {
    expect(buildBrief({ prompt: "z".repeat(2500) }).prompt).toHaveLength(2000);
  });
});

describe("mergeBriefs", () => {
  it("deduplicates by id keeping primary entries", () => {
    const primary = [brief({ id: "a", prompt: "primary" })];
    const secondary = [brief({ id: "a", prompt: "secondary" }), brief({ id: "b" })];
    const merged = mergeBriefs(primary, secondary);
    expect(merged.map((b) => b.id)).toEqual(["a", "b"]);
    expect(merged[0].prompt).toBe("primary");
  });

  it("sorts by created_at descending and caps at 30", () => {
    const older = brief({
      id: "old",
      prompt: "old",
      created_at: "2026-11-01T10:00:00.000Z",
    });
    const newer = brief({
      id: "new",
      prompt: "new",
      created_at: "2026-12-20T10:00:00.000Z",
    });
    const middle = brief({
      id: "mid",
      prompt: "mid",
      created_at: "2026-12-05T10:00:00.000Z",
    });
    expect(mergeBriefs([older, newer], [middle]).map((b) => b.id)).toEqual([
      "new",
      "mid",
      "old",
    ]);

    const many = Array.from({ length: 35 }, (_, i) =>
      brief({
        id: `b${i}`,
        prompt: `p${i}`,
        created_at: new Date(Date.UTC(2026, 0, i + 1)).toISOString(),
      }),
    );
    const capped = mergeBriefs(many, []);
    expect(capped).toHaveLength(30);
    expect(capped[0].id).toBe("b34");
    expect(capped[29].id).toBe("b5");
  });
});

describe("labels", () => {
  it("maps effort labels", () => {
    expect(effortLabel("high")).toBe("High");
    expect(effortLabel("low")).toBe("Low");
    expect(effortLabel("medium")).toBe("Normal");
  });

  it("maps tier labels", () => {
    expect(tierLabel("pro")).toBe("Edit Pro");
    expect(tierLabel("go")).toBe("Riv GO");
  });
});

describe("relativeTime", () => {
  const now = Date.parse("2026-12-27T12:00:00.000Z");

  it("formats recent and distant timestamps", () => {
    expect(relativeTime("nonsense", now)).toBe("just now");
    expect(relativeTime(new Date(now - 10_000).toISOString(), now)).toBe("just now");
    expect(relativeTime(new Date(now - 5 * 60_000).toISOString(), now)).toBe("5m ago");
    expect(relativeTime(new Date(now - 2 * 3_600_000).toISOString(), now)).toBe("2h ago");
    expect(relativeTime(new Date(now - 3 * 86_400_000).toISOString(), now)).toBe("3d ago");

    const twelveDaysAgo = now - 12 * 86_400_000;
    const expected = new Date(twelveDaysAgo).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    });
    expect(relativeTime(new Date(twelveDaysAgo).toISOString(), now)).toBe(expected);
  });
});

describe("local brief storage", () => {
  it("returns an empty list when window or stored data is missing", () => {
    expect(loadLocalBriefs()).toEqual([]);

    mockWindow();
    expect(loadLocalBriefs()).toEqual([]);

    mockWindow({ [STORAGE_KEY]: "{not json" });
    expect(loadLocalBriefs()).toEqual([]);

    mockWindow({ [STORAGE_KEY]: JSON.stringify({ nope: true }) });
    expect(loadLocalBriefs()).toEqual([]);

    mockWindow({ [STORAGE_KEY]: JSON.stringify([{ prompt: "   " }, null, 42]) });
    expect(loadLocalBriefs()).toEqual([]);
  });

  it("loads, coerces, deduplicates and sorts stored briefs", () => {
    mockWindow({
      [STORAGE_KEY]: JSON.stringify([
        {
          id: "old",
          prompt: "  older   brief ",
          created_at: "2026-11-01T10:00:00.000Z",
          tier: "bogus",
          status: "weird",
        },
        {
          id: "new",
          prompt: "newer brief",
          tier: "pro",
          effort: "high",
          status: "queued",
          created_at: "2026-12-20T10:00:00.000Z",
        },
        {
          id: "old",
          prompt: "duplicate should drop",
          created_at: "2026-12-25T10:00:00.000Z",
        },
      ]),
    });
    const loaded = loadLocalBriefs();
    expect(loaded.map((b) => b.id)).toEqual(["new", "old"]);
    expect(loaded[1].prompt).toBe("older brief");
    expect(loaded[1].tier).toBe("go");
    expect(loaded[1].effort).toBe("medium");
    expect(loaded[1].status).toBe("draft");
    expect(loaded[0].status).toBe("queued");
    expect(loaded[0].effort).toBe("high");
  });

  it("saves a brief by merging with existing storage", () => {
    const existing = brief({
      id: "existing",
      prompt: "existing",
      created_at: "2026-12-01T10:00:00.000Z",
    });
    const { localStorage, store } = mockWindow({
      [STORAGE_KEY]: JSON.stringify([existing]),
    });
    const fresh = brief({
      id: "fresh",
      prompt: "fresh",
      created_at: "2026-12-10T10:00:00.000Z",
    });

    const saved = saveLocalBrief(fresh);
    expect(saved.map((b) => b.id)).toEqual(["fresh", "existing"]);
    expect(localStorage.setItem).toHaveBeenCalledWith(STORAGE_KEY, JSON.stringify(saved));
    expect(JSON.parse(store.get(STORAGE_KEY) || "[]")).toEqual(saved);
  });

  it("saves without throwing when storage is unavailable or fails", () => {
    const fresh = brief({ id: "solo", prompt: "solo" });
    expect(saveLocalBrief(fresh).map((b) => b.id)).toEqual(["solo"]);

    const setItem = vi.fn(() => {
      throw new Error("quota exceeded");
    });
    vi.stubGlobal("window", {
      localStorage: { getItem: vi.fn(() => null), setItem },
    });
    expect(() => saveLocalBrief(fresh)).not.toThrow();
    expect(setItem).toHaveBeenCalled();
  });

  it("updates a stored brief and persists the result", () => {
    const first = brief({
      id: "a",
      prompt: "first",
      created_at: "2026-12-02T10:00:00.000Z",
    });
    const second = brief({
      id: "b",
      prompt: "second",
      created_at: "2026-12-01T10:00:00.000Z",
    });
    const { localStorage, store } = mockWindow({
      [STORAGE_KEY]: JSON.stringify([first, second]),
    });

    const updated = updateLocalBrief("a", {
      status: "sent",
      prompt: "  updated   prompt ",
    });
    expect(updated[0]).toMatchObject({
      id: "a",
      status: "sent",
      prompt: "updated prompt",
    });
    expect(updated[1]).toEqual({
      ...second,
      source_url: null,
      reference_url: null,
      reference_name: null,
      project_id: null,
      clip_id: null,
    });
    expect(localStorage.setItem).toHaveBeenCalledWith(STORAGE_KEY, JSON.stringify(updated));
    expect(JSON.parse(store.get(STORAGE_KEY) || "[]")).toEqual(updated);
  });

  it("ignores update patches that would erase the prompt", () => {
    const existing = brief({ id: "a", prompt: "keep me" });
    mockWindow({ [STORAGE_KEY]: JSON.stringify([existing]) });

    const updated = updateLocalBrief("a", { prompt: "   " });
    expect(updated[0].prompt).toBe("keep me");
  });

  it("updateLocalBrief does not throw when storage has no window", () => {
    expect(() => updateLocalBrief("missing", { status: "sent" })).not.toThrow();
    expect(updateLocalBrief("missing", { status: "sent" })).toEqual([]);
  });
});

describe("buildBrollBriefItems", () => {
  it("preserves a single timing bound for the backend scheduler", () => {
    expect(buildBrollBriefItems([{ assetId: "video", label: "One", t0: 2 }]))
      .toEqual([{ asset_id: "video", label: "One", mode: "fullscreen", t0: 2 }]);
  });
  it("normalizes uploaded B-roll items and drops entries without assetId", () => {
    const items = buildBrollBriefItems([
      { assetId: "ast_1", label: "Drone shot.mp4", mode: "fullscreen", t0: 1.26, t1: 4.5 },
      { assetId: "ast_2", label: "Chart", mode: "pip", t0: 5, t1: 2 },
      { assetId: "   ", label: "Missing id", mode: "fullscreen" },
      { label: "Unuploaded", mode: "pip" },
    ]);
    expect(items).toEqual([
      { asset_id: "ast_1", label: "Drone shot.mp4", mode: "fullscreen", t0: 1.26, t1: 4.5 },
      { asset_id: "ast_2", label: "Chart", mode: "pip" },
    ]);
  });
});

describe("Faceless scene photos", () => {
  it("limits the picker to supported image files", () => {
    expect(isScenePhoto({ name: "City.JPG", type: "image/jpeg" })).toBe(true);
    expect(isScenePhoto({ name: "City.png", type: "" })).toBe(true);
    expect(isScenePhoto({ name: "City.webp", type: "image/webp" })).toBe(true);
    expect(isScenePhoto({ name: "City.svg", type: "image/svg+xml" })).toBe(false);
    expect(isScenePhoto({ name: "City.jpg", type: "video/mp4" })).toBe(false);
  });

  it("passes spoken keywords without timing and preserves an explicit zero pin", () => {
    expect(buildBrollBriefItems([
      { assetId: "a.image", label: photoKeywords("Space_station-orbit.jpeg") },
      { assetId: "b.image", label: "Launch", t0: 0 },
    ])).toEqual([
      { asset_id: "a.image", label: "Space station orbit", mode: "fullscreen" },
      { asset_id: "b.image", label: "Launch", mode: "fullscreen", t0: 0 },
    ]);
  });
});
