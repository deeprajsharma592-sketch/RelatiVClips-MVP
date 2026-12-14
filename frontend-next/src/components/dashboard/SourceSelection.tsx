import { useEffect, useRef, useState } from "react";
import { ChevronDown, FolderOpen, Trash2 } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import { fetchVaultProjects, groupFolders, type StoredProject } from "@/lib/projectStorage";
import { extractYouTubeVideoId } from "@/lib/youtube";
import { formatTime, readTime, validRange, type SourceRange } from "@/lib/sourceRange";
import ClipThumbnail from "./ClipThumbnail";
import styles from "./SourceSelection.module.css";

type Frame = { url: string; rows: number; cols: number; x: number; y: number };
type Preview = { duration: number; title?: string; frames: Frame[] };
type Props = {
  url: string;
  remove: () => void;
  onRange: (range: SourceRange | null | undefined) => void;
  folder?: string;
  onFolder: (id?: string) => void;
};

export default function SourceSelection({ url, remove, onRange, folder, onFolder }: Props) {
  const id = extractYouTubeVideoId(url);
  const [preview, setPreview] = useState<Preview | null>();
  const [folders, setFolders] = useState<StoredProject[] | null>();
  const [times, setTimes] = useState<[string, string]>(["0:00:00", ""]);
  const [open, setOpen] = useState(false);
  const selected = folders?.find(p => p.taskId === folder);
  const [manual, setManual] = useState(false);
  const [portion, setPortion] = useState<[number, number]>([0, 100]);
  const duration = preview?.duration;
  const relative = !duration && !manual;
  const drag = useRef<[number, number] | null>(null);
  const [lo, hi] = portion;
  const limit = duration || 100;
  const start = readTime(times[0]);
  const end = readTime(times[1]);
  const pristine = !duration && start === 0 && !times[1];
  const valid = validRange(start, end, duration);
  const full = relative ? lo === 0 && hi === 100 : pristine || (start === 0 && end === duration);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void fetchVaultProjects().then((projects) => {
      if (signal.aborted) return;
      if (!projects || !id) setFolders(null);
      else {
        setFolders(groupFolders(projects).filter(p => p.status === "ready" && p.taskId &&
          !p.folderTaskId));
      }
    });
    void fetch(apiPath(`/api/v1/process/youtube/preview?video_id=${id}`), { signal, credentials: "include" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const data: Preview = await response.json();
        if (signal.aborted) return;
        setPreview(data);
        const bounds = drag.current;
        if (bounds) setTimes([formatTime(Math.floor(bounds[0] * data.duration / 100)), formatTime(Math.ceil(bounds[1] * data.duration / 100))]);
        else setTimes(([a, b]) => [a, b || formatTime(data.duration)]);
      }).catch(() => { if (!signal.aborted) setPreview(null); });
    return () => controller.abort();
  }, [id]);

  useEffect(() => {
    onRange(full ? undefined : relative ? { start: lo, end: hi, percent: true } : valid ? { start, end } : null);
  }, [full, valid, start, end, onRange, relative, lo, hi]);

  function change(index: number, value: string) {
    setTimes(([a, b]) => index === 0 ? [value, b] : [a, value]);
  }
  const left = relative ? lo : valid && duration ? start / duration * 100 : 0;
  const right = relative ? 100 - hi : valid && duration ? 100 - end / duration * 100 : 0;

  return (
    <section className={styles.panel}>
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate font-semibold" title={preview?.title}>{preview?.title || "Source video"}</span>
        {!full && <button type="button" className="cursor-pointer text-xs text-blue-700" onClick={() => { drag.current = null; setPortion([0, 100]); setTimes(["0:00:00", duration ? formatTime(duration) : ""]); }}>Reset</button>}
        <button type="button" aria-label="Remove source video" title="Remove source video" onClick={remove}
          className="cursor-pointer rounded-lg bg-[#f2f3f6] p-2 hover:bg-red-50 hover:text-red-600"><Trash2 size={15} /></button>
      </div>
      <div className="mt-2 mb-2 flex justify-between text-xs">
        <span>Adjust range</span>
        {duration ? <span>{formatTime(duration)}</span> :
          <button type="button" className="text-blue-700" onClick={() => { drag.current = manual ? portion : null; setManual(!manual); }}>
            {manual ? "Use handles" : "Enter exact times"}
          </button>}
      </div>
      <div className={styles.track}>
        {Array.from({ length: 10 }, (_, i) => {
          const frame = preview?.frames?.[i];
          const thumb = `https://i.ytimg.com/vi/${id}/${1 + Math.floor(i * 3 / 10)}.jpg`;
          return <span key={i} style={frame ? {
            backgroundImage: `url("${frame.url}"),url("${thumb}")`,
            backgroundSize: `${frame.cols * 100}% ${frame.rows * 100}%,cover`,
            backgroundPosition: `${100 * frame.x / Math.max(1, frame.cols - 1)}% ${100 * frame.y / Math.max(1, frame.rows - 1)}%,center`,
          } : { backgroundImage: `url("${thumb}")` }} />;
        })}
        {(relative || duration) && <>
          <div className={styles.window} style={{ left: left + "%", right: right + "%" }} />
          {[0, 1].map(i => <input key={i} type="range" aria-label={i ? "End time" : "Start time"}
            min={0} max={limit} value={relative ? portion[i] : valid ? (i ? end : start) : i ? duration : 0}
            aria-valuetext={relative ? portion[i] + "%" : times[i]} onChange={e => {
              const value = e.target.valueAsNumber;
              if (relative) {
                drag.current = i ? [lo, Math.max(lo + 1, value)] : [Math.min(value, hi - 1), hi];
                setPortion(drag.current);
                return;
              }
              const a = valid ? start : 0, b = valid ? end : limit;
              setTimes([formatTime(i ? a : Math.min(value, b - 1)), formatTime(i ? Math.max(a + 1, value) : b)]);
            }} />)}
        </>}
      </div>
      {relative ? <div className={styles.times}>
        <strong className="text-blue-700">Start {lo}%</strong>
        <span>{full ? "Full video" : (hi - lo) + "% selected"}</span>
        <strong className="text-blue-700">End {hi}%</strong>
      </div> : <div className={styles.times}>
        {[0, 1].map(i => <input key={i} aria-label={i ? "End timestamp" : "Start timestamp"}
          placeholder={i ? "End" : "Start"} value={times[i]} maxLength={10}
          onChange={e => change(i, e.target.value)}
          onBlur={() => { const n = readTime(times[i]); if (Number.isFinite(n)) change(i, formatTime(n)); }}
          onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }} />)}
        <span>{valid ? formatTime(end - start) + " selected" : full ? "Full video" : "Check times"}</span>
      </div>}
      {!relative && !full && !valid && <p role="alert" className="text-xs text-red-600">Enter a start and a later end within this video (h:mm:ss).</p>}
      <div className="mt-3 border-t border-black/10 pt-3 text-xs" onKeyDown={e => { if (e.key === "Escape") setOpen(false); }}>
        <button type="button" aria-label="Destination folder" aria-expanded={open}
          className={styles.folder} onClick={() => setOpen(!open)}>
          <FolderThumb project={selected} />
          <span className="flex-1 truncate">{selected?.title || (folders === undefined ? "Loading folders…" : "New folder for this video")}</span>
          <ChevronDown size={16} />
        </button>
        {open && <div className="mt-1 max-h-48 space-y-1 overflow-y-auto overscroll-contain">
          {folder && <button type="button" className={styles.folder} onClick={() => { onFolder(undefined); setOpen(false); }}>
            <FolderThumb /> New folder for this video
          </button>}
          {folders?.map(p => <button key={p.id} type="button" className={styles.folder}
            aria-pressed={folder === p.taskId} onClick={() => { onFolder(p.taskId); setOpen(false); }}>
            <FolderThumb project={p} />
            <span className="min-w-0 flex-1 break-words">{p.title}</span>
            <span className="shrink-0 text-gray-500">{p.clips.length} clips</span>
          </button>)}
          {folders?.length === 0 && <p className="p-2">No completed folders in Clip Vault yet.</p>}
        </div>}
      </div>
      {folders === null && <p className="mt-2 text-xs text-[#666e7d]">Couldn’t load saved folders. Reopen Clip Settings to retry.</p>}
    </section>
  );
}

function FolderThumb({ project }: { project?: StoredProject }) {
  const src = project?.sourceThumbnailUrl || (project?.sourceVideoId
    ? `https://i.ytimg.com/vi/${project.sourceVideoId}/mqdefault.jpg` : project?.clips[0]?.thumbnail_url);
  return <span className="relative grid h-8 w-14 shrink-0 place-items-center overflow-hidden rounded bg-blue-50 text-blue-600">
    <FolderOpen size={16} />
    {project && <ClipThumbnail clip={project.clips[0]} sourceUrl={src} className="absolute inset-0 h-full w-full object-cover" />}
  </span>;
}
