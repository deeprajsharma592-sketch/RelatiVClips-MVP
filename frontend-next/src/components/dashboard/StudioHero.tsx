"use client";

import { useEffect, useState, useRef, useImperativeHandle, type Ref } from "react";
import {
  Upload,
  Link2,
  FolderOpen,
  Film,
  Wand2,
  Loader2,
  SlidersHorizontal,
} from "lucide-react";
import PreGenConfigModal, { RecipeConfig } from "./PreGenConfigModal";
import { type SourcePreview } from "./SourceSelection";
import { apiPath } from "@/lib/apiBase";
import { uploadVideoFile, submitLocalVideo, type UpdateActiveTaskOptionsPayload } from "@/lib/api";
import { extractYouTubeVideoId } from "@/lib/youtube";
import { formatSelection, formatTime, readTime, validRange } from "@/lib/sourceRange";
import styles from "@/app/dashboard/dashboard.module.css";

function normalizeYouTubeUrl(value: string) {
  const candidate = value.trim();
  if (!candidate) return null;

  try {
    const parsed = new URL(/^https?:\/\//i.test(candidate) ? candidate : `https://${candidate}`);
    const hostname = parsed.hostname.toLowerCase().replace(/^www\./, "");
    const shortLink = hostname === "youtu.be";
    if (!shortLink && hostname !== "youtube.com" && !hostname.endsWith(".youtube.com")) return null;
    const path = parsed.pathname.replace(/\/$/, "");
    const videoId = shortLink ? path.slice(1)
      : path === "/watch" ? parsed.searchParams.get("v")
      : path.match(/^\/(?:shorts|live|embed|v)\/([^/]+)$/)?.[1];
    return videoId && /^[\w-]{11}$/.test(videoId) ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export interface StudioHeroHandle {
  fillSample: (url: string, configure?: boolean) => void;
  openConfig: () => void;
  closeConfig: () => void;
}

interface StudioHeroProps {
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
  ref,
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
  const [activeTab, setActiveTab] = useState<"clip" | "auto-edit">("clip");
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
  const fileInputRef = useRef<HTMLInputElement>(null);
  const urlInputRef = useRef<HTMLInputElement>(null);
  const previewRequestRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);
  const normalized = normalizeYouTubeUrl(inputText);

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
  }), [isGenerating, activeTaskId]);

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

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (isGenerating) {
      setError("A video is currently being clipped. Please wait for it to finish.");
      return;
    }
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    if (!file.type.startsWith("video/") && !file.name.match(/\.(mp4|mov|avi|mkv|webm)$/i)) {
      setError("Please select a valid video file (MP4, MOV, WEBM).");
      return;
    }

    cancelPendingPreview();
    setError(null);
    setFrom("");
    setTo("");
    setDuration(undefined);
    setUploadFile(file);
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

  const startUpload = async () => {
    if (!uploadFile || !valid || uploadStatus || isGenerating) return;
    setError(null);
    onSourceSelected?.();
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

  return (
    <div className="w-full min-w-0 font-sans">
      <div className={styles.homeCard}>
        <div className="space-y-3 p-3 sm:p-5">
          <div role="group" aria-label="Editing mode" className="flex flex-wrap items-center justify-center gap-1 sm:justify-start">
            <button
              type="button"
              aria-pressed={activeTab === "clip"}
              onClick={() => setActiveTab("clip")}
              className={styles.mode}
            >
              <Film size={16} className="hidden sm:block" aria-hidden="true" />
              <span>Clip long video</span>
            </button>

            <button
              type="button"
              aria-pressed={false}
              aria-disabled="true"
              disabled
              title="Auto-edit footage is coming soon"
              className={styles.mode}
            >
              <Wand2 size={16} className="hidden sm:block" aria-hidden="true" />
              <span>Auto-edit footage</span>
              <span className="whitespace-nowrap rounded-full bg-[#EDE8DD] px-1.5 py-0.5 text-[10px] font-bold text-[#666E7D]">Coming soon</span>
            </button>
          </div>
          {/* Input Bar */}
          {uploadFile ? (
            <form className="space-y-3 text-sm" onSubmit={(event) => { event.preventDefault(); void startUpload(); }}>
              <div className="flex items-center justify-between gap-3">
                <strong className="truncate">{uploadFile.name}</strong>
                {duration && <span className="tabular-nums">{formatTime(Math.floor(duration))}</span>}
                <button type="button" className={styles.chip} disabled={!!uploadStatus}
                  onClick={() => { selectedFile.current = null; setUploadFile(null); setError(null); }}>Cancel</button>
              </div>
              <p className="text-xs text-text-secondary">Leave both times blank for the full video. The full file uploads, then we analyze only your selection.</p>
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
                <button className="rounded bg-accent px-5 py-2 font-semibold text-white disabled:opacity-50"
                  disabled={!valid || !!uploadStatus || isGenerating}>Get clips</button>
              </div>
              {hasRange && <p aria-live="polite" className="text-xs tabular-nums">
                {valid ? formatSelection(end - start) : duration && end > duration
                  ? "Choose an end time within this video."
                  : "Enter an end time after the start in h:mm:ss format."}
              </p>}
              {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
            </form>
          ) : (
          <>
          <form onSubmit={handleUrlSubmit} className="space-y-3">
            <div className="flex flex-col gap-2 rounded-[24px] border border-[#83899A] bg-bg-deep p-2 shadow-[0_2px_6px_rgba(20,21,25,0.06)] transition-[border-color,background-color,box-shadow] duration-200 focus-within:border-accent focus-within:bg-white focus-within:ring-[3px] focus-within:ring-accent/15 sm:flex-row sm:items-center">
              <div className="flex min-w-0 flex-1 items-center px-1.5">
                <Link2 size={18} className="mr-2.5 shrink-0 text-text-secondary" aria-hidden="true" />
                <input
                  ref={urlInputRef}
                  type="text"
                  inputMode="url"
                  autoCapitalize="none"
                  autoCorrect="off"
                  autoComplete="url"
                  spellCheck={false}
                  maxLength={2048}
                  aria-label="YouTube video URL"
                  disabled={isGenerating}
                  value={inputText}
                  onPaste={(event) => {
                    if (isGenerating) return;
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
                    if (normalizeYouTubeUrl(e.target.value)) onSourceSelected?.();
                    setInputText(e.target.value);
                    if (error) setError(null);
                  }}
                  placeholder={
                    isGenerating
                      ? "Clip generation in progress... please wait for completion"
                      : "Drop a YouTube link"
                  }
                  className="h-12 min-w-0 w-full bg-transparent text-base text-[#141519] placeholder:text-text-secondary disabled:opacity-60"
                />
              </div>
              <button
                type="submit"
                disabled={!normalized || isGenerating || checkingPreview}
                className="flex min-h-12 w-full shrink-0 cursor-pointer items-center justify-center gap-2 rounded-[18px]! bg-accent px-6 text-sm font-semibold text-white enabled:bg-(image:--dashboard-primary) enabled:shadow-sm enabled:hover:bg-accent-hover enabled:hover:bg-none enabled:hover:shadow-md disabled:cursor-not-allowed disabled:bg-[#DCE3F5] disabled:text-[#334365] disabled:opacity-85 sm:w-auto"
              >
                {isGenerating ? (
                  <>
                    <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                    <span>Processing...</span>
                  </>
                ) : checkingPreview ? (
                  <>
                    <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                    <span>Checking video...</span>
                  </>
                ) : (
                  "Get clips"
                )}
              </button>
            </div>

            {error && <p role="alert" className="text-xs font-medium text-rose-700">{error}</p>}
          </form>

          {/* Secondary Upload Actions Row */}
          <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-xs font-medium text-text-secondary sm:justify-start">
            <button
              onClick={() => {
                if (isGenerating) {
                  setError("A video is currently being clipped. Please wait for it to finish.");
                  return;
                }
                fileInputRef.current?.click();
              }}
              disabled={isGenerating}
              className={styles.chip}
            >
              <Upload size={14} aria-hidden="true" />
              <span>Upload</span>
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept="video/*"
              disabled={isGenerating}
              onChange={handleFileChange}
              className="hidden"
            />

            <button
              onClick={() => alert("Google Drive integration available on Pro.")}
              disabled={isGenerating}
              className={styles.chip}
            >
              <FolderOpen size={14} aria-hidden="true" />
              <span>Google Drive</span>
            </button>

            <button
              type="button"
              onClick={() => {
                cancelPendingPreview();
                setError(null);
                setModalJob(isGenerating ? activeTaskId! : null);
                setIsConfigModalOpen(true);
              }}
              disabled={isGenerating && (!canEditActiveJob || !activeTaskId)}
              title={isGenerating ? "View this run’s settings and edit unlocked options" : undefined}
              className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-1 hover:text-accent disabled:opacity-50 sm:ml-auto"
            >
              <SlidersHorizontal size={14} aria-hidden="true" />
              Clip settings
            </button>
          </div>

          </>
          )}
          {uploadStatus && (
            <p role="status" className="text-xs font-medium text-accent animate-pulse">{uploadStatus}</p>
          )}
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
