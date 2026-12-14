import type { StoredProject } from "./projectStorage";

// Keep batches separate here, even when the Vault groups them into one folder.
export function latestHomeBatch(
  projects: StoredProject[],
  vaultTaskIds: ReadonlySet<string>,
  lastCompletedTaskId: string | null,
) {
  let latest: StoredProject | null = null;
  for (const project of projects) {
    if (!project.taskId || project.status !== "ready" || !project.clips.length) continue;
    if (project.taskId !== lastCompletedTaskId && !vaultTaskIds.has(project.taskId)) continue;
    if (!latest || project.createdAt > latest.createdAt) latest = project;
  }
  return latest;
}
