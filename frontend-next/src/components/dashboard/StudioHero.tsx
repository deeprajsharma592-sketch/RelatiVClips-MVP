"use client";

import { useState, useRef } from "react";
import {
  Upload,
  Link2,
  FolderOpen,
  Film,
  Wand2,
  Loader2,
} from "lucide-react";
import PreGenConfigModal, { RecipeConfig } from "./PreGenConfigModal";
import { uploadVideoFile, submitLocalVideo } from "@/lib/api";

function normalizeYouTubeUrl(value: string) {
  const candidate = value.trim();
  if (!candidate) return null;

  try {
    const parsed = new URL(/^https?:\/\//i.test(candidate) ? candidate : `https://${candidate}`);
    const hostname = parsed.hostname.toLowerCase().replace(/^www\./, "");
    const isYouTube =
      hostname === "youtu.be" ||
      hostname === "youtube.com" ||
      hostname.endsWith(".youtube.com");
    return isYouTube ? parsed.toString() : null;
  } catch {
    return null;
  }
}

interface StudioHeroProps {
  onStartProcess?: (taskId: string, template?: string) => void;
  onSubmitUrl?: (url: string, config: RecipeConfig) => void;
  onOpenUpgrade?: () => void;
  isGenerating?: boolean;
}

export default function StudioHero({
  onStartProcess,
  onSubmitUrl,
  onOpenUpgrade,
  isGenerating = false,
}: StudioHeroProps) {
  const [activeTab, setActiveTab] = useState<"clip" | "auto-edit">("clip");
  const [inputText, setInputText] = useState("");
  const [isConfigModalOpen, setIsConfigModalOpen] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleUrlSubmit = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (isGenerating) {
      setError("A video is currently being clipped. Please wait for it to finish.");
      return;
    }
    const normalized = normalizeYouTubeUrl(inputText);
    if (!inputText.trim()) return;

    if (!normalized) {
      setError("Please paste a valid YouTube video link (e.g. youtube.com/watch?v=...)");
      return;
    }

    setInputText(normalized);
    setError(null);
    setIsConfigModalOpen(true);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (isGenerating) {
      setError("A video is currently being clipped. Please wait for it to finish.");
      return;
    }
    const file = e.target.files?.[0];
    if (!file) return;

    if (!file.type.startsWith("video/") && !file.name.match(/\.(mp4|mov|avi|mkv|webm)$/i)) {
      setError("Please select a valid video file (MP4, MOV, WEBM).");
      return;
    }

    setError(null);
    setUploadStatus("Uploading footage to Studio...");

    try {
      const { filePath, fileName } = await uploadVideoFile(file);
      setUploadStatus("Starting AI virality pipeline...");
      const init = await submitLocalVideo(filePath, fileName);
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
      <div className="mx-auto max-w-5xl">
        <div className="flex flex-wrap items-end justify-between gap-x-3">
          <div className="flex flex-wrap items-end gap-1">
            <button
              type="button"
              aria-pressed={activeTab === "clip"}
              onClick={() => setActiveTab("clip")}
              className="flex min-h-11 cursor-pointer items-center gap-2 rounded-t-[20px] px-3 text-xs font-semibold text-[#4B5260] transition hover:text-[#141519] aria-pressed:bg-white aria-pressed:text-[#141519] aria-pressed:ring-1 aria-pressed:ring-[#141519]/10 sm:px-5 sm:text-sm"
            >
              <Film size={16} className="text-[#059669]" aria-hidden="true" />
              <span>Clip long video</span>
            </button>

            <button
              type="button"
              aria-pressed={activeTab === "auto-edit"}
              onClick={() => setActiveTab("auto-edit")}
              className="flex min-h-11 cursor-pointer items-center gap-2 rounded-t-[20px] px-3 text-xs font-semibold text-[#4B5260] transition hover:text-[#141519] aria-pressed:bg-white aria-pressed:text-[#141519] aria-pressed:ring-1 aria-pressed:ring-[#141519]/10 sm:px-5 sm:text-sm"
            >
              <Wand2 size={16} className="text-[#6D28D9]" aria-hidden="true" />
              <span>Auto-edit footage</span>
            </button>
          </div>

        </div>

        <div className="overflow-hidden rounded-b-[32px] rounded-tr-[32px] bg-white ring-1 ring-inset ring-[#141519]/10 shadow-[0_16px_42px_rgba(20,21,25,0.08)]">
          {/* Input Bar */}
          <form onSubmit={handleUrlSubmit} className="space-y-3 px-4 pt-4 sm:px-5 sm:pt-5">
            <div className="relative flex flex-col gap-2 rounded-[24px] border border-[#141519]/14 bg-[#FAF8F3] p-2 transition focus-within:border-[#2546D8] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2546D8]/15 sm:flex-row sm:items-center">
              <div className="flex min-w-0 flex-1 items-center px-1.5">
                <Link2 className="w-4 h-4 text-[#525A69] mr-2.5 shrink-0" />
                <input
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
                    setInputText(pasted.trim());
                    setError(null);
                  }}
                  onChange={(e) => {
                    setInputText(e.target.value);
                    if (error) setError(null);
                  }}
                  placeholder={
                    isGenerating
                      ? "Clip generation in progress... please wait for completion"
                      : "Drop a YouTube link"
                  }
                  className="min-w-0 w-full bg-transparent py-3 text-sm text-[#141519] placeholder-[#666E7D] focus:outline-none disabled:opacity-50"
                />
              </div>
              <button
                type="submit"
                disabled={!inputText.trim() || isGenerating}
                className="flex min-h-11 w-full shrink-0 cursor-pointer items-center justify-center gap-2 rounded-[18px] bg-[#141519] px-5 py-2.5 text-sm font-semibold text-[#FAF8F3] transition enabled:hover:bg-[#2546D8] disabled:cursor-not-allowed disabled:bg-[#E7E3D8] disabled:text-[#666E7D] sm:w-auto"
              >
                {isGenerating ? (
                  <>
                    <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                    <span>Processing...</span>
                  </>
                ) : (
                  "Get clips"
                )}
              </button>
            </div>

            {error && <p className="text-xs font-medium text-rose-700">{error}</p>}
          </form>

          {/* Secondary Upload Actions Row */}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3 px-5 pb-5 pt-3 text-xs font-medium text-[#4B5260]">
            <button
              onClick={() => {
                if (isGenerating) {
                  setError("A video is currently being clipped. Please wait for it to finish.");
                  return;
                }
                fileInputRef.current?.click();
              }}
              disabled={isGenerating}
              className="flex items-center gap-1.5 hover:text-[#141519] transition cursor-pointer disabled:opacity-40"
            >
              <Upload size={14} className="text-[#666E7D]" />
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
              className="flex items-center gap-1.5 hover:text-[#141519] transition cursor-pointer disabled:opacity-40"
            >
              <FolderOpen size={14} className="text-[#666E7D]" />
              <span>Google Drive</span>
            </button>

            <button
              onClick={() => {
                if (isGenerating) {
                  setError("A video is currently being clipped. Please wait for it to finish.");
                  return;
                }
                setIsConfigModalOpen(true);
              }}
              disabled={isGenerating}
              className="ml-auto font-semibold text-[#2546D8] transition hover:text-[#1D3AC7] disabled:opacity-40 cursor-pointer"
            >
              Tune captions &amp; framing
            </button>
          </div>

          {uploadStatus && (
            <p className="px-5 pb-4 text-xs font-medium text-[#2546D8] animate-pulse">{uploadStatus}</p>
          )}
        </div>
      </div>

      {/* Pre-generation Recipe Configuration Modal */}
      <PreGenConfigModal
        isOpen={isConfigModalOpen}
        onClose={() => setIsConfigModalOpen(false)}
        videoUrl={inputText}
        onConfirm={(config: RecipeConfig) => {
          setIsConfigModalOpen(false);
          if (onSubmitUrl) {
            onSubmitUrl(inputText, config);
          }
        }}
        onOpenUpgrade={onOpenUpgrade}
      />
    </div>
  );
}
