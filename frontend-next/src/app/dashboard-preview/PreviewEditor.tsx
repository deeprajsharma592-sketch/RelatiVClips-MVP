import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Film } from "lucide-react";
import PreviewTimeline from "./PreviewTimeline";
import { cloudWipe } from "@/components/dashboard/cloudWipe";

export type PreviewDraft = {file:File|null; brief:string; mode:string};

export default function PreviewEditor({draft, exit}:{draft:PreviewDraft;exit:()=>void}) {
  const video = useRef<HTMLVideoElement>(null);
  const [file,setFile] = useState(draft.file);
  const [duration,setDuration] = useState(0);
  const [start,setStart] = useState(0);
  const [end,setEnd] = useState(0);
  useEffect(() => {
    const player = video.current!;
    if (!file) return;
    const url = URL.createObjectURL(file);
    player.src = url;
    return () => { player.pause(); URL.revokeObjectURL(url); };
  }, [file]);
  return <section data-preview-editor className="fixed inset-0 z-50 overflow-auto bg-[var(--canvas)] text-zinc-100 p-5 sm:p-9">
    <div className="mx-auto max-w-5xl space-y-4">
      <button autoFocus className="flex items-center gap-2 cursor-pointer text-[var(--accent)]" onClick={() => void cloudWipe(exit)}><ArrowLeft size={18}/> Dashboard</button>
      <h1 className="text-2xl font-semibold">{draft.mode === "faceless" ? "Faceless documentary" : draft.mode === "clip" ? "Clip a video" : "Talking head editor"}</h1>
      <video className="w-full max-h-[50svh] rounded-xl bg-black" ref={video} controls playsInline
        src={file ? undefined : "/feature-demos/perspective.mp4"}
        onLoadedMetadata={e => {setDuration(e.currentTarget.duration); setStart(0); setEnd(e.currentTarget.duration);}}
        onPlay={e => {if (e.currentTarget.currentTime < start || e.currentTarget.currentTime >= end) e.currentTarget.currentTime=start;}}
        onTimeUpdate={e => {if(e.currentTarget.currentTime >= end) e.currentTarget.pause();}}/>
      <label className="flex items-center gap-2 text-sm cursor-pointer"><Film size={17}/>{file?.name ?? "Sample video"} · Replace video<input className="sr-only" type="file" accept="video/*" onChange={e=>{const next=e.target.files?.[0];if(next){setDuration(0);setFile(next);}}}/></label>
      {Number.isFinite(duration) && duration>0 && <div className="grid gap-2 text-sm tabular-nums">
        <PreviewTimeline onSeek={time => { if (video.current) video.current.currentTime = time; }} video={video} file={file} start={start} end={end} duration={duration}/>
        <label>Start · {start.toFixed(1)}s<input className="w-full accent-[var(--accent)]" type="range" step=".1" min="0" max={duration} value={start} onChange={e=>{const next=Math.max(0,Math.min(+e.target.value,end-.1));setStart(next);video.current!.currentTime=next;}}/></label>
        <label>End · {end.toFixed(1)}s<input className="w-full accent-[var(--accent)]" type="range" step=".1" min="0" max={duration} value={end} onChange={e=>{const next=Math.min(duration,Math.max(+e.target.value,start+.1));setEnd(next);video.current!.currentTime=next;}}/></label>
      </div>}
      <textarea className="w-full rounded-xl border border-white/20 bg-white/5 p-4" aria-label="Edit notes" placeholder="Edit notes" defaultValue={draft.brief}/>
      <p className="text-xs text-zinc-400">Local preview · Play and trim only. No upload, AI processing or export.</p>
    </div>
  </section>;
}
