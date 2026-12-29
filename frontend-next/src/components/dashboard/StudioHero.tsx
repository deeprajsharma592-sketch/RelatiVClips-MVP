"use client";

import { useEffect, useState, useRef, useImperativeHandle, type Ref } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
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
import { extractYouTubeVideoId, normalizeYouTubeUrl } from "@/lib/youtube";
import { formatSelection, formatTime, readTime, validRange } from "@/lib/sourceRange";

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
  onOpenEdit?: () => void;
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
  onOpenEdit,
  isGenerating = false,
  canEditActiveJob = false,
  activeJobUrl = null,
  activeTaskId,
}: StudioHeroProps) {
  const router = useRouter();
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

  const handleOpenEdit = () => {
    if (onOpenEdit) {
      onOpenEdit();
    } else {
      router.push("/edit");
    }
  };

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
      <div className="mx-auto max-w-5xl overflow-hidden rounded-[24px] border border-[#F2EFE9]/10 bg-[#15171C] text-[#F2EFE9] shadow-[0_20px_56px_rgba(0,0,0,0.48)]">
        <div className="space-y-3.5 p-3.5 sm:p-5">
          <div role="group" aria-label="Editing mode" className="flex flex-wrap items-center justify-center gap-1.5 sm:justify-start">
            <button
              type="button"
              aria-pressed={activeTab === "clip"}
              onClick={() => setActiveTab("clip")}
              className={`inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-full border px-3.5 text-xs font-semibold transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none sm:px-4 sm:text-sm ${
                activeTab === "clip"
                  ? "border-[#4D74FF]/40 bg-[#4D74FF]/14 text-[#F2EFE9]"
                  : "border-transparent bg-transparent text-[#F2EFE9]/[0.62] hover:bg-[#1D2028] hover:text-[#F2EFE9]"
              }`}
            >
              <Film size={15} className="hidden text-[#4D74FF] sm:block" aria-hidden="true" />
              <span>Clip long video</span>
            </button>

            <button
              type="button"
              onClick={handleOpenEdit}
              className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-full border border-[#F2EFE9]/10 bg-[#1D2028]/75 px-3.5 text-xs font-semibold text-[#F2EFE9]/82 transition-colors duration-150 hover:border-[#4D74FF]/45 hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none sm:px-4 sm:text-sm"
            >
              <Wand2 size={15} className="hidden text-[#E8A849] sm:block" aria-hidden="true" />
              <span>Edit Studio</span>
            </button>
          </div>

          {/* Input Bar */}
          {uploadFile ? (
            <form className="space-y-3 text-sm" onSubmit={(event) => { event.preventDefault(); void startUpload(); }}>
              <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#0E0F12] px-3.5 py-2.5">
                <strong className="truncate font-semibold text-[#F2EFE9]">{uploadFile.name}</strong>
                {duration && <span className="shrink-0 font-mono text-xs tabular-nums text-[#F2EFE9]/[0.62]">{formatTime(Math.floor(duration))}</span>}
                <button
                  type="button"
                  disabled={!!uploadStatus}
                  onClick={() => { selectedFile.current = null; setUploadFile(null); setError(null); }}
                  className="inline-flex min-h-8 shrink-0 cursor-pointer items-center rounded-full border border-[#F2EFE9]/12 bg-[#1D2028] px-3 text-xs font-medium text-[#F2EFE9]/80 transition-colors hover:border-[#F2EFE9]/24 hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Cancel
                </button>
              </div>
              <p className="text-xs text-[#F2EFE9]/[0.62]">Leave both times blank for the full video. The full file uploads, then we analyze only your selection.</p>
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-xs font-medium text-[#F2EFE9]/78">
                  Start
                  <input
                    className="mt-1.5 block w-28 rounded-lg border border-[#F2EFE9]/12 bg-[#0E0F12] px-2.5 py-2 text-sm text-[#F2EFE9] placeholder:text-[#F2EFE9]/35 tabular-nums focus:border-[#4D74FF] focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-50"
                    value={from}
                    onChange={e => setFrom(e.target.value)}
                    placeholder="0:00:00"
                    disabled={!!uploadStatus}
                  />
                </label>
                <label className="text-xs font-medium text-[#F2EFE9]/78">
                  End
                  <input
                    className="mt-1.5 block w-28 rounded-lg border border-[#F2EFE9]/12 bg-[#0E0F12] px-2.5 py-2 text-sm text-[#F2EFE9] placeholder:text-[#F2EFE9]/35 tabular-nums focus:border-[#4D74FF] focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-50"
                    value={to}
                    onChange={e => setTo(e.target.value)}
                    placeholder="h:mm:ss"
                    disabled={!!uploadStatus}
                  />
                </label>
                <label className="text-xs font-medium text-[#F2EFE9]/78">
                  Caption and title language
                  <select
                    className="mt-1.5 block rounded-lg border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 py-2 text-sm text-[#F2EFE9] focus:border-[#4D74FF] focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:opacity-50"
                    disabled={!!uploadStatus}
                    value={uploadLanguage}
                    onChange={event => setUploadLanguage(event.target.value as typeof uploadLanguage)}
                  >
                    <option value="en" className="bg-[#15171C] text-[#F2EFE9]">English</option>
                    <option value="hi" className="bg-[#15171C] text-[#F2EFE9]">Hindi (हिन्दी)</option>
                    <option value="hinglish" className="bg-[#15171C] text-[#F2EFE9]">Hinglish (Roman Hindi)</option>
                  </select>
                </label>
                <button
                  className="min-h-10 cursor-pointer rounded-xl bg-[#4D74FF] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:bg-[#1D2028] disabled:text-[#F2EFE9]/35"
                  disabled={!valid || !!uploadStatus || isGenerating}
                >
                  Get clips
                </button>
              </div>
              {hasRange && (
                <p aria-live="polite" className={`text-xs tabular-nums ${valid ? "text-[#7C9BFF]" : "text-[#E8A849]"}`}>
                  {valid ? formatSelection(end - start) : duration && end > duration
                    ? "Choose an end time within this video."
                    : "Enter an end time after the start in h:mm:ss format."}
                </p>
              )}
              {error && <p role="alert" className="text-xs font-medium text-[#F87171]">{error}</p>}
            </form>
          ) : (
            <>
              <form onSubmit={handleUrlSubmit} className="space-y-3">
                <div className="flex flex-col gap-2 rounded-[20px] border border-[#F2EFE9]/12 bg-[#0E0F12] p-2 shadow-[inset_0_1px_0_rgba(242,239,233,0.04)] transition-[border-color,box-shadow] duration-200 focus-within:border-[#4D74FF] focus-within:ring-[3px] focus-within:ring-[#4D74FF]/20 sm:flex-row sm:items-center">
                  <div className="flex min-w-0 flex-1 items-center px-2">
                    <Link2 size={18} className="mr-2.5 shrink-0 text-[#F2EFE9]/48" aria-hidden="true" />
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
                      className="h-12 min-w-0 w-full bg-transparent text-base text-[#F2EFE9] placeholder:text-[#F2EFE9]/42 focus:outline-none disabled:opacity-60"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={!normalized || isGenerating || checkingPreview}
                    className="flex min-h-12 w-full shrink-0 cursor-pointer items-center justify-center gap-2 rounded-[14px] bg-[#4D74FF] px-6 text-sm font-semibold text-white transition-colors duration-150 enabled:shadow-[0_6px_20px_rgba(77,116,255,0.28)] enabled:hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:border disabled:border-[#F2EFE9]/[0.06] disabled:bg-[#1D2028] disabled:text-[#F2EFE9]/35 motion-reduce:transition-none sm:w-auto"
                  >
                    {isGenerating ? (
                      <>
                        <Loader2 size={15} className="animate-spin text-[#E8A849]" aria-hidden="true" />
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

                {error && <p role="alert" className="text-xs font-medium text-[#F87171]">{error}</p>}
              </form>

              {/* Secondary Upload Actions Row */}
              <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1.5 text-xs font-medium text-[#F2EFE9]/[0.62] sm:justify-start">
                <button
                  type="button"
                  onClick={() => {
                    if (isGenerating) {
                      setError("A video is currently being clipped. Please wait for it to finish.");
                      return;
                    }
                    fileInputRef.current?.click();
                  }}
                  disabled={isGenerating}
                  className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border border-[#F2EFE9]/10 bg-[#1D2028]/75 px-3.5 text-xs font-medium text-[#F2EFE9]/80 transition-colors duration-150 enabled:hover:border-[#4D74FF]/45 enabled:hover:bg-[#4D74FF]/14 enabled:hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-45 motion-reduce:transition-none"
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
                  type="button"
                  onClick={() => alert("Google Drive integration available on Pro.")}
                  disabled={isGenerating}
                  className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border border-[#F2EFE9]/10 bg-[#1D2028]/75 px-3.5 text-xs font-medium text-[#F2EFE9]/80 transition-colors duration-150 enabled:hover:border-[#4D74FF]/45 enabled:hover:bg-[#4D74FF]/14 enabled:hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-45 motion-reduce:transition-none"
                >
                  <FolderOpen size={14} aria-hidden="true" />
                  <span>Google Drive</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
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
                  className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-2.5 text-[#F2EFE9]/75 transition-colors hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-45 motion-reduce:transition-none sm:ml-auto"
                >
                  <SlidersHorizontal size={14} aria-hidden="true" />
                  <span>Clip settings</span>
                </button>
              </div>
            </>
          )}

          {uploadStatus && (
            <p role="status" className="text-xs font-medium text-[#E8A849] animate-pulse motion-reduce:animate-none">
              {uploadStatus}
            </p>
          )}
        </div>

        {/* Secondary Edit Studio Bar */}
        <div className="border-t border-[#F2EFE9]/[0.08] bg-[#0E0F12]/60">
          <button
            type="button"
            onClick={handleOpenEdit}
            className="group flex w-full cursor-pointer flex-wrap items-center justify-between gap-2 px-4 py-3 text-left transition-colors duration-150 hover:bg-[#1D2028]/65 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none sm:px-5"
          >
            <span className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-[#F2EFE9]">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[#F2EFE9]/10 bg-[#1D2028] text-[#4D74FF] transition-colors group-hover:border-[#4D74FF]/45 group-hover:bg-[#4D74FF]/14 motion-reduce:transition-none">
                <Wand2 size={14} aria-hidden="true" />
              </span>
              <span>Or open RelatiV Edit</span>
            </span>

            <span className="inline-flex items-center gap-2 text-xs text-[#F2EFE9]/[0.58] transition-colors group-hover:text-[#F2EFE9] motion-reduce:transition-none">
              <span>Talking Head &amp; Faceless</span>
              <ArrowRight
                size={14}
                aria-hidden="true"
                className="text-[#4D74FF] transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transform-none motion-reduce:transition-none"
              />
            </span>
          </button>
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
