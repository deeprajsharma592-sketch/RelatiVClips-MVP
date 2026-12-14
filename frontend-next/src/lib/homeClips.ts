import type { StoredProject } from "./projectStorage";

export const HOME_DURATION = 30 * 60 * 1000;
export type HomeBatch = { taskId: string; expiresAt: number };

export function restoreHomeBatch(raw: string | null, projects: StoredProject[], now: number): HomeBatch | null {
  if (!raw) return null;
  try {
    const batch = JSON.parse(raw);
    if (typeof batch?.taskId === "string" && Number.isFinite(batch.expiresAt) && batch.expiresAt > now) {
      return batch;
    }
  } catch {
    // Older versions saved only the task ID.
    const project = projects.find(p => p.taskId === raw);
    if (project && project.createdAt + HOME_DURATION > now) {
      return { taskId: raw, expiresAt: project.createdAt + HOME_DURATION };
    }
  }
  return null;
}

export function latestHomeBatch(projects: StoredProject[], batch: HomeBatch | null) {
  if (!batch) return null;
  return projects.find(p => p.taskId === batch.taskId && p.status === "ready" && p.clips.length) ?? null;
}
