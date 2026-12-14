import { useEffect, useState } from "react";
import { FolderOpen, Trash2 } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import { fetchVaultProjects, groupFolders, type StoredProject } from "@/lib/projectStorage";
import { extractYouTubeVideoId } from "@/lib/youtube";
import { formatTime, readTime, validRange, type SourceRange } from "@/lib/sourceRange";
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
  const duration = preview?.duration;
  const start = readTime(times[0]);
  const end = readTime(times[1]);
  const pristine = !duration && start === 0 && !times[1];
  const valid = validRange(start, end, duration);
  const full = pristine || (start === 0 && end === duration);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void fetchVaultProjects().then((projects) => {
      if (signal.aborted) return;
      if (!projects || !id) setFolders(null);
      else {
        setFolders(groupFolders(projects).filter(p => p.status === "ready" && p.taskId &&
          !p.folderTaskId && p.sourceVideoId === id && p.clips.length > 0));
      }
    });
    void fetch(apiPath(`/api/v1/process/youtube/preview?video_id=${id}`), { signal, credentials: "include" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const data: Preview = await response.json();
        if (signal.aborted) return;
        setPreview(data);
        setTimes(([a, b]) => [a, b || formatTime(data.duration)]);
      }).catch(() => { if (!signal.aborted) setPreview(null); });
    return () => controller.abort();
  }, [id]);

  useEffect(() => {
    onRange(full ? undefined : valid ? { start, end } : null);
  }, [full, valid, start, end, onRange]);

  function change(index: number, value: string) {
    setTimes(([a, b]) => index === 0 ? [value, b] : [a, value]);
  }
  const left = valid && duration ? start / duration * 100 : 0;
  const right = valid && duration ? 100 - end / duration * 100 : 0;

  return (
    <section className={styles.panel}>
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate font-semibold" title={preview?.title}>{preview?.title || "Source video"}</span>
        {!full && <button type="button" className="cursor-pointer text-xs text-blue-700" onClick={() => setTimes(["0:00:00", duration ? formatTime(duration) : ""])}>Reset</button>}
        <button type="button" aria-label="Remove source video" title="Remove source video" onClick={remove}
          className="cursor-pointer rounded-lg bg-[#f2f3f6] p-2 hover:bg-red-50 hover:text-red-600"><Trash2 size={15} /></button>
      </div>
      <div className="mt-2 mb-2 flex justify-between text-xs">
        <span>Adjust range</span>
        <span className="text-[#666e7d]">{duration ? formatTime(duration) : preview === null ? "Enter times manually" : "Loading duration…"}</span>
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
        {duration && <>
          <div className={styles.window} style={{ left: left + "%", right: right + "%" }} />
          {[0, 1].map(i => <input key={i} type="range" aria-label={i ? "End time" : "Start time"}
            min={0} max={duration} value={valid ? (i ? end : start) : i ? duration : 0}
            aria-valuetext={times[i]} onChange={e => {
              const value = e.target.valueAsNumber;
              const a = valid ? start : 0, b = valid ? end : duration;
              setTimes([formatTime(i ? a : Math.min(value, b - 1)), formatTime(i ? Math.max(a + 1, value) : b)]);
            }} />)}
        </>}
      </div>
      <div className={styles.times}>
        {[0, 1].map(i => <input key={i} aria-label={i ? "End timestamp" : "Start timestamp"}
          placeholder={i ? "End" : "Start"} value={times[i]} maxLength={10}
          onChange={e => change(i, e.target.value)}
          onBlur={() => { const n = readTime(times[i]); if (Number.isFinite(n)) change(i, formatTime(n)); }}
          onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }} />)}
        <span>{valid ? formatTime(end - start) + " selected" : full ? "Full video" : "Check times"}</span>
      </div>
      {!full && !valid && <p role="alert" className="text-xs text-red-600">Enter a start and a later end within this video (h:mm:ss).</p>}
      <div className="mt-3 flex items-center gap-2 border-t border-black/10 pt-3">
        <FolderOpen size={16} className="shrink-0 text-blue-600" />
        <select aria-label="Destination folder" value={folder || ""} onChange={e => onFolder(e.target.value || undefined)}
          className="min-w-0 flex-1 truncate rounded-lg border border-black/10 bg-white p-2 text-xs">
          <option value="">{folders === undefined ? "Loading folders…" : folders?.length ? "New folder" : "New folder for this video"}</option>
          {folders?.map(p => <option key={p.id} value={p.taskId}>{p.title} · {p.clips.length} clips · {new Date(p.createdAt).toLocaleString()}</option>)}
        </select>
        <button type="button" aria-pressed={!folder} onClick={() => onFolder(undefined)}
          className="shrink-0 cursor-pointer rounded-lg border border-black/10 px-3 py-2 text-xs font-semibold aria-pressed:border-blue-300 aria-pressed:bg-blue-50 aria-pressed:text-blue-700">Save as new</button>
      </div>
      {folders === null && <p className="mt-2 text-xs text-[#666e7d]">Couldn’t load saved folders. Reopen Clip Settings to retry.</p>}
    </section>
  );
}
