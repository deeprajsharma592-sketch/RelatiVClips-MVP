import { useEffect, useRef, useState } from "react";
import { ChevronDown, FolderOpen, Trash2 } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import { useAuth } from "@/lib/AuthContext";
import {
  formatProjectTitle,
  getStoredProjects,
  groupFolders,
  resolveYouTubeVideoTitles,
  syncVaultProjects,
  type StoredProject,
} from "@/lib/projectStorage";
import { extractYouTubeVideoId } from "@/lib/youtube";
import {
  formatSelection,
  formatTime,
  isSourceSelectionReady,
  MAX_SELECTION_SECONDS,
  readTime,
  validRange,
  type SourceRange,
} from "@/lib/sourceRange";
import ClipThumbnail from "./ClipThumbnail";
import styles from "./SourceSelection.module.css";

export type SourcePreviewFrame = { url: string; rows: number; cols: number; x: number; y: number };
export type SourcePreview = { duration: number; title?: string; frames: SourcePreviewFrame[] };
type Props = {
  url: string;
  remove?: () => void;
  initialRange?: SourceRange;
  rangeLocked?: boolean;
  folderLocked?: boolean;
  onEditRange?: () => void;
  onRange: (range: SourceRange | null | undefined) => void;
  onDurationLoading?: (loading: boolean) => void;
  folder?: string;
  onFolder: (id?: string) => void;
  initialPreview?: SourcePreview | null;
};

