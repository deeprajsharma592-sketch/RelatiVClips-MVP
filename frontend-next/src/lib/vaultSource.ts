import type { StoredProject } from "./projectStorage";

type Source = Pick<StoredProject, "sourceVideoId" | "sourceThumbnailUrl">;

export function vaultSourceUrl(source?: Source, start?: number): string | undefined {
  // Older local projects may only have the YouTube preview image.
  const id = source?.sourceVideoId || source?.sourceThumbnailUrl?.match(
    /^https:\/\/(?:img\.youtube\.com|i\.ytimg\.com)\/vi(?:_webp)?\/([\w-]{11})\//i,
  )?.[1];
  if (!id || !/^[\w-]{11}$/.test(id)) return;
  const seconds = Math.floor(start ?? 0);
  const time = Number.isSafeInteger(seconds) && seconds > 0 ? `&t=${seconds}s` : "";
  return `https://www.youtube.com/watch?v=${id}${time}`;
}

// Resolve before grouping. A folder can contain renders from several videos.
export function clipSourceLinks(projects: StoredProject[]) {
  const links = new Map<string, string>();
  for (const project of projects) {
    for (const clip of project.clips) {
      const url = vaultSourceUrl(project, clip.start);
      if (clip.clip_id && url) links.set(clip.clip_id, url);
    }
  }
  return links;
}


// A folder-wide link is only accurate when every clip shares one source.
export function folderSourceUrl(project: StoredProject, links: ReadonlyMap<string, string>) {
  const source = vaultSourceUrl(project);
  if (!source || !project.clips.length) return;
  return project.clips.every(clip => links.get(clip.clip_id) === vaultSourceUrl(project, clip.start))
    ? source : undefined;
}
