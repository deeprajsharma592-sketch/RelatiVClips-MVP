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
import { BASE_CREDITS_PER_CLIP, POLISH_CREDITS_PER_CLIP } from "@/lib/creator-pricing";
import { affordableClips, ClipCounter, type ClipPricing } from "./ClipControls";
import EditorBuddy from "./EditorBuddy";
import { preload } from "react-dom";
import { agentIcon, cloudWipe } from "./cloudWipe";
import { stageRecording } from "@/lib/editor-flight";
import type { StoredProject } from "@/lib/projectStorage";
import PreGenConfigModal, { RecipeConfig } from "./PreGenConfigModal";
import { type SourcePreview } from "./SourceSelection";
import { apiPath } from "@/lib/apiBase";
import type { UpdateActiveTaskOptionsPayload } from "@/lib/api";
import { extractYouTubeVideoId, clipSourceUrl } from "@/lib/youtube";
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
  pricing?: ClipPricing;
  folders?: Pick<StoredProject, "id" | "title" | "taskId" | "folderTaskId" | "status">[];
  library?: HomeLibrary;
  previewEditor?: (file: File | null, brief: string, mode: string) => void;
  previewAction?: (label: string) => void;
  onOpenFolder?: (id: string) => void;
  ref?: Ref<StudioHeroHandle>;
  onSourceSelected?: () => void;
  onSubmitUrl?: (url: string, config: RecipeConfig) => void;
  activeTaskId?: string | null;
  onUpdateActiveConfig?: (taskId: string, patch: UpdateActiveTaskOptionsPayload) => Promise<void>;
  onOpenUpgrade?: () => void;
  isGenerating?: boolean;
  canEditActiveJob?: boolean;
  activeJobUrl?: string | null;
}

