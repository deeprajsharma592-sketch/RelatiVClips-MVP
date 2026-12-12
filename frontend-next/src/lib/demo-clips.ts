import demoClips from "@/data/demoClips.json";

export type DemoSource = {
  category: string;
  thumb: string;
  id: string;
  title: string;
  shortTitle: string;
  url: string;
  durationS: number;
  durationLabel: string;
  clipCount: number;
};

export type DemoClip = {
  id: string;
  sourceId: string;
  sourceTitle: string;
  sourceShortTitle: string;
  sourceUrl: string;
  position: number;
  index: number;
  title: string;
  hook: string | null;
  durationS: number;
  durationLabel: string;
  startS: number;
  startLabel: string;
  endS: number;
  endLabel: string;
  thumb: string;
  videoUrl?: string;
};

export type DemoSourceWithClips = DemoSource & {
  clips: DemoClip[];
};

type DemoData = {
  sources: DemoSource[];
  clips: DemoClip[];
};

const DEFAULT_DEMO_MEDIA_BASE = "https://media.relativclips.com";

export function getDemoMediaBase(override?: string): string {
  return (
    override?.trim() ||
    process.env.NEXT_PUBLIC_DEMO_MEDIA_BASE?.trim() ||
    DEFAULT_DEMO_MEDIA_BASE
  ).replace(/\/+$/, "");
}

export function clipVideoUrl(clip: Pick<DemoClip, "id" | "sourceId" | "videoUrl">, baseOverride?: string): string {
  return clip.videoUrl || `${getDemoMediaBase(baseOverride)}/demo/${clip.sourceId}/${clip.id}.preview.mp4`;
}

const DATA = demoClips as DemoData;

export const DEMO_CLIPS: DemoClip[] = DATA.clips.filter((clip) => Boolean(clip.thumb));

export const DEMO_SOURCES: DemoSourceWithClips[] = DATA.sources
  .map((source) => ({
    ...source,
    clips: DEMO_CLIPS.filter((clip) => clip.sourceId === source.id),
  }))
  .filter((source) => source.clips.length > 0);

export const DEMO_CATEGORIES: string[] = Array.from(
  new Set(DEMO_SOURCES.map((source) => source.category).filter(Boolean)),
);

export function getDemoSource(id: string): DemoSourceWithClips | undefined {
  return DEMO_SOURCES.find((source) => source.id === id);
}

export function clipCountLabel(count: number): string {
  return `${count} ${count === 1 ? "clip" : "clips"}`;
}

export function cutLabel(position: number): string {
  return `Cut ${String(position).padStart(2, "0")}`;
}
