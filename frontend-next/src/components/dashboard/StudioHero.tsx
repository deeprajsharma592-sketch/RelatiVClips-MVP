"use client";

import { useEffect, useState, useRef, useImperativeHandle, type Ref } from "react";
import {
  X, Plus, ArrowUp, Folder, ChevronDown,
  Video, Scissors, Clapperboard, Vault,
  Loader2,
  SlidersHorizontal,
} from "lucide-react";
import { droppedVideo, VideoImporter, MediaAttachment, type MediaRole, type HomeLibrary } from "./HomeMedia";
import { useRouter } from "next/navigation";
import { useDashboardEditAccess } from "./EditAccess";
import EditorBuddy from "./EditorBuddy";
import { preload } from "react-dom";
import { agentIcon, cloudWipe } from "./cloudWipe";
import { stageRecording } from "@/lib/editor-flight";
import type { StoredProject } from "@/lib/projectStorage";
import PreGenConfigModal, { RecipeConfig } from "./PreGenConfigModal";
import { type SourcePreview } from "./SourceSelection";
import { apiPath } from "@/lib/apiBase";
import { uploadVideoFile, submitLocalVideo, type UpdateActiveTaskOptionsPayload } from "@/lib/api";
import { extractYouTubeVideoId, normalizeYouTubeUrl } from "@/lib/youtube";
import { formatSelection, formatTime, readTime, validRange } from "@/lib/sourceRange";
import styles from "@/app/dashboard/dashboard.module.css";

const workflows = [
  { id: "talking-head", label: "Edit talking head", icon: Video },
  { id: "clip", label: "Clip a video", icon: Scissors },
  { id: "faceless", label: "Faceless documentary", icon: Clapperboard },
] as const;
type Workflow = typeof workflows[number]["id"];

export interface StudioHeroHandle {
  attach: (file: File) => void;
  fillSample: (url: string, configure?: boolean) => void;
  openConfig: () => void;
  closeConfig: () => void;
}

interface StudioHeroProps {
  folders?: Pick<StoredProject, "id" | "title" | "taskId" | "folderTaskId" | "status">[];
  library?: HomeLibrary;
  previewEditor?: (file: File | null, brief: string, mode: string) => void;
  previewAction?: (label: string) => void;
  onOpenFolder?: (id: string) => void;
  ref?: Ref<StudioHeroHandle>;
  onSourceSelected?: () => void;
  onStartProcess?: (taskId: string, template?: string) => void;
  onSubmitUrl?: (url: string, config: RecipeConfig) => void;
  activeTaskId?: string | null;
  onUpdateActiveConfig?: (taskId: string, patch: UpdateActiveTaskOptionsPayload) => Promise<void>;
  onOpenUpgrade?: () => void;
  isGenerating?: boolean;
  canEditActiveJob?: boolean;
  activeJobUrl?: string | null;
}

