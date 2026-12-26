import { describe, expect, it } from "vitest";
import {
  extractYouTubeVideoId,
  getYouTubeThumbnail,
  getYouTubeThumbnailFallback,
  isValidYouTubeUrl,
  normalizeYouTubeUrl,
} from "./youtube";

describe("youtube URL parsing", () => {
  it.each([
    ["https://www.youtube.com/live/iqaqNA77Vj0?si=rDLvi6OBAT9sWmmq", "iqaqNA77Vj0"],
    ["https://youtube.com/live/iqaqNA77Vj0", "iqaqNA77Vj0"],
    ["https://www.youtube.com/live/iqaqNA77Vj0/?feature=share", "iqaqNA77Vj0"],
    ["https://m.youtube.com/live/iqaqNA77Vj0", "iqaqNA77Vj0"],
    ["https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"],
    ["https://www.youtube.com/watch?list=PL123&v=dQw4w9WgXcQ", "dQw4w9WgXcQ"],
    ["https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"],
    ["https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"],
    ["https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"],
    ["https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"],
    ["youtube.com/live/iqaqNA77Vj0", "iqaqNA77Vj0"],
  ])("accepts and extracts %s -> %s", (raw, expectedId) => {
    expect(isValidYouTubeUrl(raw)).toBe(true);
    expect(normalizeYouTubeUrl(raw)).toMatch(/^https?:\/\//);
    expect(extractYouTubeVideoId(raw)).toBe(expectedId);
    expect(getYouTubeThumbnail(raw)).toBe(`https://img.youtube.com/vi/${expectedId}/maxresdefault.jpg`);
    expect(getYouTubeThumbnailFallback(raw)).toBe(`https://img.youtube.com/vi/${expectedId}/hqdefault.jpg`);
  });

  it.each([
    "",
    "   ",
    "https://www.youtube.com/@IShowSpeed",
    "https://www.youtube.com/live/shortid",
    "https://www.youtube.com/live/iqaqNA77Vj0_EXTRA",
    "https://evil.com/live/iqaqNA77Vj0",
    "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
    "javascript:youtube.com/live/iqaqNA77Vj0",
  ])("rejects invalid or spoofed input %s", (raw) => {
    expect(isValidYouTubeUrl(raw)).toBe(false);
    expect(normalizeYouTubeUrl(raw)).toBeNull();
  });

  it("extracts video IDs from legacy prefixed labels", () => {
    expect(extractYouTubeVideoId("YouTube [universal]: https://www.youtube.com/live/iqaqNA77Vj0?si=xyz"))
      .toBe("iqaqNA77Vj0");
  });
});
