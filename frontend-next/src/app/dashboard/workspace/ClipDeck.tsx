"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight, Download, Ellipsis, RotateCw } from "lucide-react";
import { invalidateDirectMediaUrl, useDirectMediaUrl } from "@/lib/directMedia";
import { apiPath } from "@/lib/apiBase";
import { cleanClipTitle } from "@/lib/clipPostCopy";
import ClipThumbnail from "@/components/dashboard/ClipThumbnail";
import Wave from "@/app/edit/studio/Wave";
import type { Clip } from "@/types";
import s from "./workspace.module.css";

function Player({ clip, retry }: { clip: Clip; retry: () => void }) {
  const [failed, setFailed] = useState(false);
  const ticket = useDirectMediaUrl(clip.clip_id);
  const src = ticket || (!clip.clip_id && clip.download_url
    ? (/^https?:/.test(clip.download_url) ? clip.download_url : apiPath(clip.download_url))
    : undefined);
  if (failed || (!src && !clip.clip_id)) return (
    <button className={s.retryVideo} onClick={retry}><RotateCw size={16}/> Retry playback</button>
  );
  return <video aria-label="Play selected clip" controls playsInline preload="metadata" src={src || undefined}
    onError={() => setFailed(true)} />;
}

export default function ClipDeck({ clips, total, progress, elapsed, download, inspect }: {
  clips: Clip[]; total: number; progress: number; elapsed: number;
  download: (clip: Clip) => void; inspect: (clip: Clip, index: number) => void;
}) {
  const [selection, setSelection] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const count = Math.max(1, clips.length, Math.min(4, total));
  const id = (index: number) => clips[index]?.clip_id || String(index);
  const indexes = Array.from({ length: count }, (_, i) => i);
  const selected = indexes.findIndex(i => id(i) === selection);
  const current = selected >= 0 ? selected : Math.min(count - 1, Number(selection) || 0);
  const clip = clips[current];
  const choose = (i: number) => setSelection(id((i + count) % count));
  const behind = indexes.filter(i => i !== current);
  return <>
    <div className={s.deck}>
      <div className={s.phoneStack} data-multiple={count > 1} data-count={count}>
        {behind.map((i, depth) => (
          <button key={i} aria-label={clips[i] ? `Play clip ${i+1}` : `View clip ${i+1} rendering`}
            className={s.backCard} style={{ zIndex: count - depth,
              transform: `translateX(${(depth+1)*13}%) rotate(${(depth+1)*4}deg)` }}
            onClick={() => choose(i)}>
            {clips[i] ? <ClipThumbnail clip={clips[i]} className={s.cover}/> :
              <Wave card progress={progress} elapsedSeconds={elapsed} />}
          </button>
        ))}
        <div className={s.frontCard} style={{zIndex: count + 1}}>
          {clip ? <Player key={id(current) + ":" + attempt} clip={clip} retry={() => {
            invalidateDirectMediaUrl(clip.clip_id, false);
            setAttempt(n => n + 1);
          }}/> : <Wave card progress={progress} elapsedSeconds={elapsed}/>}
        </div>
      </div>
    </div>
    <div className={s.deckTools}>
      {count > 1 && <>
        <button aria-label="Previous clip" onClick={() => choose(current - 1)}><ChevronLeft size={18}/></button>
        <span aria-live="polite">{current + 1} / {count}</span>
        <button aria-label="Next clip" onClick={() => choose(current + 1)}><ChevronRight size={18}/></button>
      </>}
      {clip ? <>
        <button className={s.clipTitle} onClick={() => inspect(clip, current)}>
          <span>{cleanClipTitle(clip, current)}</span><Ellipsis size={16}/>
        </button>
        <button aria-label={`Download clip ${current + 1}`} onClick={() => download(clip)}><Download size={17}/></button>
      </> : <span>Rendering · {clips.length} of {count} ready</span>}
    </div>
  </>;
}
