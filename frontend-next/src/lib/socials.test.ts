import { afterEach, describe, expect, it, vi } from "vitest";
import { immediateClipUrl } from "./socials";

describe("immediate clip upload on legacy servers", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("refreshes the selected clip without taking another clip's URL", async () => {
    vi.stubGlobal("window", {});
    const clips = [
      { clip_id: "first", storage_url: "https://media.example/other.mp4" },
      { clip_id: "second", storage_url: "https://media.example/second.mp4?sig=fresh" },
    ];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ projects: [{ clips }] })));
    expect(await immediateClipUrl("second", "https://media.example/expired")).toBe(clips[1].storage_url);
  });

  it("keeps HTTPS fallback links and excludes local paths and oversized links", async () => {
    vi.stubGlobal("window", undefined);
    expect(await immediateClipUrl("cut", "https://media.example/cut.mp4")).toBe("https://media.example/cut.mp4");
    expect(await immediateClipUrl("cut", "/download/cut")).toBeUndefined();
    expect(await immediateClipUrl("cut", "https://media.example/" + "a".repeat(1000))).toBeUndefined();
  });
});
