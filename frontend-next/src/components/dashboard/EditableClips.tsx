"use client";

import { useMemo, useState } from "react";
import { Clapperboard, Clock3, Pencil, Search, Video } from "lucide-react";
import type { Clip } from "@/types";
import type { StoredProject } from "@/lib/projectStorage";
import ClipThumbnail from "@/components/dashboard/ClipThumbnail";

type EditableClip = {
  clip: Clip;
  index: number;
  projectId: string;
  projectTitle: string;
  createdAt: number;
};

function timecode(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const remaining = Math.floor(seconds % 60);
  return `${minutes}:${remaining.toString().padStart(2, "0")}`;
}

export default function EditableClips({
  projects,
  onEdit,
  onCreateClip,
}: {
  projects: StoredProject[];
  onEdit: (clip: Clip, index: number, projectId: string) => void;
  onCreateClip: () => void;
}) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<"newest" | "longest">("newest");

  const clips = useMemo(() => {
    const all: EditableClip[] = projects.flatMap((project) =>
      (project.clips || []).map((clip, index) => ({
        clip,
        index,
        projectId: project.id,
        projectTitle: project.title,
        createdAt: project.createdAt,
      })),
    );
    const needle = query.trim().toLowerCase();
    const filtered = needle
      ? all.filter(({ clip, projectTitle }) => `${clip.viral_title} ${clip.caption} ${projectTitle}`.toLowerCase().includes(needle))
      : all;
    return filtered.sort((a, b) => sort === "longest" ? b.clip.duration_s - a.clip.duration_s : b.createdAt - a.createdAt);
  }, [projects, query, sort]);

  return (
    <div className="pb-12">
      <header className="flex flex-col gap-5 border-b border-[#F2EFE9]/[0.08] pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Clapperboard className="size-5 text-[#4D74FF]" />
            <h2 className="text-2xl font-semibold tracking-[-0.03em] text-[#F2EFE9]">Editable clips</h2>
          </div>
          <p className="mt-1.5 max-w-lg text-xs leading-5 text-[#F2EFE9]/[0.62]">Choose a generated cut to adjust its timing, transcript, captions and framing.</p>
        </div>
        <div className="flex w-full gap-2 sm:w-auto">
          <label className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#15171C] px-3 transition focus-within:border-[#4D74FF]/50 focus-within:bg-[#1D2028] sm:w-64">
            <Search size={14} className="shrink-0 text-[#F2EFE9]/45" />
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search editable clips" className="min-w-0 flex-1 bg-transparent text-xs text-[#F2EFE9] outline-none placeholder:text-[#F2EFE9]/40" />
          </label>
          <select value={sort} onChange={(event) => setSort(event.target.value as "newest" | "longest")} className="h-9 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#15171C] px-3 text-xs text-[#F2EFE9]/80 outline-none transition hover:border-[#F2EFE9]/[0.16] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
            <option value="newest">Newest</option>
            <option value="longest">Longest</option>
          </select>
        </div>
      </header>

      {clips.length > 0 ? (
        <section className="mt-6 overflow-hidden rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C]">
          {clips.map(({ clip, index, projectId, projectTitle, createdAt }) => {
            return (
              <article key={`${projectId}-${clip.clip_id}`} className="group grid grid-cols-[76px_minmax(0,1fr)_auto] items-center gap-3 border-b border-[#F2EFE9]/[0.08] px-3 py-3 transition last:border-b-0 hover:bg-[#1D2028]/65 sm:grid-cols-[124px_minmax(0,1fr)_auto] sm:gap-5 sm:px-4 sm:py-3.5 motion-reduce:transition-none">
                <button type="button" onClick={() => onEdit(clip, index, projectId)} className="relative aspect-video overflow-hidden rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12] text-[#F2EFE9]/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
                  <span className="grid h-full place-items-center"><Video className="size-5" /></span>
                  <ClipThumbnail clip={clip} className="absolute inset-0 h-full w-full object-cover transition duration-300 group-hover:scale-[1.03] motion-reduce:transition-none motion-reduce:group-hover:scale-100" />
                  <span className="absolute right-1.5 bottom-1 rounded bg-[#0E0F12]/85 px-1.5 py-0.5 font-mono text-[9px] tabular-nums text-[#F2EFE9]">{timecode(clip.duration_s || 0)}</span>
                </button>

                <div className="min-w-0">
                  <button type="button" onClick={() => onEdit(clip, index, projectId)} className="block max-w-full truncate rounded text-left text-sm font-medium text-[#F2EFE9] transition hover:text-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
                    {clip.viral_title || `Clip ${index + 1}`}
                  </button>
                  <p className="mt-1 truncate text-[11px] text-[#F2EFE9]/[0.62]">{projectTitle}</p>
                  <div className="mt-2 hidden items-center gap-3 text-[10px] tabular-nums text-[#F2EFE9]/45 sm:flex">
                    <span className="flex items-center gap-1"><Clock3 className="size-3" />{new Date(createdAt).toLocaleDateString()}</span>
                    <span>{clip.caption_words?.length || 0} timed words</span>
                    <span>{clip.file_size_mb?.toFixed(1) || "0.0"} MB</span>
                  </div>
                </div>

                <button type="button" onClick={() => onEdit(clip, index, projectId)} className="flex h-9 items-center gap-2 rounded-lg border border-[#4D74FF]/35 bg-[#4D74FF]/[0.14] px-3 text-[11px] font-semibold text-[#F2EFE9] transition hover:border-[#4D74FF] hover:bg-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] sm:px-4 motion-reduce:transition-none">
                  <Pencil className="size-3.5" /><span className="hidden sm:inline">Edit clip</span><span className="sm:hidden">Edit</span>
                </button>
              </article>
            );
          })}
        </section>
      ) : (
        <section className="mt-8 rounded-xl border border-dashed border-[#F2EFE9]/[0.16] bg-[#15171C] px-6 py-14 text-center">
          <Clapperboard className="mx-auto size-7 text-[#F2EFE9]/35" />
          <h2 className="mt-4 text-sm font-medium text-[#F2EFE9]">{query ? "No clips match that search" : "No editable clips yet"}</h2>
          <p className="mx-auto mt-1.5 max-w-sm text-xs leading-5 text-[#F2EFE9]/[0.62]">{query ? "Try another title, caption, or project name." : "Generate a clip first. Every completed cut will appear here automatically."}</p>
          {!query && <button type="button" onClick={onCreateClip} className="mt-5 h-9 rounded-lg bg-[#4D74FF] px-4 text-xs font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none">Create your first clip</button>}
        </section>
      )}
    </div>
  );
}
