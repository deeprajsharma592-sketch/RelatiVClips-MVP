import { describe, expect, it } from "vitest";
import { groupFolders, type StoredProject } from "./projectStorage";
import { clipSourceLinks, folderSourceUrl, vaultSourceUrl } from "./vaultSource";

const video = "abCDEf_1234";
const url = "https://www.youtube.com/watch?v=" + video;
const project: StoredProject = {
  id: "one", taskId: "one", sourceVideoId: video, status: "ready",
  title: "Source", createdAt: 1, expiresAt: Infinity,
  clips: [{ clip_id: "first", start: 95.8 }] as StoredProject["clips"],
};

describe("Clip Vault source links", () => {
  it("opens the original video for a folder and the render start for each clip", () => {
    const links = clipSourceLinks([project]);
    expect(folderSourceUrl(project, links)).toBe(url);
    expect(links.get("first")).toBe(url + "&t=95s");
    expect(vaultSourceUrl(project, -1)).toBe(url);
    expect(folderSourceUrl({ ...project, clips: [] }, links)).toBeUndefined();
  });

  it("keeps each source in a mixed folder even for clips without task IDs", () => {
    const projects = [project, {
      ...project, id: "two", taskId: "two", folderTaskId: "one", sourceVideoId: "Z0123456789",
      clips: [{ ...project.clips[0], clip_id: "second", start: 0 }],
    }];
    const links = clipSourceLinks(projects);
    const [folder] = groupFolders(projects);
    expect(folder.clips).toHaveLength(2);
    expect(folderSourceUrl(folder, links)).toBeUndefined();
    expect(links.get("second")).toBe("https://www.youtube.com/watch?v=Z0123456789");
  });

  it("recovers older YouTube thumbnails and skips uploads and malformed IDs", () => {
    expect(vaultSourceUrl({ sourceThumbnailUrl: `https://img.youtube.com/vi/${video}/hqdefault.jpg` })).toBe(url);
    expect(vaultSourceUrl({ sourceThumbnailUrl: "/source-thumbnail/upload" })).toBeUndefined();
    expect(vaultSourceUrl({ sourceVideoId: video + "&bad" })).toBeUndefined();
    expect(vaultSourceUrl({ sourceThumbnailUrl: `https://example.com/vi/${video}/hqdefault.jpg` })).toBeUndefined();
  });
});
