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

  it("leaves other pages on a safe placeholder path until they are curated", () => {
    const creators = getUseCase("creators");
    expect(creators).toBeDefined();
    if (!creators) return;
    expect(resolveUseCaseDemos(creators.demos).every((demo) => demo.isPlaceholder)).toBe(true);
  });
});