export default function SourceSelection({ url, remove, onRange, onDurationLoading, folder, onFolder, initialPreview, initialRange, rangeLocked, folderLocked, onEditRange }: Props) {
  const { user } = useAuth();
  const owner = user?.id;
  const id = extractYouTubeVideoId(url);
  const [preview, setPreview] = useState<SourcePreview | null | undefined>(() =>
    initialPreview && initialPreview.duration > 0 ? initialPreview : undefined
  );
  const [retryAttempt, setRetryAttempt] = useState(0);
  const [folders, setFolders] = useState<StoredProject[] | null | undefined>(() => {
    if (!id || !owner) return undefined;
    const local = getStoredProjects(owner);
    const readyLocal = groupFolders(local).filter(p => p.status === "ready" && p.taskId && !p.folderTaskId);
    return readyLocal.length > 0 ? readyLocal : undefined;
  });
  const [times, setTimes] = useState<[string, string]>(() => [
    initialRange && !initialRange.percent ? formatTime(initialRange.start) : "0:00:00",
    initialRange && !initialRange.percent ? formatTime(initialRange.end) :
      initialPreview?.duration ? formatTime(initialPreview.duration) : "",
  ]);
  const [percentRange, setPercentRange] = useState<[number, number]>(initialRange?.percent ? [initialRange.start, initialRange.end] : [0, 100]);
  const percentRangeRef = useRef<[number, number]>(percentRange);
  const [open, setOpen] = useState(false);
  const selected = folders?.find(p => p.taskId === folder);
  const duration = preview?.duration;
  const start = readTime(times[0]);
  const end = readTime(times[1]);
  const hasPercentTrim = !duration && (percentRange[0] > 0 || percentRange[1] < 100);
  const pristine = !duration && !hasPercentTrim && start === 0 && !times[1];
  const valid = validRange(start, end, duration);
  const full = pristine || (duration ? start === 0 && end === duration : false);
  const awaitingEnd = Boolean(id) && preview === undefined && !hasPercentTrim && !times[1].trim() && Number.isSafeInteger(start) && start >= 0;
  const selectedSeconds = valid ? end - start : 0;
  const overLimit = valid
    ? selectedSeconds > MAX_SELECTION_SECONDS
    : Boolean(duration && duration > MAX_SELECTION_SECONDS && full);
  const ready = isSourceSelectionReady({ duration, full, valid, overLimit, awaitingEnd });

  useEffect(() => {
    onDurationLoading?.(Boolean(id && preview === undefined));
  }, [id, preview, onDurationLoading]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const readyFolders = (list: StoredProject[]) =>
      groupFolders(list).filter(p => p.status === "ready" && p.taskId && !p.folderTaskId);

    const local = getStoredProjects(owner);
    if (owner) {
      void syncVaultProjects(owner).then(async (projects) => {
        if (signal.aborted) return;
        if (!projects || !id) {
          setFolders(null);
          return;
        }
        setFolders(readyFolders(projects));
        const updated = await resolveYouTubeVideoTitles(owner);
        if (!signal.aborted && updated) {
          setFolders(readyFolders(getStoredProjects(owner)));
        }
      }).catch(() => {
        if (!signal.aborted && local.length === 0) setFolders(null);
      });
    }
    return () => controller.abort();
  }, [id, owner]);

  useEffect(() => {
    if (!id || (initialPreview && initialPreview.duration > 0)) return;
    const controller = new AbortController();
    const { signal } = controller;
    void fetch(apiPath(`/api/v1/process/youtube/preview?video_id=${id}`), { signal, credentials: "include" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const data: SourcePreview = await response.json();
        if (signal.aborted) return;
        if (!Number.isSafeInteger(data.duration) || data.duration <= 0) throw new Error();
        setPreview(data);
        const [pStart, pEnd] = percentRangeRef.current;
        setTimes(([a, b]) => {
          if (b) return [a, b];
          return [
            pStart > 0 ? formatTime(Math.floor((data.duration * pStart) / 100)) : a,
            formatTime(Math.max(1, Math.ceil((data.duration * pEnd) / 100))),
          ];
        });
      }).catch(() => { if (!signal.aborted) setPreview(null); });
    return () => controller.abort();
  }, [id, initialPreview, retryAttempt]);

  useEffect(() => {
    if (!ready) {
      onRange(null);
      return;
    }
    onRange(full ? undefined : { start, end });
  }, [ready, full, start, end, onRange]);

  function change(index: number, value: string) {
    percentRangeRef.current = [0, 100];
    setPercentRange([0, 100]);
    setTimes(([a, b]) => index === 0 ? [value, b] : [a, value]);
  }
  const left = duration
    ? (valid ? start / duration * 100 : 0)
    : percentRange[0];
  const right = duration
    ? (valid ? 100 - end / duration * 100 : 0)
    : 100 - percentRange[1];

  return (
    <section className={styles.panel}>
      <fieldset disabled={rangeLocked} onChange={onEditRange}
        className="min-w-0 disabled:opacity-65 disabled:[&_input]:cursor-not-allowed">
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate font-semibold text-[#F2EFE9]" title={preview?.title}>{preview?.title || "Source video"}</span>
        {!full && (
          <button
            type="button"
            className="cursor-pointer rounded text-xs font-medium text-[#7C9BFF] transition-colors hover:text-[#9CB3FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            onClick={() => {
              onEditRange?.();
              percentRangeRef.current = [0, 100];
              setPercentRange([0, 100]);
              setTimes(["0:00:00", duration ? formatTime(duration) : ""]);
            }}
          >
            Reset
          </button>
        )}
        {remove && (
          <button
            type="button"
            aria-label="Remove source video"
            title="Remove source video"
            onClick={remove}
            className="cursor-pointer rounded-lg border border-[#F2EFE9]/10 bg-[#15171C] p-2 text-[#F2EFE9]/65 transition-colors hover:border-[#EF4444]/35 hover:bg-[#EF4444]/14 hover:text-[#F87171] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <Trash2 size={15} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="mt-2 mb-2 flex justify-between text-xs text-[#F2EFE9]/[0.62]">
        <span>Adjust range</span>
        {duration ? (
          <span className="font-mono tabular-nums text-[#F2EFE9]/75">{formatTime(duration)}</span>
        ) : (
          <span>{preview === undefined ? "Loading duration…" : "Drag handles or enter times"}</span>
        )}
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
        <div className={styles.window} style={{ left: left + "%", right: right + "%" }} />
        {duration ? (
          [0, 1].map(i => <input key={i} type="range" aria-label={i ? "End time" : "Start time"}
            min={0} max={duration} value={valid ? (i ? end : start) : i ? duration : 0}
            aria-valuetext={times[i]} onChange={e => {
              const value = e.target.valueAsNumber;
              const a = valid ? start : 0, b = valid ? end : duration;
              setTimes([formatTime(i ? a : Math.min(value, b - 1)), formatTime(i ? Math.max(a + 1, value) : b)]);
            }} />)
        ) : (
          [0, 1].map(i => <input key={i} type="range" aria-label={i ? "End percent" : "Start percent"}
            min={0} max={100} value={percentRange[i]}
            aria-valuetext={`${percentRange[i]}%`} onChange={e => {
              const value = e.target.valueAsNumber;
              setTimes(["0:00:00", ""]);
              setPercentRange(([a, b]) => {
                const next: [number, number] = i === 0 ? [Math.min(value, b - 1), b] : [a, Math.max(a + 1, value)];
                percentRangeRef.current = next;
                return next;
              });
            }} />)
        )}
      </div>
      <div className={styles.times}>
        {[0, 1].map(i => <input key={i} aria-label={i ? "End timestamp" : "Start timestamp"}
          placeholder={i ? "End" : "Start"} value={times[i]} maxLength={10}
          onChange={e => change(i, e.target.value)}
          onBlur={() => { const n = readTime(times[i]); if (Number.isFinite(n)) change(i, formatTime(n)); }}
          onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }} />)}
        <span className="tabular-nums">{hasPercentTrim ? `${percentRange[0]}% – ${percentRange[1]}% selected` : valid ? formatSelection(end - start) : full ? "Full video" : awaitingEnd ? "Loading duration…" : "Check times"}</span>
      </div>
      {!full && !valid && !hasPercentTrim && !awaitingEnd && <p role="alert" className="text-xs text-[#F87171]">Enter a start and a later end within this video (h:mm:ss).</p>}
      {id && preview === null && !duration && !valid && (
        <p role="alert" className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] font-medium text-[#E8A849]">
          <span>Couldn’t verify video length. Retry or enter start &amp; end times under 60 min.</span>
          <button
            type="button"
            onClick={() => { setPreview(undefined); setRetryAttempt(n => n + 1); }}
            className="cursor-pointer rounded font-semibold text-[#7C9BFF] underline hover:text-[#9CB3FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            Retry
          </button>
        </p>
      )}
      {overLimit && (
        <p role="alert" className="mt-1.5 text-[11px] font-medium tabular-nums text-[#E8A849]">
          Selection is over 60 min ({formatTime(valid ? selectedSeconds : duration ?? 0)}). Drag the playheads or enter start &amp; end times under 60 min to continue.
        </p>
      )}
      {!overLimit && !full && valid && (
        <p className="mt-1.5 text-[11px] tabular-nums text-[#7C9BFF]">
          Clips will only be generated from {formatTime(start)} to {formatTime(end)}.
        </p>
      )}
      </fieldset>
      <fieldset disabled={folderLocked} className="min-w-0 disabled:opacity-65">
      <div className="mt-3 border-t border-[#F2EFE9]/[0.08] pt-3 text-xs" onKeyDown={e => { if (e.key === "Escape") setOpen(false); }}>
        <span className="mb-1.5 block font-semibold text-[#F2EFE9]/82">Destination folder</span>
        <button type="button" aria-label="Destination folder" aria-expanded={open && !folderLocked}
          className={styles.folder} onClick={() => setOpen(!open)}>
          <FolderThumb project={selected} />
          <span className="flex-1 truncate text-[#F2EFE9]">{selected ? formatProjectTitle(selected.title) : (folders === undefined ? "Loading folders…" : folder ? "Saved Clip Vault folder" : "New folder for this video")}</span>
          <ChevronDown size={16} className="text-[#F2EFE9]/55" aria-hidden="true" />
        </button>
        {open && !folderLocked && <div className="mt-1.5 max-h-48 space-y-1 overflow-y-auto overscroll-contain">
          {folder && <button type="button" className={styles.folder} onClick={() => { onFolder(undefined); setOpen(false); }}>
            <FolderThumb /> New folder for this video
          </button>}
          {folders?.map(p => <button key={p.id} type="button" className={styles.folder}
            aria-pressed={folder === p.taskId} onClick={() => { onFolder(p.taskId); setOpen(false); }}>
            <FolderThumb project={p} />
            <span className="min-w-0 flex-1 break-words text-[#F2EFE9]">{formatProjectTitle(p.title)}</span>
            <span className="shrink-0 tabular-nums text-[#F2EFE9]/55">{p.clips.length} clips</span>
          </button>)}
          {folders?.length === 0 && <p className="p-2 text-[#F2EFE9]/55">No completed folders in Clip Vault yet.</p>}
        </div>}
      </div>
      {folders === null && <p className="mt-2 text-xs text-[#F2EFE9]/55">Couldn’t load saved folders. Reopen Clip Settings to retry.</p>}
      </fieldset>
    </section>
  );
}

function FolderThumb({ project }: { project?: StoredProject }) {
  const src = project?.sourceThumbnailUrl || (project?.sourceVideoId
    ? `https://i.ytimg.com/vi/${project.sourceVideoId}/mqdefault.jpg` : project?.clips[0]?.thumbnail_url);
  return <span className="relative grid h-8 w-14 shrink-0 place-items-center overflow-hidden rounded border border-[#F2EFE9]/10 bg-[#0E0F12] text-[#7C9BFF]">
    <FolderOpen size={16} aria-hidden="true" />
    {project && <ClipThumbnail clip={project.clips[0]} sourceUrl={src} className="absolute inset-0 h-full w-full object-cover" />}
  </span>;
}
