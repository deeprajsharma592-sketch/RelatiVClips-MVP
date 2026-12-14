import { expect, it } from "vitest";
import { latestHomeBatch } from "./homeClips";
import type { StoredProject } from "./projectStorage";

function batch(taskId: string, createdAt: number, status: StoredProject["status"] = "ready"): StoredProject {
  return { id: taskId, taskId, createdAt, status, title: "Video", expiresAt: Infinity,
    clips: [{ clip_id: taskId }] as StoredProject["clips"] };
}

it("restores only the latest completed batch from the signed-in Vault", () => {
  const current = { ...batch("second", 2), folderTaskId: "first" };
  const projects = [batch("other-user", 5), batch("first", 1), current, batch("failed", 4, "failed"),
    batch("pending", 3, "processing"), { ...batch("empty", 6), clips: [] }];
  const owned = new Set(["first", "second", "pending", "failed", "empty"]);
  expect(latestHomeBatch(projects, owned, null)).toBe(current);
  expect(latestHomeBatch(projects, new Set(), null)).toBeNull();
});

it("keeps a just-finished batch through reload before the Vault catches up", () => {
  const projects = [batch("first", 1), batch("second", 2)];
  expect(latestHomeBatch(projects, new Set(["first"]), "second")).toBe(projects[1]);
  expect(latestHomeBatch(projects, new Set(), "second")).toBe(projects[1]);
  expect(latestHomeBatch([], new Set(), "second")).toBeNull();
});
