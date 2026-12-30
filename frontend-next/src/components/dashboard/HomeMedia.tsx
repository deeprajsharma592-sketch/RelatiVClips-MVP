"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, UploadCloud, X, AudioLines } from "lucide-react";
import { accessAssets, listAssets, maxFileSize, type Asset } from "@/lib/assetLibrary";
import { formatTime } from "@/lib/sourceRange";
import styles from "./HomeMedia.module.css";

const transferType = "application/x-relativ-video";
const examples = ["caption", "togi-1", "perspective", "togi-2", "last-thought", "togi-3"];

async function demoAssets(signal: AbortSignal) {
  return Promise.all(examples.map(async id => {
    const res = await fetch("/feature-demos/" + id + ".mp4", {signal});
    if (!res.ok) throw new Error("Missing example");
    const file = new File([await res.blob()], id + ".mp4", {type:"video/mp4"});
    return {id, file, owner:"preview", addedAt:0};
  }));
}

export function useHomeMedia(owner?: string, preview = false) {
  const [videos, setVideos] = useState<Asset[]>([]);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!owner && !preview) return;
    const controller = new AbortController();
    const request = preview ? demoAssets(controller.signal) : listAssets(owner!);
    void request.then(items => {
      if (controller.signal.aborted) return;
      const next = items.filter(a => a.file.type.startsWith("video/"));
      setVideos(current => preview ? [...current.filter(v => v.addedAt), ...next] : next);
    }).catch(() => {
      if (!controller.signal.aborted) setNotice("Couldn’t load the media library.");
    });
    return () => controller.abort();
  }, [owner, preview]);

  async function save(files: File[]) {
    if (!owner && !preview) return;
    setNotice("");
    for (const file of files) {
      if (!file.type.startsWith("video/") || !file.size || file.size > maxFileSize) {
        setNotice("Library videos must be under 100 MB. Drop larger videos directly into the composer.");
        continue;
      }
      const asset = {id:crypto.randomUUID(), owner:owner ?? "preview", file, addedAt:Date.now()};
      try {
        if (!preview) await accessAssets("readwrite", store => store.add(asset));
        setVideos(current => [asset, ...current]);
      } catch { setNotice("Couldn’t save this video in the browser."); }
    }
  }
  return {videos: videos.filter(v => v.owner === (preview ? "preview" : owner)), notice, save};
}

export type HomeLibrary = ReturnType<typeof useHomeMedia>;

export function droppedVideo(data: DataTransfer, library?: HomeLibrary) {
  const id = data.getData(transferType);
  return id ? library?.videos.find(item => item.id === id)?.file : data.files[0];
}

export function VideoPreview({file, controls = false, progress}: {file: File; controls?: boolean; progress?: number | null}) {
  const ref = useRef<HTMLVideoElement>(null);
  const [duration,setDuration] = useState("");
  useEffect(() => {
    const url = URL.createObjectURL(file);
    const player = ref.current!;
    player.src = url + "#t=0.1";
    return () => { player.pause(); player.removeAttribute("src"); URL.revokeObjectURL(url); };
  }, [file]);
  return <span className={controls ? styles.player : styles.thumb}>
    <video ref={ref} controls={controls} playsInline muted={!controls} preload="metadata" draggable={false}
      onLoadedMetadata={e => {
        const seconds = e.currentTarget.duration;
        if (Number.isFinite(seconds)) setDuration(formatTime(Math.floor(seconds)).replace(/^0:0?/, ""));
      }}/>
    {!controls && duration && <small>{duration}</small>}
    {progress != null && <i className={styles.playhead} aria-hidden style={{left:progress*100+"%"}}/>}
  </span>;
}

