import { describe, expect, it, vi } from "vitest";
import { droppedVideo } from "./HomeMedia";

const file = new File(["video"], "clip.mp4", { type: "video/mp4" });
const library = {
  videos: [{ id: "my-clip", owner: "user", file, addedAt: 1 }],
  notice: "",
  save: vi.fn(),
};
function transfer(id: string, files: File[] = []) {
  return { getData: (key: string) => key === "application/x-relativ-video" ? id : "", files } as unknown as DataTransfer;
}

describe("Home video drops", () => {
  it("uses the browser file for a direct drop", () => {
    expect(droppedVideo(transfer("", [file]))).toBe(file);
  });
  it("resolves a thumbnail only through the current library", () => {
    expect(droppedVideo(transfer("my-clip"), library)).toBe(file);
    expect(droppedVideo(transfer("other-account", [file]), library)).toBeUndefined();
    expect(droppedVideo(transfer("my-clip"))).toBeUndefined();
  });
  it("does not create a file for plain text", () => {
    expect(droppedVideo(transfer(""), library)).toBeUndefined();
  });
});
