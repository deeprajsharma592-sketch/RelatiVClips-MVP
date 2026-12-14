import { afterEach, expect, it, vi } from "vitest";
import { formatSelection, formatTime, readTime, validRange } from "./sourceRange";
import { groupFolders, mergeVaultProjects, type StoredProject } from "./projectStorage";
import { submitYouTubeUrl } from "./api";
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