function MediaTile({id,file,select}: {id:string; file:File; select:(file:File)=>void}) {
  const [position,setPosition] = useState<number | null>(null);

  function seek(button:HTMLButtonElement, fraction:number | null) {
    const player = button.querySelector("video");
    if (!player || !Number.isFinite(player.duration) || player.duration <= 0) return;
    const next = fraction === null ? null : Math.min(1,Math.max(0,fraction));
    if (next === position) return;
    setPosition(next);
    player.currentTime = Math.min(Math.max(0,player.duration - .04),next === null ? .1 : next * player.duration);
  }

  return <button type="button" draggable title={file.name} aria-keyshortcuts="ArrowLeft ArrowRight"
    onClick={() => select(file)}
    onPointerMove={event=>{
      if (event.pointerType!=="mouse" || event.buttons || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      const box = event.currentTarget.getBoundingClientRect();
      seek(event.currentTarget,(event.clientX-box.left)/box.width);
    }}
    onKeyDown={event=>{
      if (event.key!=="ArrowLeft" && event.key!=="ArrowRight") return;
      event.preventDefault();
      seek(event.currentTarget,(position ?? 0)+(event.key==="ArrowLeft" ? -.1 : .1));
    }}
    onBlur={event=>seek(event.currentTarget,null)}
    onPointerLeave={event=>seek(event.currentTarget,null)}
    onDragStart={event=>{
      seek(event.currentTarget,null);
      event.dataTransfer.effectAllowed="copy";
      event.dataTransfer.setData(transferType,id);
    }}>
    <VideoPreview file={file} progress={position}/>
    <span>{file.name.replace(/\.[^.]+$/, "")}</span>
  </button>;
}

export function MediaGrid({library, select, sidebar = false}: {
  library: HomeLibrary; select: (file: File) => void; sidebar?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [expanded, setExpanded] = useState(true);
  const {videos,notice,save} = library;
  return <section className={styles.library} data-sidebar={sidebar} aria-label="Media library"
    onDragOver={e => { if (sidebar && e.dataTransfer.types.includes("Files")) e.preventDefault(); }}
    onDrop={e => {
      if (!sidebar || !e.dataTransfer.files.length) return;
      e.preventDefault();
      setExpanded(true);
      void save(Array.from(e.dataTransfer.files));
    }}>
    <div className={styles.heading}>
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>Media library <span>{videos.length}</span><ChevronDown size={14}/></button>
      <input hidden type="file" accept="video/*" multiple ref={input} onChange={e => {
        setExpanded(true); void save(Array.from(e.target.files ?? [])); e.target.value = "";
      }}/>
    </div>
    {expanded && <>
      <div className={styles.mediaArea}>
      {sidebar && <button className={styles.add} type="button" aria-label="Add videos to library"
        onClick={() => input.current?.click()}/>}
      <div className={styles.grid}>
        {videos.map(({id,file}) => <MediaTile key={id} id={id} file={file} select={select}/>)}
      </div>
      </div>
      {notice && <p role="status">{notice}</p>}
    </>}
  </section>;
}

export type MediaRole = "Video" | "Reference" | "Asset";

export function VideoImporter({library, select, close, hasVideo, hasReference}: {
  library?: HomeLibrary; select: (files: File[], role: MediaRole) => void; close: () => void;
  hasVideo: boolean; hasReference: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [role,setRole] = useState<MediaRole>(hasVideo ? hasReference ? "Asset" : "Reference" : "Video");
  const assets = role === "Asset";
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog ref={dialog} onCancel={close} className={styles.importer} aria-label="Attach media"
    onClick={e => { if (e.target === dialog.current) close(); }}
    onDrop={event => {
      event.preventDefault();
      event.stopPropagation();
      const file = droppedVideo(event.dataTransfer, library);
      if (file) select(event.dataTransfer.files.length ? Array.from(event.dataTransfer.files) : [file], role);
    }}>
    <div>
      <header><h2>Attach media</h2><button type="button" onClick={close} aria-label="Close"><X size={18}/></button></header>
      <div className={styles.roles} role="group" aria-label="Media type">
        {(["Video","Reference","Asset"] as const).map(item =>
          <button key={item} type="button" aria-pressed={role===item} onClick={()=>setRole(item)}>
            {item === "Reference" ? "Reference video" : item === "Asset" ? "Assets" : "Video"}
          </button>)}
      </div>
      <button className={styles.drop} type="button" onClick={() => input.current?.click()}>
        <UploadCloud size={28}/><strong>{assets ? "Drop assets here" : role === "Reference" ? "Drop a reference video here" : "Drop a video here"}</strong>
        <span>{assets ? "Images, audio or video" : "MP4, MOV or WebM"}</span>
        <b>{(role==="Video" && hasVideo) || (role==="Reference" && hasReference) ? "Replace video" : "Browse files"}</b>
      </button>
      <input hidden ref={input} type="file" multiple={assets} accept={assets ? "image/*,audio/*,video/*" : "video/*"}
        onChange={e => {if (e.target.files?.length) select(Array.from(e.target.files),role);}}/>
      {role !== "Video" && <p className="text-xs text-zinc-400">Talking head edits accept references and video cutaways. YouTube clips can use assets. Local clipping uses only the source video.</p>}
      {!!library?.videos.length && <MediaGrid library={library} select={file=>select([file],role)}/>}
    </div>
  </dialog>;
}

export function MediaAttachment({file, role, remove, disabled}: {
  file: File; role: MediaRole; remove: () => void; disabled: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const thumb = useRef<HTMLImageElement>(null);
  const preview = useRef<HTMLVideoElement>(null);
  const full = useRef<HTMLImageElement>(null);
  const picture = file.type.startsWith("image/");
  const audio = file.type.startsWith("audio/");
  useEffect(() => {
    const url = URL.createObjectURL(file);
    const image = thumb.current;
    const player = preview.current;
    if (image) image.src = url;
    if (full.current) full.current.src = url;
    if (player) player.src = url;
    return () => { player?.pause(); URL.revokeObjectURL(url); };
  }, [file]);
  const label = role + " " + file.name;
  return <div className={styles.tile} data-media-role={role}>
    <button type="button" className={styles.inspect} title={label} aria-label={"Preview " + label}
      onClick={() => dialog.current?.showModal()}>
      {/* Local object URLs never go through image optimization. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {picture ? <img ref={thumb} alt=""/> : audio ? <AudioLines size={24}/> : <VideoPreview file={file}/>}
      <span>{role}</span>
    </button>
    <button className={styles.remove} type="button" disabled={disabled} aria-label={"Remove " + label} onClick={remove}><X size={13}/></button>
    <dialog className={styles.importer} ref={dialog} aria-label={label} onClose={()=>preview.current?.pause()}
      onClick={e=>{if(e.target===dialog.current) dialog.current.close();}}>
      <div>
        <header><h2 className="truncate">{file.name}</h2><button type="button" aria-label="Close" onClick={()=>dialog.current?.close()}><X size={18}/></button></header>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {picture ? <img alt={file.name} className={styles.fullImage} ref={full}/>
          : <video className={styles.fullVideo} ref={preview} preload="none" controls playsInline/>}
      </div>
    </dialog>
  </div>;
}
