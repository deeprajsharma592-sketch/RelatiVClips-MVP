import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

export default function PreviewTimeline({video, duration, start, end, file, onSeek}: {
  video: RefObject<HTMLVideoElement | null>;
  duration: number;
  start: number;
  end: number;
  file: File | null;
  onSeek: (time:number) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [position,setPosition] = useState(0);
  useEffect(() => {
    const player = video.current;
    const ctx = canvas.current?.getContext("2d");
    if (!player || !ctx) return;
    const update = () => setPosition(player.currentTime);
    const sampler = document.createElement("video");
    sampler.muted = true;
    sampler.playsInline = true;
    const url = file ? URL.createObjectURL(file) : player.currentSrc;
    let index = 0;
    const count = 16;
    const width = ctx.canvas.width/count;
    const height = ctx.canvas.height;
    const seek = () => { sampler.currentTime = (index+.5)*duration/count; };
    sampler.onloadedmetadata = seek;
    sampler.onseeked = () => {
      if (!sampler.videoWidth) return;
      const scale = Math.max(width/sampler.videoWidth,height/sampler.videoHeight);
      const w = width/scale, h = height/scale;
      ctx.drawImage(sampler,(sampler.videoWidth-w)/2,(sampler.videoHeight-h)/2,w,h,index*width,0,width,height);
      if (++index<count) seek();
    };
    ctx.clearRect(0,0,ctx.canvas.width,height);
    sampler.src = url;
    player.addEventListener("timeupdate",update);
    return () => {
      player.removeEventListener("timeupdate",update);
      sampler.onloadedmetadata = sampler.onseeked = null;
      sampler.removeAttribute("src");
      sampler.load();
      if (file) URL.revokeObjectURL(url);
    };
  },[file,duration,video]);
  const percent = (t:number) => Math.min(100,t/duration*100)+"%";
  return <div className="space-y-2">
    <div className="flex justify-between text-xs text-zinc-400">
      <span>Timeline</span><span>{position.toFixed(1)}s / {duration.toFixed(1)}s</span>
    </div>
    <div className="relative h-16 overflow-hidden rounded-lg bg-[var(--surface-hover)] focus-within:ring-2 focus-within:ring-white">
      <canvas ref={canvas} width={1600} height={128} className="h-full w-full"/>
      <div className="absolute inset-y-0 rounded border-2 border-[var(--accent)] shadow-[0_0_0_2000px_#000a]" style={{left:percent(start),width:percent(end-start)}}/>
      <div className="absolute inset-y-0 w-0.5 bg-white shadow" style={{left:percent(position)}}/>
      <input aria-label="Seek video" type="range" min={0} max={duration} step={.01} value={position} className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0" onChange={e=>{
        const t=+e.target.value;
        setPosition(t);
        onSeek(t);
      }}/>
    </div>
  </div>;
}
