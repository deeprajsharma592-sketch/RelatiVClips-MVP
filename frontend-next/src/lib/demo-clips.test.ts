import { describe, expect, it } from "vitest";
import {
  DEMO_CATEGORIES,
  DEMO_CLIPS,
  DEMO_SOURCES,
  clipCountLabel,
  clipVideoUrl,
  cutLabel,
  getDemoSource,
} from "./demo-clips";

describe("demo-clips", () => {
  it("groups playable clips under each non-empty source", () => {
    expect(DEMO_SOURCES.length).toBeGreaterThan(0);
    for (const source of DEMO_SOURCES) {
      expect(source.clips.length).toBeGreaterThan(0);
      expect(source.clips.every((clip) => clip.sourceId === source.id)).toBe(true);
    }
    expect(DEMO_CLIPS.length).toBe(
      DEMO_SOURCES.reduce((sum, source) => sum + source.clips.length, 0),
    );
  });

  it("extracts unique non-empty categories matching sources", () => {
    expect(DEMO_CATEGORIES.length).toBeGreaterThan(0);
    expect(new Set(DEMO_CATEGORIES).size).toBe(DEMO_CATEGORIES.length);
  });

  it("looks up sources by id cleanly", () => {
    const first = DEMO_SOURCES[0];
    expect(getDemoSource(first.id)?.title).toBe(first.title);
    expect(getDemoSource("nonexistent-id")).toBeUndefined();
  });

  it("builds Cloudflare R2 playback URLs unless clip overrides videoUrl", () => {
    const clip = DEMO_CLIPS[0];
    expect(clipVideoUrl(clip, "https://media.relativclips.com/")).toBe(
      `https://media.relativclips.com/demo/${clip.sourceId}/${clip.id}.preview.mp4`,
    );
    expect(
      clipVideoUrl({
        ...clip,
        videoUrl: "https://cdn.example.com/custom.mp4",
      }),
    ).toBe("https://cdn.example.com/custom.mp4");
  });

  it("formats clip counts and cut labels", () => {
    expect(clipCountLabel(1)).toBe("1 clip");
    expect(clipCountLabel(10)).toBe("10 clips");
    expect(cutLabel(3)).toBe("Cut 03");
    expect(cutLabel(10)).toBe("Cut 10");
  });
});
