"use client";

import { useEffect, useMemo, useState } from "react";
import { Plus, Search, Trash2, Clock3, CircleCheck, CircleAlert, Video } from "lucide-react";
import { type StoredProject, deleteProject, getClipCloudThumbnailUrl } from "@/lib/projectStorage";
import VaultSourceLink from "./VaultSourceLink";
import { folderSourceUrl } from "@/lib/vaultSource";
import ClipThumbnail from "@/components/dashboard/ClipThumbnail";
import { checkProcessingStatus } from "@/lib/api";

interface Props { ownerId?: string; sourceLinks: ReadonlyMap<string, string>; projects: StoredProject[]; onSelectProject: (id: string) => void; onRefresh: () => void; onNewClip: () => void }

function ProjectThumbnail({ project }: { project: StoredProject }) {
  const { taskId, sourceThumbnailUrl, clips } = project;
  const clipThumb = clips?.find((c) => Boolean(getClipCloudThumbnailUrl(c) || c.thumbnail_url || c.clip_id));
  const cloudClipThumb = getClipCloudThumbnailUrl(clipThumb);
  const isHttpSource = Boolean(sourceThumbnailUrl && /^https?:\/\//i.test(sourceThumbnailUrl));

  const [recovered, setRecovered] = useState<{ taskId: string; url: string }>();
  useEffect(() => {
    if (sourceThumbnailUrl || cloudClipThumb || !taskId) return;
    let current = true;
    void checkProcessingStatus(taskId).then(({ source_thumbnail_url }) => {
      if (current && source_thumbnail_url) setRecovered({ taskId, url: source_thumbnail_url });
    }).catch(() => {});
    return () => { current = false; };
  }, [taskId, sourceThumbnailUrl, cloudClipThumb]);

  const url =
    (isHttpSource ? sourceThumbnailUrl : undefined) ||
    cloudClipThumb ||
    sourceThumbnailUrl ||
    (recovered?.taskId === taskId ? recovered?.url : undefined) ||
    (taskId ? `/source-thumbnail/${encodeURIComponent(taskId)}` : undefined);

  return (
    <ClipThumbnail
      clip={clipThumb}
      sourceUrl={url}
      className="absolute inset-0 h-full w-full object-contain transition duration-500 group-hover:scale-[1.03]"
    />
  );
}

export default function ProjectsView({ ownerId, projects, sourceLinks, onSelectProject, onRefresh, onNewClip }: Props) {
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<"all" | "ready" | "processing">("all");
  const visible = useMemo(() => projects.filter((project) => {
    const statusMatches = tab === "all" || project.status === tab;
    return statusMatches && (project.title || "").toLowerCase().includes(query.toLowerCase());
  }), [projects, query, tab]);

  const remove = (event: React.MouseEvent, id: string) => {
    event.stopPropagation();
    if (window.confirm("Delete this project and remove it from this device?")) { deleteProject(id, ownerId); onRefresh(); }
  };

  return (
    <div className="space-y-8 pb-16">
      <div className="flex flex-col gap-5 border-b border-[#141519]/10 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div><h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#141519]">Clip Vault</h1><p className="mt-1 text-xs text-[#666E7D]">Every source, cut and export from this workspace.</p></div>
        <label className="flex h-9 w-full items-center gap-2 rounded-md border border-[#141519]/10 bg-white px-3 sm:w-64">
          <Search size={14} className="text-[#666E7D]" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search projects" className="w-full bg-transparent text-xs text-[#141519] outline-none placeholder:text-[#8A919E]" />
        </label>
      </div>

      <div className="flex items-center gap-7 border-b border-[#141519]/10 text-sm">
        {(["all", "ready", "processing"] as const).map((item) => <button key={item} onClick={() => setTab(item)} className={`relative pb-3 capitalize ${tab === item ? "text-[#141519] after:absolute after:inset-x-0 after:-bottom-px after:h-px after:bg-[#2546D8]" : "text-[#666E7D] hover:text-[#141519]"}`}>{item === "all" ? "All" : item}</button>)}
      </div>

      <section className="space-y-3">
        <div className="flex items-center justify-between"><h2 className="text-sm font-medium text-[#4B5260]">Source videos <span className="text-[#666E7D]">{visible.length}</span></h2><span className="text-[11px] text-[#666E7D]">7-day media vault</span></div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <button onClick={onNewClip} className="grid min-h-52 place-items-center rounded-xl border border-dashed border-[#141519]/20 bg-[#FAF8F3] text-[#4B5260] transition hover:border-[#2546D8]/50 hover:bg-[#F5F7FF] hover:text-[#141519]">
            <span className="text-center"><Plus size={22} className="mx-auto mb-2" /><b className="block text-xs font-medium">Start a new project</b><small className="mt-1 block text-[10px] text-[#666E7D]">YouTube link or local video</small></span>
          </button>
          {visible.map((project) => {
            const StateIcon = project.status === "ready" ? CircleCheck : project.status === "failed" ? CircleAlert : Clock3;
            return (
              <article key={project.id} className="group relative overflow-hidden rounded-xl border border-[#141519]/10 bg-white shadow-[0_1px_2px_rgba(20,21,25,0.04)] transition hover:border-[#141519]/25 hover:shadow-[0_10px_28px_rgba(20,21,25,0.08)]">
                <button type="button" aria-label={`Open ${project.title}`} onClick={() => onSelectProject(project.id)} className="absolute inset-0 z-10 cursor-pointer rounded-xl focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-[#2546D8]" />
                <div className="relative aspect-video overflow-hidden bg-[#EDE8DD]"><div className="grid h-full place-items-center text-[#8A919E]"><Video size={28} /></div><ProjectThumbnail project={project} /><span className="absolute left-2 top-2 flex items-center gap-1 rounded-full bg-[#141519]/85 px-2 py-1 text-[10px] font-medium text-white backdrop-blur-sm"><StateIcon size={11} />{project.status}</span>{(project.clips?.length || 0) > 0 && <span className="absolute bottom-2 right-2 rounded bg-black/75 px-2 py-1 text-[10px] font-medium text-white">{project.clips.length} {project.clips.length === 1 ? "clip" : "clips"}</span>}</div>
                <div className="flex items-start justify-between gap-3 p-3"><div className="min-w-0"><h3 className="truncate text-xs font-semibold text-[#141519]">{project.title}</h3><p className="mt-1 text-[10px] text-[#666E7D]">{project.clips?.length || 0} clips · {new Date(project.createdAt).toLocaleDateString()}</p>
                  <VaultSourceLink href={folderSourceUrl(project, sourceLinks)} />
                </div><button onClick={(event) => remove(event, project.id)} aria-label="Delete project" className="relative z-20 text-[#8A919E] opacity-0 transition hover:text-rose-600 focus-visible:opacity-100 group-hover:opacity-100"><Trash2 size={14} /></button></div>
              </article>
            );
          })}
        </div>
        {visible.length === 0 && projects.length > 0 && <p className="py-8 text-center text-xs text-[#666E7D]">No projects match this view.</p>}
      </section>
    </div>
  );
}
