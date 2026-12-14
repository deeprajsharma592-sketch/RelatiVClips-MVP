import { DEMO_CLIPS, clipVideoUrl, getDemoSource } from "@/lib/demo-clips";
import type { UseCaseDemo } from "@/lib/useCases";

/**
 * Server-safe view model for a use-case demo card.
 *
 * Placeholder demos stay as gradients until a real curated clip is attached.
 * Real demos reference an existing entry in the /demos library by clip id, so
 * the use-case pages never fork or duplicate the creator/video selection.
 */
export type UseCaseDemoView = {
  key: string;
  tag: string;
  title: string;
  sourceTitle: string;
  sourceShortTitle: string;
  sourceId: string;
  category: string;
  durationLabel: string;
  sourceDurationLabel: string;
  clipCount: number;
  poster: string;
  videoUrl: string;
  sourceHref: string;
  gradient: string;
  isPlaceholder: boolean;
  index: number;
};

const FALLBACK_GRADIENT =
  "linear-gradient(135deg, #1E3A8A 0%, #2546D8 48%, #7C3AED 100%)";

export function resolveUseCaseDemo(
  demo: UseCaseDemo,
  index: number,
): UseCaseDemoView {
  if (demo.clipId) {
    const clip = DEMO_CLIPS.find((item) => item.id === demo.clipId);
    const source = clip ? getDemoSource(clip.sourceId) : undefined;
    const sourceMatches = !demo.sourceId || demo.sourceId === clip?.sourceId;

    if (clip && source && sourceMatches) {
      return {
        key: clip.id,
        tag: demo.tag,
        title: clip.title,
        sourceTitle: source.title,
        sourceShortTitle: source.shortTitle,
        sourceId: source.id,
        category: source.category,
        durationLabel: clip.durationLabel,
        sourceDurationLabel: source.durationLabel,
        clipCount: source.clips.length,
        poster: clip.thumb,
        videoUrl: clipVideoUrl(clip),
        sourceHref: `/demos/${source.id}`,
        gradient: demo.gradient ?? FALLBACK_GRADIENT,
        isPlaceholder: false,
        index,
      };
    }
  }

  return {
    key: `placeholder-${index}`,
    tag: demo.tag,
    title: demo.title ?? "Demo slot",
    sourceTitle: demo.source ?? "",
    sourceShortTitle: demo.source ?? "",
    sourceId: "",
    category: "",
    durationLabel: "",
    sourceDurationLabel: "",
    clipCount: 0,
    poster: "",
    videoUrl: "",
    sourceHref: "",
    gradient: demo.gradient ?? FALLBACK_GRADIENT,
    isPlaceholder: true,
    index,
  };
}

export function resolveUseCaseDemos(demos: UseCaseDemo[]): UseCaseDemoView[] {
  return demos.map((demo, index) => resolveUseCaseDemo(demo, index));
}
