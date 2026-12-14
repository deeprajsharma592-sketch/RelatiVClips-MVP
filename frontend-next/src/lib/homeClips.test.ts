import { expect, it } from "vitest";
import { HOME_DURATION, latestHomeBatch, restoreHomeBatch } from "./homeClips";
import type { StoredProject } from "./projectStorage";

const project: StoredProject = { id: "one", taskId: "one", createdAt: 1, status: "ready",
  title: "Video", expiresAt: Infinity, clips: [{ clip_id: "clip" }] as StoredProject["clips"] };
const raw = JSON.stringify({ taskId: "one", expiresAt: 100 });

it("restores only the marked batch without extending its deadline", () => {
  const batch = restoreHomeBatch(raw, [], 99);
  expect(latestHomeBatch([{ ...project, taskId: "two" }, project], batch)).toBe(project);
  expect(restoreHomeBatch(raw, [project], 100)).toBeNull();
  expect(restoreHomeBatch("one", [project], HOME_DURATION + 1)).toBeNull();
});

it("never falls back to Vault clips after clearing or deleting a batch", () => {
  for (const value of [null, "null", "invalid"]) {
    expect(latestHomeBatch([project], restoreHomeBatch(value, [project], 10))).toBeNull();
  }
  const batch = restoreHomeBatch(raw, [], 10);
  expect(latestHomeBatch([{ ...project, taskId: "other" }], batch)).toBeNull();
  expect(latestHomeBatch([{ ...project, status: "processing" }], batch)).toBeNull();
});
