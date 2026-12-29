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
      className="absolute inset-0 h-full w-full object-contain transition duration-500 group-hover:scale-[1.03] motion-reduce:transition-none motion-reduce:group-hover:scale-100"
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
      <div className="flex flex-col gap-5 border-b border-[#F2EFE9]/[0.08] pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div><h1 className="text-2xl font-semibold tracking-[-0.03em] text-[#F2EFE9]">Clip Vault</h1><p className="mt-1 text-xs text-[#F2EFE9]/[0.62]">Every source, cut and export from this workspace.</p></div>
        <label className="flex h-9 w-full items-center gap-2 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#15171C] px-3 transition focus-within:border-[#4D74FF]/50 focus-within:bg-[#1D2028] sm:w-64">
          <Search size={14} className="text-[#F2EFE9]/45" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search projects" className="w-full bg-transparent text-xs text-[#F2EFE9] outline-none placeholder:text-[#F2EFE9]/40" />
        </label>
      </div>

      <div className="flex items-center gap-7 border-b border-[#F2EFE9]/[0.08] text-sm">
        {(["all", "ready", "processing"] as const).map((item) => <button key={item} onClick={() => setTab(item)} className={`relative rounded-sm pb-3 capitalize transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${tab === item ? "font-medium text-[#F2EFE9] after:absolute after:inset-x-0 after:-bottom-px after:h-[2px] after:bg-[#4D74FF]" : "text-[#F2EFE9]/[0.62] hover:text-[#F2EFE9]"}`}>{item === "all" ? "All" : item}</button>)}
      </div>

      <section className="space-y-3">
        <div className="flex items-center justify-between"><h2 className="text-sm font-medium text-[#F2EFE9]/80">Source videos <span className="ml-1 tabular-nums text-[#F2EFE9]/45">{visible.length}</span></h2><span className="text-[11px] tabular-nums text-[#F2EFE9]/45">7-day media vault</span></div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <button onClick={onNewClip} className="grid min-h-52 place-items-center rounded-xl border border-dashed border-[#F2EFE9]/[0.16] bg-[#15171C]/70 text-[#F2EFE9]/[0.62] transition hover:border-[#4D74FF]/50 hover:bg-[#4D74FF]/[0.08] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none">
            <span className="text-center"><Plus size={22} className="mx-auto mb-2" /><b className="block text-xs font-medium text-[#F2EFE9]">Start a new project</b><small className="mt-1 block text-[10px] text-[#F2EFE9]/45">YouTube link or local video</small></span>
          </button>
          {visible.map((project) => {
            const StateIcon = project.status === "ready" ? CircleCheck : project.status === "failed" ? CircleAlert : Clock3;
            const statusTone = project.status === "processing"
              ? "border-[#E8A849]/35 text-[#E8A849]"
              : project.status === "failed"
                ? "border-rose-400/35 text-rose-300"
                : "border-[#F2EFE9]/15 text-[#F2EFE9]";
            return (
              <article key={project.id} className="group relative overflow-hidden rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] shadow-[0_2px_10px_rgba(0,0,0,0.28)] transition hover:border-[#4D74FF]/40 hover:bg-[#1D2028]/75 hover:shadow-[0_12px_32px_rgba(0,0,0,0.45)] motion-reduce:transition-none">
                <button type="button" aria-label={`Open ${project.title}`} onClick={() => onSelectProject(project.id)} className="absolute inset-0 z-10 cursor-pointer rounded-xl focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-[#4D74FF]" />
                <div className="relative aspect-video overflow-hidden bg-[#0E0F12]"><div className="grid h-full place-items-center text-[#F2EFE9]/25"><Video size={28} /></div><ProjectThumbnail project={project} /><span className={`absolute left-2 top-2 flex items-center gap-1 rounded-full border bg-[#0E0F12]/85 px-2 py-0.5 text-[10px] font-medium backdrop-blur-sm ${statusTone}`}><StateIcon size={11} />{project.status}</span>{(project.clips?.length || 0) > 0 && <span className="absolute bottom-2 right-2 rounded-md border border-[#F2EFE9]/10 bg-[#0E0F12]/85 px-2 py-0.5 text-[10px] font-medium tabular-nums text-[#F2EFE9] backdrop-blur-sm">{project.clips.length} {project.clips.length === 1 ? "clip" : "clips"}</span>}</div>
                <div className="flex items-start justify-between gap-3 p-3"><div className="min-w-0"><h3 className="truncate text-xs font-semibold text-[#F2EFE9]">{project.title}</h3><p className="mt-1 text-[10px] tabular-nums text-[#F2EFE9]/[0.62]">{project.clips?.length || 0} clips · {new Date(project.createdAt).toLocaleDateString()}</p>
                  <VaultSourceLink href={folderSourceUrl(project, sourceLinks)} />
                </div><button onClick={(event) => remove(event, project.id)} aria-label="Delete project" className="relative z-20 rounded-md p-1 text-[#F2EFE9]/45 opacity-0 transition hover:bg-rose-500/15 hover:text-rose-400 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] group-hover:opacity-100"><Trash2 size={14} /></button></div>
              </article>
            );
          })}
        </div>
        {visible.length === 0 && projects.length > 0 && <p className="py-8 text-center text-xs text-[#F2EFE9]/[0.62]">No projects match this view.</p>}
      </section>
    </div>
  );
}
