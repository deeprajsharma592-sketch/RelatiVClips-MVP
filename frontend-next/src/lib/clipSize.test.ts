import { afterEach, expect, it, vi } from "vitest";
import { submitYouTubeUrl } from "./api";
import { clipSizes, parseClipRatio } from "./clipSize";
import { getYouTubeThumbnailFallback } from "./youtube";

afterEach(() => vi.unstubAllGlobals());

it.each(Object.keys(clipSizes))("submits the selected %s export size", async (size) => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ task_id: "test" }));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://youtu.be/abcdefghijk", { aspectRatio: parseClipRatio(size) });
  expect(JSON.parse(fetch.mock.calls[0][1].body).aspect_ratio).toBe(size);
});

it("ignores invalid ratio query parameters", () => {
  for (const value of [null, "3:2", "constructor"]) expect(parseClipRatio(value)).toBeUndefined();
});

it("uses the submitted video ID for the preview thumbnail", () => {
  expect(getYouTubeThumbnailFallback("https://youtube.com/live/abcdefghijk?t=30"))
    .toBe("https://img.youtube.com/vi/abcdefghijk/hqdefault.jpg");
});
