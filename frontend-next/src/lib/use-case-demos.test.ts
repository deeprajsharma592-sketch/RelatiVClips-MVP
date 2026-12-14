import { describe, expect, it } from "vitest";
import { DEMO_CLIPS } from "./demo-clips";
import { resolveUseCaseDemo, resolveUseCaseDemos } from "./use-case-demos";
import { USE_CASES, getUseCase } from "./useCases";

describe("use-case demo references", () => {
  it("resolves every clip reference against the curated demo library", () => {
    for (const useCase of USE_CASES) {
      for (const [index, demo] of useCase.demos.entries()) {
        if (!demo.clipId) continue;
        const view = resolveUseCaseDemo(demo, index);
        expect(view.isPlaceholder, `${useCase.slug}: ${demo.clipId}`).toBe(false);
        expect(view.poster).toMatch(/^\/demo\/[^/]+\/[^/]+\.jpg$/);
        expect(view.videoUrl).toContain(`/demo/${view.sourceId}/${view.key}.preview.mp4`);
        expect(view.sourceHref).toBe(`/demos/${view.sourceId}`);
        expect(view.title.length).toBeGreaterThan(0);
        expect(view.sourceTitle.length).toBeGreaterThan(0);
      }
    }
  });

  it("keeps sourceId and clipId from different videos from matching", () => {
    const demo = {
      tag: "Mismatch",
      sourceId: "E9P8rXGnzHc",
      clipId: DEMO_CLIPS[0].id,
    };
    expect(resolveUseCaseDemo(demo, 0).isPlaceholder).toBe(true);
  });

  it("publishes three real, unique clips on media & entertainment", () => {
    const useCase = getUseCase("media-entertainment");
    expect(useCase).toBeDefined();
    if (!useCase) return;

    const views = resolveUseCaseDemos(useCase.demos);
    expect(views).toHaveLength(3);
    expect(views.every((demo) => !demo.isPlaceholder)).toBe(true);
    expect(new Set(views.map((demo) => demo.key)).size).toBe(3);
    expect(views.every((demo) => demo.videoUrl.endsWith(".preview.mp4"))).toBe(true);
    expect(views.every((demo) => demo.clipCount > 0)).toBe(true);
  });

  it("publishes three real, unique clips on creators and livestreamers", () => {
    for (const slug of ["creators", "livestreamers"] as const) {
      const useCase = getUseCase(slug);
      expect(useCase, slug).toBeDefined();
      if (!useCase) continue;

      const views = resolveUseCaseDemos(useCase.demos);
      expect(views, slug).toHaveLength(3);
      expect(views.every((demo) => !demo.isPlaceholder), slug).toBe(true);
      expect(new Set(views.map((demo) => demo.key)).size, slug).toBe(3);
      expect(views.every((demo) => demo.clipCount > 0), slug).toBe(true);
    }
  });

  it("publishes two real clips plus one honest placeholder on podcasters", () => {
    const useCase = getUseCase("podcasters");
    expect(useCase).toBeDefined();
    if (!useCase) return;

    const views = resolveUseCaseDemos(useCase.demos);
    expect(views).toHaveLength(3);
    expect(views.filter((demo) => !demo.isPlaceholder)).toHaveLength(2);
    expect(views.filter((demo) => demo.isPlaceholder)).toHaveLength(1);
    expect(views[0].sourceId).toBe("xGoQcOIONVs");
    expect(views[1].sourceId).toBe("NQ6gWHMvna8");
    expect(views[2].isPlaceholder).toBe(true);
  });

  it("publishes three real, unique clips on every other curated page", () => {
    for (const slug of [
      "media-entertainment",
      "creators",
      "livestreamers",
      "advertisers",
      "real-estate",
      "agencies",
      "church",
      "marketers",
      "ecommerce",
    ] as const) {
      const useCase = getUseCase(slug);
      expect(useCase, slug).toBeDefined();
      if (!useCase) continue;

      const views = resolveUseCaseDemos(useCase.demos);
      expect(views, slug).toHaveLength(3);
      expect(views.every((demo) => !demo.isPlaceholder), slug).toBe(true);
      expect(new Set(views.map((demo) => demo.key)).size, slug).toBe(3);
      expect(views.every((demo) => demo.clipCount > 0), slug).toBe(true);
    }
  });
});
