import { afterEach, expect, it, vi } from "vitest";
import {
  formatSelection,
  formatTime,
  initialModalSourceRange,
  isSourceSelectionReady,
  readTime,
  validRange,
} from "./sourceRange";
import { groupFolders, mergeVaultProjects, type StoredProject } from "./projectStorage";
import { submitLocalVideo, submitYouTubeUrl } from "./api";
import type { Clip } from "@/types";

afterEach(() => vi.unstubAllGlobals());

it("accepts seconds, mm:ss, and h:mm:ss and checks source bounds", () => {
  expect(readTime("1:10:45")).toBe(4245);
  expect(readTime("70:45")).toBe(4245);
  expect(formatTime(4245)).toBe("1:10:45");
  expect(readTime("1:60")).toBeNaN();
  expect(readTime("")).toBeNaN();
  expect(validRange(4, 4, 60)).toBe(false);
  expect(validRange(0, 61, 60)).toBe(false);
  expect(validRange(0, 60, 60)).toBe(true);
});

it("passes the selected source times and parent task together", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ task_id: "new" }));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://youtu.be/abcdefghijk", { sourceRange: { start: 0, end: 112 }, folderTaskId: "parent" });
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({ start_sec: 0, end_sec: 112, folder_task_id: "parent" });
});

function batch(id: string, folderTaskId?: string): StoredProject {
  return { id, taskId: id, folderTaskId, title: "Video", createdAt: 1, expiresAt: 100, status: "ready",
    clips: [1, 2].map(n => ({ clip_id: id + n } as Clip)) };
}

it("groups two more clips without overwriting, duplicating or merging a separate folder", () => {
  const original = batch("first");
  const items = [batch("second", "first"), original, batch("independent")];
  const folders = groupFolders(mergeVaultProjects(items, items));
  expect(folders).toHaveLength(2);
  expect(folders.find(p => p.id === "first")?.clips).toHaveLength(4);
  expect(original.clips).toHaveLength(2);
  expect(folders.find(p => p.id === "independent")?.clips).toHaveLength(2);
});

it("sends percentage bounds without treating them as seconds when preview fails", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ task_id: "new" }));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://youtu.be/abcdefghijk", {
    sourceRange: { start: 20, end: 75, percent: true }, folderTaskId: "other-video",
  });
  const body = JSON.parse(fetch.mock.calls[0][1].body);
  expect(body).toMatchObject({ start_percent: 20, end_percent: 75, folder_task_id: "other-video" });
  expect(body).not.toHaveProperty("start_sec");
  expect(body).not.toHaveProperty("end_sec");
});

it("shows total minutes and remaining seconds for the selected interval", () => {
  expect(formatSelection(35)).toBe("35 sec selected");
  expect(formatSelection(120)).toBe("2 min selected");
  expect(formatSelection(readTime("1:12:35") - readTime("2:05"))).toBe("70 min 30 sec selected");
});

it("accepts the exact 25m 23s selection inside 1:20:16 and forwards timestamps", async () => {
  const start = readTime("0:39:50");
  const end = readTime("1:05:13");
  const duration = readTime("1:20:16");
  expect(start).toBe(2390);
  expect(end).toBe(3913);
  expect(duration).toBe(4816);
  expect(validRange(start, end, duration)).toBe(true);
  expect(formatSelection(end - start)).toBe("25 min 23 sec selected");

  const fetch = vi.fn().mockResolvedValue(Response.json({ task_id: "range-job" }));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://www.youtube.com/watch?v=9PbHCVmw7nE", {
    clipCount: 2,
    aspectRatio: "9:16",
    sourceRange: { start, end },
  });
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({
    url: "https://www.youtube.com/watch?v=9PbHCVmw7nE",
    clip_count: 2,
    aspect_ratio: "9:16",
    start_sec: 2390,
    end_sec: 3913,
  });
});

it("submits absolute upload bounds and defaults full uploads to English", async () => {
  const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({ task_id: "local" })));
  vi.stubGlobal("fetch", fetch);
  await submitLocalVideo("input", "show.mp4", { start: 3000, end: 4200 });
  await submitLocalVideo("input", "show.mp4");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({ start_sec: 3000, end_sec: 4200 });
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ file_path: "input", file_name: "show.mp4", caption_language: "en" });
});

it("sends the selected output language for links and uploads", async () => {
  const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({ task_id: "job" })));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://youtu.be/abcdefghijk", { captionStyle: { overrides: { language: "hi" } } });
  await submitLocalVideo("input", "show.mp4", undefined, "hinglish");
  expect(JSON.parse(fetch.mock.calls[0][1].body).caption_style.overrides.language).toBe("hi");
  expect(JSON.parse(fetch.mock.calls[1][1].body).caption_language).toBe("hinglish");
});

it("locks Generate from frame 0 when video duration is unknown or over 60 min, and unlocks when <= 60 min", () => {
  expect(initialModalSourceRange(true, { duration: 1800 })).toBeUndefined();
  expect(initialModalSourceRange(true, { duration: 3600 })).toBeUndefined();
  expect(initialModalSourceRange(true, { duration: 5100 })).toBeNull();
  expect(initialModalSourceRange(true, null)).toBeNull();
  expect(initialModalSourceRange(true, undefined)).toBeNull();
  expect(initialModalSourceRange(false, undefined)).toBeNull();
  expect(initialModalSourceRange(true, { duration: 5100 }, { start: 0, end: 1800 })).toEqual({ start: 0, end: 1800 });
});

it("keeps Generate locked until full duration is confirmed <= 60 min or an explicit valid trim <= 60 min is entered", () => {
  // Duration still loading
  expect(isSourceSelectionReady({ duration: undefined, full: true, valid: false, overLimit: false, awaitingEnd: true })).toBe(false);
  // Preview failed, full video still selected -> must stay locked
  expect(isSourceSelectionReady({ duration: undefined, full: true, valid: false, overLimit: false, awaitingEnd: false })).toBe(false);
  // 1h 25m full video -> locked
  expect(isSourceSelectionReady({ duration: 5100, full: true, valid: true, overLimit: true, awaitingEnd: false })).toBe(false);
  // 1h 25m trimmed to 30m -> unlocked
  expect(isSourceSelectionReady({ duration: 5100, full: false, valid: true, overLimit: false, awaitingEnd: false })).toBe(true);
  // 1h 25m trimmed to 1h 10m -> still locked
  expect(isSourceSelectionReady({ duration: 5100, full: false, valid: true, overLimit: true, awaitingEnd: false })).toBe(false);
  // 30m full video -> unlocked
  expect(isSourceSelectionReady({ duration: 1800, full: true, valid: true, overLimit: false, awaitingEnd: false })).toBe(true);
  // Preview failed, but user entered explicit valid timestamps <= 60 min -> unlocked
  expect(isSourceSelectionReady({ duration: undefined, full: false, valid: true, overLimit: false, awaitingEnd: false })).toBe(true);
  // Preview failed, and user dragged percentage handles -> unlocked
  expect(isSourceSelectionReady({ duration: undefined, full: false, valid: false, overLimit: false, awaitingEnd: false, hasPercentTrim: true })).toBe(true);
  // Known duration with invalid timestamps does not unlock via hasPercentTrim
  expect(isSourceSelectionReady({ duration: 5100, full: false, valid: false, overLimit: false, awaitingEnd: false, hasPercentTrim: true })).toBe(false);
});