export default function StudioHero({
  ref, library, folders = [], onOpenFolder, previewEditor, previewAction,
  onSourceSelected,
  onStartProcess,
  onSubmitUrl,
  onUpdateActiveConfig,
  onOpenUpgrade,
  isGenerating = false,
  canEditActiveJob = false,
  activeJobUrl = null,
  activeTaskId,
}: StudioHeroProps) {

  preload(agentIcon, { as: "image" });
  const router = useRouter();
  const canEdit = useDashboardEditAccess() || !!previewEditor;
  const [mode, setMode] = useState<Workflow | null>(null);
  const selected = workflows.find(item => item.id === mode);
  const editor = mode && mode !== "clip" ? mode : null;
  const [reference, setReference] = useState<File | null>(null);
  const [assets, setAssets] = useState<File[]>([]);
  const rail = useRef<HTMLDivElement>(null);
  const clipSettings = useRef<HTMLDialogElement>(null);
  const [project, setProject] = useState("");
  const destinations = folders.filter(f => f.status === "ready" && f.taskId && !f.folderTaskId);
  const destination = destinations.find(f => f.taskId === project);
  const [inputText, setInputText] = useState("");
  const [modalJob, setModalJob] = useState<string | null>(null);
  const [isConfigModalOpen, setIsConfigModalOpen] = useState(false);
  const [checkingPreview, setCheckingPreview] = useState(false);
  const [prefetchedPreview, setPrefetchedPreview] = useState<{ url: string; preview: SourcePreview | null } | null>(null);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [uploadLanguage, setUploadLanguage] = useState<"en" | "hi" | "hinglish">("en");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [duration, setDuration] = useState<number>();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const start = readTime(from || "0");
  const end = readTime(to);
  const hasRange = !!(from || to);
  const valid = !hasRange || validRange(start, end, duration);
  const selectedFile = useRef<File | null>(null);
  const [importing, setImporting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const urlInputRef = useRef<HTMLInputElement>(null);
  const previewRequestRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);
  const normalized = normalizeYouTubeUrl(inputText);

  useEffect(() => {
    function focusSource(event: KeyboardEvent) {
      if (event.key !== "/" || event.defaultPrevented || event.isComposing || event.repeat ||
        event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      if (event.target instanceof HTMLElement && (event.target.isContentEditable ||
        event.target.closest("input,textarea,select,[role=textbox]"))) return;
      const input = urlInputRef.current;
      if (!input || input.disabled || !input.getClientRects().length ||
        document.querySelector('dialog[open],[aria-modal="true"],[role="dialog"]:not([hidden])')) return;
      event.preventDefault();
      input.focus();
    }
    window.addEventListener("keydown", focusSource);
    return () => window.removeEventListener("keydown", focusSource);
  }, []);

  const cancelPendingPreview = () => {
    if (!previewAbortRef.current) return;
    previewRequestRef.current += 1;
    previewAbortRef.current.abort();
    previewAbortRef.current = null;
    setCheckingPreview(false);
  };

  useEffect(() => () => {
    previewRequestRef.current += 1;
    previewAbortRef.current?.abort();
    previewAbortRef.current = null;
  }, []);

  useImperativeHandle(ref, () => ({
    attach,
    fillSample(url, configure = false) {
      cancelPendingPreview();
      const source = configure && normalizeYouTubeUrl(url);
      setInputText(source || url);
      if (source && !isGenerating) {
        setModalJob(null);
        setIsConfigModalOpen(true);
        setError(null);
        return;
      }
      setError(null);
      urlInputRef.current?.focus();
    },
    openConfig() {
      if (isGenerating && !activeTaskId) return;
      cancelPendingPreview();
      setError(null);
      setModalJob(isGenerating ? activeTaskId! : null);
      setIsConfigModalOpen(true);
    },
    closeConfig() {
      cancelPendingPreview();
      setIsConfigModalOpen(false);
    },
  }));

  const handleUrlSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (isGenerating || checkingPreview) {
      if (isGenerating) {
        setError("A video is currently being clipped. Please wait for it to finish.");
      }
      return;
    }
    if (!inputText.trim()) return;

    if (!normalized) {
      setError("Please paste a valid YouTube video link (e.g. youtube.com/watch?v=...)");
      return;
    }

    const ytId = extractYouTubeVideoId(normalized);
    if (!ytId) {
      setError("Please paste a valid YouTube video link (e.g. youtube.com/watch?v=...)");
      return;
    }

    onSourceSelected?.();
    setInputText(normalized);
    setError(null);
    if (prefetchedPreview?.url === normalized && prefetchedPreview.preview && prefetchedPreview.preview.duration > 0) {
      setModalJob(null);
      setIsConfigModalOpen(true);
      return;
    }
    const requestId = previewRequestRef.current + 1;
    previewRequestRef.current = requestId;
    previewAbortRef.current?.abort();
    const controller = new AbortController();
    previewAbortRef.current = controller;
    setCheckingPreview(true);
    const timer = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(apiPath(`/api/v1/process/youtube/preview?video_id=${ytId}`), {
        credentials: "include",
        signal: controller.signal,
      });
      if (requestId !== previewRequestRef.current) return;
      if (response.status === 422) {
        setPrefetchedPreview(null);
        setError("Please paste a valid YouTube video link (e.g. youtube.com/watch?v=...)");
        return;
      }
      if (response.ok) {
        const data: SourcePreview = await response.json();
        if (requestId !== previewRequestRef.current) return;
        if (Number.isSafeInteger(data.duration) && data.duration > 0) {
          setPrefetchedPreview({ url: normalized, preview: data });
          setModalJob(null);
          setIsConfigModalOpen(true);
          return;
        }
      }
      // If YouTube preview metadata is temporarily unavailable on the server,
      // open Clip Settings anyway so the user isn't dead-ended; backend enforces duration limits.
      setPrefetchedPreview({ url: normalized, preview: null });
      setModalJob(null);
      setIsConfigModalOpen(true);
    } catch {
      if (requestId !== previewRequestRef.current) return;
      setPrefetchedPreview({ url: normalized, preview: null });
      setModalJob(null);
      setIsConfigModalOpen(true);
    } finally {
      window.clearTimeout(timer);
      if (requestId === previewRequestRef.current) {
        previewAbortRef.current = null;
        setCheckingPreview(false);
      }
    }
  };

  function attach(file: File) {
    if (uploadStatus) return;
    setImporting(false);
    setDragging(false);
    if (isGenerating) {
      setError("A video is currently being clipped. Please wait for it to finish.");
      return;
    }
    if (!file.size || (!file.type.startsWith("video/") && !file.name.match(/\.(mp4|mov|avi|mkv|webm)$/i))) {
      setError("Please select a valid video file (MP4, MOV, WEBM).");
      return;
    }

    cancelPendingPreview();
    setError(null);
    setFrom("");
    setTo("");
    setDuration(undefined);
    setUploadFile(file);
    revealAttachment("Video");
    selectedFile.current = file;
    const video = document.createElement("video");
    video.preload = "metadata";
    const url = URL.createObjectURL(file);
    video.onloadedmetadata = () => {
      if (selectedFile.current === file && Number.isFinite(video.duration) && video.duration > 0) setDuration(video.duration);
      URL.revokeObjectURL(url);
    };
    video.onerror = () => URL.revokeObjectURL(url);
    video.src = url;
  };

  function revealAttachment(role: MediaRole) {
    requestAnimationFrame(() => {
      const row = rail.current;
      const tiles = row?.querySelectorAll<HTMLElement>(`[data-media-role="${role}"]`);
      const tile = tiles?.[tiles.length - 1];
      if (!row || !tile) return;
      const bounds = row.getBoundingClientRect();
      const item = tile.getBoundingClientRect();
      if (item.right > bounds.right - 6) row.scrollLeft += item.right - bounds.right + 6;
      else if (item.left < bounds.left + 6) row.scrollLeft -= bounds.left - item.left + 6;
    });
  }

  function addMedia(files: File[], role: MediaRole) {
    setImporting(false);
    setDragging(false);
    if (!files.length || uploadStatus || isGenerating) return;
    if (role !== "Asset" && files.length > 1) return setError("Choose one video, or use Assets for multiple files.");
    if (role === "Video") return attach(files[0]);
    if (files.some(file => !file.size || !(role === "Reference" ? file.type.startsWith("video/") : /^(audio|video|image)\//.test(file.type)))) {
      return setError(role === "Reference" ? "Choose a reference video." : "Choose images, audio or video files.");
    }
    setError(null);
    revealAttachment(role);
    if (role === "Reference") setReference(files[0]);
    else setAssets(current => {
      const unique = new Map([...current, ...files].map(file => [file.name + ":" + file.size + ":" + file.lastModified, file]));
      return [...unique.values()];
    });
  }

  const startUpload = async () => {
    if (editor) return openEditor(editor);
    if (!uploadFile || !valid || uploadStatus || isGenerating) return;
    if (previewAction) return mode === "clip" ? previewClip() : openEditor("talking-head");
    setError(null);
    onSourceSelected?.();
    void cloudWipe(() => {});
    setUploadStatus("Uploading footage to Studio...");

    try {
      const { filePath, fileName } = await uploadVideoFile(uploadFile);
      setUploadStatus("Starting AI virality pipeline...");
      const init = await submitLocalVideo(filePath, fileName, hasRange ? { start, end } : undefined, uploadLanguage);
      selectedFile.current = null;
      setUploadFile(null);
      if (onStartProcess) {
        onStartProcess(init.taskId, "podcast");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload video.");
    } finally {
      setUploadStatus(null);
    }
  };

  function pulse(button: HTMLButtonElement | null) {
    if (!button || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timing = {duration: 500, easing: "steps(6,end)"};
    button.animate([{scale:1},{scale:1.24},{scale:1}], timing);
    button.querySelector("svg")?.animate([
      {transform:"translateX(0)"}, {transform:"translateX(-10px) rotate(-90deg)"}, {transform:"translateX(-3px) rotate(-90deg)"}
    ], timing);
  }

  function previewClip() {
    if (previewEditor) return cloudWipe(() => previewEditor(uploadFile, inputText, "clip"));
    previewAction?.("Clip a video");
  }

  function openEditor(mode: "talking-head" | "faceless") {
    if (!canEdit) return;
    const path = "/edit/" + mode;
    const prompt = inputText;
    void cloudWipe(() => {
      if (previewEditor) return previewEditor(uploadFile, prompt, mode);
      const talking = mode === "talking-head";
      const url = talking && !uploadFile && normalized || undefined;
      const id = stageRecording(talking ? uploadFile ?? undefined : undefined, url ? "" : prompt,
        talking ? {url, reference:reference ?? undefined, assets} : {});
      const suffix = "?recording=" + id;
      router.push(path + suffix);
    }, previewEditor ? undefined : path);
  }

  const query = inputText.trim().toLowerCase();
  const searching = !uploadFile && !mode && !!onOpenFolder && !!query && !normalized && !isGenerating && !/^https?:/i.test(query);
  const matches = searching ? folders.filter(folder => (folder.title ?? "").toLowerCase().includes(query)).slice(0, 5) : [];

  return (
    <div className="w-full min-w-0 font-sans">
      {uploadFile && <span className={styles.projectChoice}><Video size={14}/>Local video</span>}
      {!uploadFile && !isGenerating && <label className={styles.projectChoice}>
        <Folder size={14}/><span>{destination?.title || "No project"}</span><ChevronDown size={13}/>
        <select aria-label="YouTube clip destination project" value={destination?.taskId ?? ""} onChange={e => setProject(e.target.value)}>
          <option value="">No project</option>
          {destinations.map(f => <option key={f.id} value={f.taskId}>{f.title}</option>)}
        </select>
      </label>}
      <div className={styles.homeCard} data-dragging={dragging}
        onPointerMove={event => {
          if (event.pointerType !== "mouse" || dragging ||
            window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
          const card = event.currentTarget;
          card.style.setProperty("--light-x", (event.clientX - card.getBoundingClientRect().left) + "px");
        }}
        onDragOver={event => {
          if (!event.dataTransfer.types.some(type => type === "Files" || type === "application/x-relativ-video")) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
          setDragging(true);
        }}
        onDragLeave={event => {
          if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false);
        }}
        onDrop={event => {
          event.preventDefault();
          setDragging(false);
          const file = droppedVideo(event.dataTransfer, library);
          if (file) {
            const files = event.dataTransfer.files.length ? Array.from(event.dataTransfer.files) : [file];
            if (files.length > 1 || /^(image|audio)\//.test(file.type)) addMedia(files, "Asset");
            else addMedia(files, uploadFile ? reference ? "Asset" : "Reference" : "Video");
          }
          else {
            const link = normalizeYouTubeUrl(event.dataTransfer.getData("text/plain"));
            if (link && !uploadFile && !isGenerating) { cancelPendingPreview(); setInputText(link); setError(null); }
          }
        }}>
        <EditorBuddy text={inputText} file={uploadFile}/>
        {importing && <VideoImporter library={library} hasVideo={!!uploadFile} hasReference={!!reference} select={addMedia} close={() => {setImporting(false);setDragging(false);}}/>}
        <div className="space-y-3 p-3 sm:p-5">
          {(selected || uploadFile || reference || assets.length > 0) && <div ref={rail} className={styles.attachments}>
          {uploadFile && <MediaAttachment file={uploadFile} role="Video" disabled={!!uploadStatus}
            remove={() => { selectedFile.current = null; setUploadFile(null); setError(null); setDuration(undefined); setFrom(""); setTo(""); }}/>}
          {reference && <MediaAttachment file={reference} role="Reference" disabled={!!uploadStatus} remove={()=>setReference(null)}/>}
          {assets.map(file=><MediaAttachment key={file.name+":"+file.size+":"+file.lastModified} file={file} role="Asset"
            disabled={!!uploadStatus} remove={()=>setAssets(items=>items.filter(item=>item!==file))}/>)}
          {selected && <div className={styles.attachment}>
            <selected.icon size={19} aria-hidden/>
            <span><strong>{selected.label}</strong><small>Workflow</small></span>
            <button type="button" disabled={!!uploadStatus} aria-label="Remove workflow"
              onClick={() => { setMode(null); setError(null); urlInputRef.current?.focus(); }}><X size={15}/></button>
          </div>}
          </div>}
          {uploadFile && !editor && <dialog ref={clipSettings} className={styles.localSettings} aria-label="Clip settings">
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <strong>Clip settings {duration ? "· " + formatTime(Math.floor(duration)) : ""}</strong>
                <button type="button" aria-label="Close" onClick={()=>clipSettings.current?.close()}><X size={18}/></button>
              </div>
              <p className="text-xs text-text-secondary">{previewAction ? "Preview only. Your video stays on this device." : "Leave both times blank for the full video. The full file uploads, then we analyze only your selection."}</p>
              <div className="flex flex-wrap items-end gap-3">
                <label>Start
                  <input className="mt-1 block w-28 rounded border border-black/15 p-2 tabular-nums"
                    value={from} onChange={e => setFrom(e.target.value)} placeholder="0:00:00" disabled={!!uploadStatus} />
                </label>
                <label>End
                  <input className="mt-1 block w-28 rounded border border-black/15 p-2 tabular-nums"
                    value={to} onChange={e => setTo(e.target.value)} placeholder="h:mm:ss" disabled={!!uploadStatus} />
                </label>
                <label>Caption and title language
                  <select className="mt-1 block rounded border border-black/15 bg-white p-2"
                    disabled={!!uploadStatus} value={uploadLanguage}
                    onChange={event => setUploadLanguage(event.target.value as typeof uploadLanguage)}>
                    <option value="en">English</option>
                    <option value="hi">Hindi (हिन्दी)</option>
                    <option value="hinglish">Hinglish (Roman Hindi)</option>
                  </select>
                </label>
              </div>
              {hasRange && <p aria-live="polite" className="text-xs tabular-nums">
                {valid ? formatSelection(end - start) : duration && end > duration
                  ? "Choose an end time within this video."
                  : "Enter an end time after the start in h:mm:ss format."}
              </p>}
              <button type="button" className={styles.launch} disabled={!valid} onClick={()=>clipSettings.current?.close()}>Done</button>
            </div>
          </dialog>}
          <form onSubmit={(event) => {
            pulse(event.currentTarget.querySelector("button"));
            if (uploadFile) {
              event.preventDefault();
              if (!mode && canEdit) return openEditor("talking-head");
              if (!editor && !valid) return clipSettings.current?.showModal();
              return void startUpload();
            }
            if (editor) { event.preventDefault(); return openEditor(editor); }
            if (mode === "clip" && previewAction) { event.preventDefault(); return previewClip(); }
            if (!searching && !previewAction) {
              event.preventDefault();
              if (normalized && !checkingPreview) void cloudWipe(() => {});
              return handleUrlSubmit();
            }
            if (previewEditor && !matches.length) openEditor("talking-head");
            event.preventDefault();
            if (matches.length) onOpenFolder?.(matches[0].id);
          }} className={styles.composer}>
              <input
                  id="home-source"
                  aria-keyshortcuts="/"
                  ref={urlInputRef}
                  type="text"
                  inputMode="search"
                  autoCapitalize="none"
                  autoCorrect="off"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={2048}
                  aria-label={editor || uploadFile ? "Editing instructions" : mode === "clip" ? "YouTube video URL" : "Paste a YouTube video URL or search VOD Vault"}
                  disabled={isGenerating || !!uploadStatus}
                  value={inputText}
                  onPaste={(event) => {
                    if (isGenerating || editor || uploadFile) return;
                    const pasted = event.clipboardData.getData("text");
                    if (!pasted) return;
                    event.preventDefault();
                    const trimmed = pasted.trim();
                    if (trimmed !== inputText) cancelPendingPreview();
                    if (normalizeYouTubeUrl(trimmed)) onSourceSelected?.();
                    setInputText(trimmed);
                    setError(null);
                  }}
                  onChange={(e) => {
                    if (e.target.value !== inputText) cancelPendingPreview();
                    if (!uploadFile && !editor && normalizeYouTubeUrl(e.target.value)) onSourceSelected?.();
                    setInputText(e.target.value);
                    if (error) setError(null);
                  }}
                  placeholder={
                    isGenerating
                      ? "Clip generation in progress... please wait for completion"
                      : mode === "faceless" ? "What story should your documentary tell?"
                      : uploadFile && !editor && (mode === "clip" || !canEdit) ? "Ready to clip. Adjust timing in settings…"
                      : uploadFile ? "How should I edit this?"
                      : mode === "talking-head" ? "Drop a recording or describe your edit…"
                      : mode === "clip" ? "Drop a video or paste a YouTube link…"
                      : "Drop a video, paste a YouTube link or search VOD Vault…"
                  }
                  className="h-12 min-w-0 w-full bg-transparent text-base text-[#141519] placeholder:text-text-secondary disabled:opacity-60"
                />
              {!inputText && !isGenerating && <kbd className={styles.shortcut} aria-hidden="true">/</kbd>}
              <button type="submit" aria-label={matches.length ? "Open folder" : editor || (!mode && canEdit && (previewEditor || uploadFile)) ? "Open editor" : "Get clips"}
                disabled={!!uploadStatus || (!uploadFile && !editor && !normalized && !matches.length && !(!mode && previewEditor && query)) || isGenerating || checkingPreview}>
                {isGenerating || checkingPreview ? <Loader2 size={16} className="animate-spin"/> : <ArrowUp size={17}/>}
              </button>
            {error && <p role="alert" className="text-xs font-medium text-rose-700">{error}</p>}
          </form>

          {searching && (!previewEditor || matches.length > 0) && <div className={styles.results} aria-live="polite">
            {matches.length ? matches.map(folder => <button type="button" key={folder.id} onClick={() => onOpenFolder?.(folder.id)}>
              <Vault size={16} /><span className="truncate">{folder.title}</span>
            </button>) : "No matching folders in VOD Vault."}
          </div>}
          {!previewEditor && mode === "faceless" && (uploadFile || reference || assets.length > 0) &&
            <p className="text-xs text-zinc-400">Only your story instructions carry over to the documentary editor.</p>}
          {!previewEditor && !editor && (reference || (uploadFile && (assets.length || inputText.trim()))) ?
            <p className="text-xs text-zinc-400">{uploadFile ? "Local clipping uses the source video, time range and language only." : "Reference videos are for talking head edits only."}</p> : null}
          <div className={styles.toolbar}>
            <button
              onClick={event => {
                if (isGenerating) {
                  setError("A video is currently being clipped. Please wait for it to finish.");
                  return;
                }
                pulse(event.currentTarget);
                setImporting(true);
              }}
              disabled={isGenerating || !!uploadStatus}
              id="home-upload" title="Attach video, reference or assets" aria-label="Import video" aria-haspopup="dialog"
            >
              <Plus size={18} aria-hidden="true" />
            </button>
            {uploadFile && !mode && canEdit && <button type="button" className={styles.getClips}
              disabled={!!uploadStatus || isGenerating} onClick={()=>valid ? void startUpload() : clipSettings.current?.showModal()}>Get clips</button>}
            <button
              type="button" hidden={!!editor} aria-label="Clip settings"
              onClick={() => {
                if (uploadFile) return clipSettings.current?.showModal();
                if (previewAction) return previewAction("Clip settings");
                cancelPendingPreview();
                if (!isGenerating && normalized) {
                  setInputText(normalized);
                }
                setError(null);
                setModalJob(isGenerating ? activeTaskId! : null);
                setIsConfigModalOpen(true);
              }}
              disabled={isGenerating && (!canEditActiveJob || !activeTaskId)}
              title={isGenerating ? "View this run’s settings and edit unlocked options" : undefined}
              className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-1 hover:text-accent disabled:opacity-50 sm:ml-auto"
            >
              <SlidersHorizontal size={14} aria-hidden="true" />
            </button>
          </div>

          {uploadStatus && (
            <p role="status" className="text-xs font-medium text-accent animate-pulse">{uploadStatus}</p>
          )}
        </div>
      </div>

      <div className={styles.workflowRow}>
        <span id="workflow-label">Choose one</span>
        <div role="group" aria-labelledby="workflow-label" className={styles.modes}>
          {workflows.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" aria-pressed={mode === id}
              disabled={isGenerating || !!uploadStatus || (!canEdit && id !== "clip")}
              onClick={() => {
                cancelPendingPreview();
                setError(null);
                setMode(mode === id ? null : id);
                urlInputRef.current?.focus({preventScroll:true});
              }}>
              <span className={styles.modeContent}>
                <Icon size={16} aria-hidden/>
                <span>{label}</span>
                <Icon size={16} aria-hidden/>
              </span>
              {!canEdit && id !== "clip" && <small>Very soon</small>}
            </button>
          ))}
        </div>
      </div>

      {/* Pre-generation Recipe Configuration Modal */}
      <PreGenConfigModal
        key={isConfigModalOpen ? modalJob || inputText : "closed"}
        onRemove={() => {
          cancelPendingPreview();
          setIsConfigModalOpen(false);
          if (!isGenerating) {
            setInputText("");
            urlInputRef.current?.focus();
          }
        }}
        isOpen={isConfigModalOpen}
        onClose={() => setIsConfigModalOpen(false)}
        videoUrl={isGenerating && activeJobUrl ? activeJobUrl : inputText}
        attachedFiles={assets}
        initialFolder={destination?.taskId}
        initialPreview={!isGenerating && prefetchedPreview?.url === inputText ? prefetchedPreview.preview : undefined}
        taskId={modalJob}
        onUpdate={onUpdateActiveConfig}
        onConfirm={(config: RecipeConfig) => {
          setIsConfigModalOpen(false);
          if (isGenerating || modalJob) return;
          if (onSubmitUrl) {
            onSubmitUrl(inputText, config);
          }
        }}
        onOpenUpgrade={onOpenUpgrade}
      />
    </div>
  );
}