export default function StudioHero({
  ref, library, pricing, folders = [], onOpenFolder, previewEditor, previewAction,
  onSourceSelected,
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
  const rates = pricing ?? { rate:BASE_CREDITS_PER_CLIP, polish:POLISH_CREDITS_PER_CLIP,
    balance:previewEditor ? 4*BASE_CREDITS_PER_CLIP : null };
  const [desiredCount,setCount] = useState(2);
  const limit = affordableClips(rates);
  const clipCount = Math.min(desiredCount, Math.max(1,limit));
  const [mode, setMode] = useState<Workflow | null>(null);
  const selected = workflows.find(item => item.id === mode);
  const editor = mode && mode !== "clip" ? mode : null;
  const [reference, setReference] = useState<File | null>(null);
  const [assets, setAssets] = useState<File[]>([]);
  const rail = useRef<HTMLDivElement>(null);
  const [project, setProject] = useState("");
  const destinations = folders.filter(f => f.status === "ready" && f.taskId && !f.folderTaskId);
  const destination = destinations.find(f => f.taskId === project);
  const [inputText, setInputText] = useState("");
  const [modalJob, setModalJob] = useState<string | null>(null);
  const [isConfigModalOpen, setIsConfigModalOpen] = useState(false);
  const [checkingPreview, setCheckingPreview] = useState(false);
  const [prefetchedPreview, setPrefetchedPreview] = useState<{ url: string; preview: SourcePreview | null } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [importing, setImporting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const urlInputRef = useRef<HTMLInputElement>(null);
  const previewRequestRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);
  const normalized = clipSourceUrl(inputText);
  const workflowLocked = (id: string) => id === "faceless" ? !previewEditor : id !== "clip" && !canEdit;
  const acceptsMedia = canEdit && mode !== "clip";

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
      const source = configure && clipSourceUrl(url);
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
    if (!acceptsMedia) return setError("Clipping accepts a YouTube link only.");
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
    setUploadFile(file);
    revealAttachment("Video");
  }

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
    if (!acceptsMedia) return setError("Clipping accepts a YouTube link only.");
    if (!files.length || isGenerating) return;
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

  function pulse(button: HTMLButtonElement | null) {
    if (!button || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timing = {duration: 500, easing: "steps(6,end)"};
    button.animate([{scale:1},{scale:1.24},{scale:1}], timing);
    button.querySelector("svg")?.animate([
      {transform:"translateX(0)"}, {transform:"translateX(-10px) rotate(-90deg)"}, {transform:"translateX(-3px) rotate(-90deg)"}
    ], timing);
  }

  function previewClip() {
    if (previewEditor) return cloudWipe(() => previewEditor(null, normalized ?? "", "clip"));
    previewAction?.("Clip a video");
  }

  function openEditor(mode: "talking-head" | "faceless") {
    if (workflowLocked(mode)) return;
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
  const searching = canEdit && !uploadFile && !mode && !!onOpenFolder && !!query && !normalized && !isGenerating && !/^https?:/i.test(query);
  const matches = searching ? folders.filter(folder => (folder.title ?? "").toLowerCase().includes(query)).slice(0, 5) : [];

  return (
    <div className="w-full min-w-0 font-sans">
      {acceptsMedia && uploadFile && <span className={styles.projectChoice}><Video size={14}/>Local video</span>}
      {(!acceptsMedia || !uploadFile) && !isGenerating && <label className={styles.projectChoice}>
        <Folder size={14}/><span>{destination?.title || "No project"}</span><ChevronDown size={13}/>
        <select aria-label="YouTube clip destination project" value={destination?.taskId ?? ""} onChange={e => setProject(e.target.value)}>
          <option value="">No project</option>
          {destinations.map(f => <option key={f.id} value={f.taskId}>{f.title}</option>)}
        </select>
      </label>}
      <div className={styles.homeCard} data-dragging={acceptsMedia && dragging}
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
            const link = clipSourceUrl(event.dataTransfer.getData("text/plain"));
            if (link && (!acceptsMedia || !uploadFile) && !isGenerating) { cancelPendingPreview(); setInputText(link); setError(null); }
          }
        }}>
        <EditorBuddy text={inputText} file={acceptsMedia ? uploadFile : null}/>
        {acceptsMedia && importing && <VideoImporter library={library} hasVideo={!!uploadFile} hasReference={!!reference} select={addMedia} close={() => {setImporting(false);setDragging(false);}}/>}
        <div className="space-y-3 p-3 sm:p-5">
          {(selected || (acceptsMedia && (uploadFile || reference || assets.length > 0))) && <div ref={rail} className={styles.attachments}>
          {acceptsMedia && uploadFile && <MediaAttachment file={uploadFile} role="Video" disabled={isGenerating}
            remove={() => { setUploadFile(null); setError(null); }}/>}
          {acceptsMedia && reference && <MediaAttachment file={reference} role="Reference" disabled={isGenerating} remove={()=>setReference(null)}/>}
          {acceptsMedia && assets.map(file=><MediaAttachment key={file.name+":"+file.size+":"+file.lastModified} file={file} role="Asset"
            disabled={isGenerating} remove={()=>setAssets(items=>items.filter(item=>item!==file))}/>)}
          {selected && <div className={styles.attachment}>
            <selected.icon size={19} aria-hidden/>
            <span><strong>{selected.label}</strong><small>Workflow</small></span>
            <button type="button" disabled={isGenerating} aria-label="Remove workflow"
              onClick={() => { setMode(null); setError(null); urlInputRef.current?.focus(); }}><X size={15}/></button>
          </div>}
          {mode === "clip" && <ClipCounter count={clipCount} change={setCount} pricing={rates} disabled={isGenerating}/>}
          </div>}
          <form onSubmit={(event) => {
            pulse(event.currentTarget.querySelector("button"));
            if (acceptsMedia && uploadFile) {
              event.preventDefault();
              return openEditor(editor ?? "talking-head");
            }
            if (!acceptsMedia && !normalized) {
              event.preventDefault();
              return setError("Paste one YouTube video link without extra text.");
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
                  inputMode={acceptsMedia ? "text" : "url"}
                  autoCapitalize="none"
                  autoCorrect="off"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={2048}
                  aria-label={!acceptsMedia ? "YouTube video URL" : editor || uploadFile ? "Editing instructions" : "Paste a YouTube video URL or search VOD Vault"}
                  disabled={isGenerating}
                  value={inputText}
                  onPaste={(event) => {
                    if (isGenerating || editor || (acceptsMedia && uploadFile)) return;
                    const pasted = event.clipboardData.getData("text");
                    if (!pasted) return;
                    event.preventDefault();
                    const trimmed = pasted.trim();
                    if (trimmed !== inputText) cancelPendingPreview();
                    if (clipSourceUrl(trimmed)) onSourceSelected?.();
                    setInputText(trimmed);
                    setError(null);
                  }}
                  onChange={(e) => {
                    if (e.target.value !== inputText) cancelPendingPreview();
                    if ((!acceptsMedia || !uploadFile) && !editor && clipSourceUrl(e.target.value)) onSourceSelected?.();
                    setInputText(e.target.value);
                    if (error) setError(null);
                  }}
                  placeholder={
                    isGenerating
                      ? "Clip generation in progress... please wait for completion"
                      : mode === "faceless" ? "What story should your documentary tell?"
                      : !acceptsMedia ? "Paste a YouTube link…"
                      : uploadFile ? "How should I edit this?"
                      : mode === "talking-head" ? "Drop a recording or describe your edit…"
                      : "Drop a video, paste a YouTube link or search VOD Vault…"
                  }
                  className="h-12 min-w-0 w-full bg-transparent text-base text-[#141519] placeholder:text-text-secondary disabled:opacity-60"
                />
              {!inputText && !isGenerating && <kbd className={styles.shortcut} aria-hidden="true">/</kbd>}
              <button type="submit" aria-label={matches.length ? "Open folder" : editor || (!mode && canEdit && (previewEditor || uploadFile)) ? "Open editor" : "Get clips"}
                disabled={(!acceptsMedia && !normalized) || (!uploadFile && !editor && !normalized && !matches.length && !(!mode && previewEditor && query)) || isGenerating || checkingPreview}>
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
          {!acceptsMedia && inputText.trim() && !normalized && !error && <p role="status" className="text-xs text-zinc-400">Paste one YouTube link without extra text.</p>}
          {mode === "clip" && !limit && <p role="status" className="text-xs text-zinc-300">
            {rates.balance === null ? "Waiting for credit balance…" : "Not enough credits for one clip."}
          </p>}
          <div className={styles.toolbar}>
            {acceptsMedia && <button
              onClick={event => {
                if (isGenerating) {
                  setError("A video is currently being clipped. Please wait for it to finish.");
                  return;
                }
                pulse(event.currentTarget);
                setImporting(true);
              }}
              disabled={isGenerating}
              id="home-upload" title="Attach video, reference or assets" aria-label="Import video" aria-haspopup="dialog"
            >
              <Plus size={18} aria-hidden="true" />
            </button>}
            <button
              type="button" hidden={!!editor || (acceptsMedia && !!uploadFile)} aria-label="Clip settings"
              onClick={() => {
                if (previewAction) return previewAction("Clip settings");
                cancelPendingPreview();
                if (!isGenerating && normalized) {
                  setInputText(normalized);
                }
                setError(null);
                setModalJob(isGenerating ? activeTaskId! : null);
                setIsConfigModalOpen(true);
              }}
              disabled={isGenerating ? !canEditActiveJob || !activeTaskId : !normalized}
              title={isGenerating ? "View this run’s settings and edit unlocked options" : undefined}
              className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-1 hover:text-accent disabled:opacity-50 sm:ml-auto"
            >
              <SlidersHorizontal size={14} aria-hidden="true" />
            </button>
          </div>

        </div>
      </div>

      <div className={styles.workflowRow}>
        <span id="workflow-label">Choose one</span>
        <div role="group" aria-labelledby="workflow-label" className={styles.modes}>
          {workflows.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" aria-pressed={mode === id}
              disabled={isGenerating || workflowLocked(id)}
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
              {workflowLocked(id) && <small>Very soon</small>}
            </button>
          ))}
        </div>
      </div>

      {/* Pre-generation Recipe Configuration Modal */}
      <PreGenConfigModal pricing={rates} count={clipCount} changeCount={setCount}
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
        videoUrl={isGenerating && activeJobUrl ? activeJobUrl : normalized ?? ""}
        initialFolder={destination?.taskId}
        initialPreview={!isGenerating && prefetchedPreview?.url === inputText ? prefetchedPreview.preview : undefined}
        taskId={modalJob}
        onUpdate={onUpdateActiveConfig}
        onConfirm={(config: RecipeConfig) => {
          setIsConfigModalOpen(false);
          if (isGenerating || modalJob) return;
          if (onSubmitUrl) {
            if (normalized) onSubmitUrl(normalized, config);
          }
        }}
        onOpenUpgrade={onOpenUpgrade}
      />
    </div>
  );
}
