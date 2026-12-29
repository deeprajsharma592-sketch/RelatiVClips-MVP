"use client";

import { useAuth } from "@/lib/AuthContext";
import { readFinishing, saveFinishing, type FinishingKey } from "@/lib/finishing";
import ClipAssetPicker from "./ClipAssetPicker";
import type { Asset } from "@/lib/assetLibrary";
import { getLiveSettings, uploadClipAssets, type UpdateActiveTaskOptionsPayload } from "@/lib/api";
import SourceSelection, { type SourcePreview } from "./SourceSelection";
import { initialModalSourceRange, type SourceRange } from "@/lib/sourceRange";
import { extractYouTubeVideoId } from "@/lib/youtube";
import ClipSizePreview from "./ClipSizePreview";
import type { ClipRatio } from "@/lib/clipSize";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { changedSettings, locksFor, savedRange, type LiveSettings } from "@/lib/liveClipSettings";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import {
  X,
  Zap,
  Sliders,
  LockKeyhole,
  Type,
  Layers,
  Film,
  Check,
  ChevronDown,
} from "lucide-react";
import registry from "@/lib/caption_styles.json";
import type { CaptionStyleValue } from "./CaptionStylePicker";

export type HookStyle = "editorial" | "statement" | "sunset" | "classic";

export interface RecipeConfig {
  template:
    | "podcast"
    | "streamer"
    | "gaming"
    | "educational"
    | "advertisers"
    | "realestate"
    | "entertainment"
    | "agencies"
    | "church"
    | "marketers"
    | "ecommerce"
    | "general"
    | string;
  hookStyle: HookStyle;
  enableAutoHook: boolean;
  enableAiEmojis: boolean;
  enableMotionGraphics: boolean;
  enableSpeechCleanup: boolean;
  enableAudioEnhance: boolean;
  enableAutoSfx: boolean;
  includeNaturalTail: boolean;
  includeThumbnailOutro: boolean;
  enableEditing: boolean;
  clipCount: number;
  copyrightCheck: boolean;
  aspectRatio: ClipRatio;
  sourceRange?: SourceRange;
  folderTaskId?: string;
  assetIds?: string[];
  captionStyle: CaptionStyleValue;
}

const BASE_CREDITS_PER_CLIP = 200;
const SHOW_AI_POLISH = false;
const EDIT_POLISH_CREDITS_PER_CLIP = 50;

interface PreGenConfigModalProps {
  isOpen: boolean;
  onClose: () => void;
  onRemove: () => void;
  videoUrl: string;
  onConfirm: (config: RecipeConfig) => void;
  onOpenUpgrade?: () => void;
  taskId?: string | null;
  onUpdate?: (id: string, patch: UpdateActiveTaskOptionsPayload) => Promise<void>;
  initialPreview?: SourcePreview | null;
}

const NICHE_OPTIONS = [
  { value: "podcast", label: "Podcast & Interview" },
  { value: "streamer", label: "Creator & Streamer" },
  { value: "educational", label: "Educational & Commentary" },
  { value: "gaming", label: "Gaming & Esports" },
  { value: "advertisers", label: "Business & Tech" },
  { value: "entertainment", label: "Entertainment & Media" },
  { value: "general", label: "General & Vlog" },
];

const CAPTION_PRESETS = Object.values(registry.presets);

const CAPTION_LANGUAGE_CARDS: Array<{
  value: "en" | "hi" | "hinglish";
  label: string;
  preview: string;
  note: string;
}> = [
  { value: "en", label: "English", preview: "started", note: "English captions" },
  { value: "hi", label: "Hindi", preview: "शुरू हुआ", note: "Devanagari captions" },
  { value: "hinglish", label: "Hinglish", preview: "shuru hua", note: "Roman Hindi captions" },
];

const POSITION_OPTIONS = [
  { value: "auto", label: "Auto" },
  { value: "lower", label: "Lower Third" },
  { value: "middle", label: "Center" },
  { value: "upper", label: "Upper Third" },
];

const ACCENT_COLORS = [
  { name: "yellow", hex: "#FACC15", label: "Yellow" },
  { name: "white", hex: "#FFFFFF", label: "White" },
  { name: "green", hex: "#22C55E", label: "Green" },
  { name: "red", hex: "#EF4444", label: "Red" },
  { name: "cyan", hex: "#06B6D4", label: "Cyan" },
  { name: "purple", hex: "#A855F7", label: "Purple" },
];

export default function PreGenConfigModal(props: PreGenConfigModalProps) {
  const { user } = useAuth();
  if (!props.isOpen || typeof document === "undefined") return null;
  return props.taskId
    ? <ActiveSettings key={props.taskId} {...props} taskId={props.taskId} />
    : <SettingsForm key={user?.id} {...props} owner={user?.id} />;
}

function ActiveSettings(props: PreGenConfigModalProps & { taskId: string }) {
  const [job, setJob] = useState<LiveSettings>();
  const [error, setError] = useState("");
  const { taskId } = props;
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const data = await getLiveSettings(taskId, controller.signal);
        if (controller.signal.aborted) return;
        setJob(data);
        setError("");
        if (data.phase === "locked") return;
      } catch {
        if (controller.signal.aborted) return;
        setError("Couldn’t refresh settings. Retrying…");
      }
      timer = setTimeout(refresh, 2500);
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [taskId]);
  if (!job) {
    return createPortal(
      <div className="fixed inset-0 z-50 grid place-items-center bg-[#07080B]/80 p-4 backdrop-blur-md">
        <div role="status" className="rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-5 text-sm text-[#F2EFE9] shadow-[0_24px_64px_rgba(0,0,0,0.6)]">
          {error || "Loading clip settings…"}
          <button
            type="button"
            onClick={props.onClose}
            className="ml-4 cursor-pointer rounded font-medium text-[#7C9BFF] hover:text-[#9CB3FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            Close
          </button>
        </div>
      </div>,
      document.body
    );
  }
  return <SettingsForm {...props} videoUrl={job.url || props.videoUrl} job={job} refreshError={error} />;
}

function LockedNote({ children }: { children: string }) {
  return (
    <p className="flex items-center gap-1.5 text-xs font-medium text-[#F2EFE9]/[0.62]">
      <LockKeyhole size={13} className="text-[#E8A849]" aria-hidden />
      {children}
    </p>
  );
}

function useFinishing(owner: string | undefined, key: FinishingKey, initial: boolean) {
  const [value, setValue] = useState(() => readFinishing(owner, key, initial));
  return [value, (next: boolean) => {
    setValue(next);
    saveFinishing(owner, key, next);
  }] as const;
}

// Only new jobs receive an owner for preference storage.
function SettingsForm({
  owner,
  isOpen,
  onClose,
  onRemove,
  videoUrl,
  onConfirm,
  job,
  onUpdate,
  refreshError,
  initialPreview,
}: PreGenConfigModalProps & { owner?: string; job?: LiveSettings; refreshError?: string }) {
  const prefersReducedMotion = useReducedMotion();
  const locks = locksFor(job?.phase);
  const isEditingActiveJob = !!job;
  const hasYouTubeSource = Boolean(extractYouTubeVideoId(videoUrl));
  const [rangeEdited, setRangeEdited] = useState(false);
  const [templateDraft, setTemplate] = useState(job ? job.niche || "general" : "podcast");
  const template = locks.niche ? job?.niche || "general" : templateDraft;
  const [sourceRange, setSourceRange] = useState<SourceRange | null | undefined>(() =>
    initialModalSourceRange(hasYouTubeSource, initialPreview, savedRange(job))
  );
  const [checkingDuration, setCheckingDuration] = useState<boolean>(() =>
    Boolean(!job && hasYouTubeSource && !(initialPreview && initialPreview.duration > 0))
  );
  const [folderDraft, setFolderTaskId] = useState(job?.folder_task_id ?? undefined);
  const folderTaskId = locks.folder ? job?.folder_task_id ?? undefined : folderDraft;
  const [ratioDraft, setAspectRatio] = useState<ClipRatio>(job?.aspect_ratio || "9:16");
  const aspectRatio = locks.render ? job?.aspect_ratio || "9:16" : ratioDraft;
  const [copyrightCheck, setCopyrightCheck] = useFinishing(owner, "copyright", !!job?.copyright_check);
  const [clipCount, setClipCount] = useState(job?.clip_count || 2);
  const style = job?.caption_style;
  const [presetDraft, setCaptionPreset] = useState<CaptionStyleValue["preset"]>(style?.preset || "impact");
  const [languageDraft, setCaptionLanguage] = useState(style?.overrides?.language || "en");
  const [positionDraft, setCaptionPosition] = useState(style?.overrides?.position_mode || "auto");
  const [colorDraft, setColorway] = useState(style?.overrides?.colorway || "yellow");
  const captionPreset = locks.render ? style?.preset || "impact" : presetDraft;
  const captionLanguage = locks.render ? style?.overrides?.language || "en" : languageDraft;
  const captionPosition = locks.render ? style?.overrides?.position_mode || "auto" : positionDraft;
  const colorway = locks.render ? style?.overrides?.colorway || "yellow" : colorDraft;

  // Finisher, AI polish & Endscreen toggles
  const [polishSelected, setEnableEditing] = useState(false);
  const enableEditing = SHOW_AI_POLISH && polishSelected;
  const [outroDraft, setIncludeThumbnailOutro] = useFinishing(owner, "outro", !job || job.thumbnail_outro_seconds > 0);
  const includeThumbnailOutro = locks.finishing ? !!job?.thumbnail_outro_seconds : outroDraft;
  const [tailDraft, setIncludeNaturalTail] = useFinishing(owner, "tail", !job || job.tail_buffer_seconds > 0);
  const includeNaturalTail = locks.finishing ? !!job?.tail_buffer_seconds : tailDraft;

  const [assets, setAssets] = useState<Asset[]>([]);
  const [uploading, setUploading] = useState("");
  const [assetError, setAssetError] = useState("");
  const creditsPerClip = BASE_CREDITS_PER_CLIP + (enableEditing ? EDIT_POLISH_CREDITS_PER_CLIP : 0);
  const totalCredits = job?.reserved ?? clipCount * creditsPerClip;

  useEffect(() => {
    if (!isOpen || typeof document === "undefined") return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !uploading) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [isOpen, uploading, onClose]);

  if (!isOpen || typeof document === "undefined") return null;

  const waitingForDuration = !job && !locks.range && checkingDuration;
  const invalidRange = !locks.range && sourceRange === null && (!job || rangeEdited);
  const handleStart = async () => {
    if (uploading || invalidRange || waitingForDuration || refreshError) return;
    let assetIds: string[] | undefined;
    if (!isEditingActiveJob && assets.length) {
      setAssetError("");
      setUploading("Preparing assets…");
      try {
        assetIds = await uploadClipAssets(assets.map(asset => asset.file), setUploading);
      } catch (error) {
        setAssetError(error instanceof Error ? error.message : "Asset upload failed. Try again.");
        return;
      } finally {
        setUploading("");
      }
    }
    const captionStyle: CaptionStyleValue = {
      preset: captionPreset,
      overrides: {
        colorway,
        position_mode: captionPosition,
        language: captionLanguage,
      },
    };

    const config: RecipeConfig = {
      template,
      hookStyle: "statement",
      enableAutoHook: true,
      enableAiEmojis: false,
      enableMotionGraphics: enableEditing,
      enableSpeechCleanup: true,
      enableAudioEnhance: true,
      enableAutoSfx: false,
      includeNaturalTail,
      includeThumbnailOutro,
      enableEditing,
      clipCount,
      copyrightCheck,
      aspectRatio,
      sourceRange: sourceRange ?? undefined,
      folderTaskId,
      assetIds,
      captionStyle,
    };
    if (!job) return onConfirm(config);
    const patch = changedSettings(job, config, rangeEdited);
    if (!Object.keys(patch).length) return onClose();
    if (!onUpdate) return;
    setUploading("Saving changes…");
    setAssetError("");
    try {
      await onUpdate(job.task_id, patch);
      onClose();
    } catch (err) {
      setAssetError(err instanceof Error ? err.message : "Couldn’t save settings. Try again.");
    } finally {
      setUploading("");
    }
  };

  return createPortal(
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080B]/80 p-3 backdrop-blur-md sm:p-5">
        {/* Backdrop */}
        <motion.div
          initial={prefersReducedMotion ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={prefersReducedMotion ? undefined : { opacity: 0 }}
          onClick={uploading ? undefined : onClose}
          className="absolute inset-0 cursor-pointer"
        />

        {/* Modal Window */}
        <motion.div
          initial={prefersReducedMotion ? false : { opacity: 0, scale: 0.97, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={prefersReducedMotion ? undefined : { opacity: 0, scale: 0.97, y: 12 }}
          transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.2, ease: "easeOut" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="clip-settings-title"
          className="relative z-10 max-h-[92vh] w-full max-w-[850px] overflow-y-auto rounded-2xl border border-[#F2EFE9]/10 bg-[#15171C] p-5 font-sans text-[#F2EFE9] shadow-[0_32px_90px_rgba(0,0,0,0.72)] sm:p-7"
        >
          {/* Subtle top edge cobalt hairline */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-[#4D74FF]/50 to-transparent"
          />

          {/* Header */}
          <div className="flex items-center justify-between border-b border-[#F2EFE9]/[0.08] pb-4">
            <div>
              <h2 id="clip-settings-title" className="flex items-center gap-2 text-base font-bold tracking-tight text-[#F2EFE9] sm:text-lg">
                <Sliders size={16} className="text-[#4D74FF]" aria-hidden="true" />
                Clip Settings
              </h2>
              {isEditingActiveJob && (
                <p className="mt-0.5 text-xs text-[#F2EFE9]/[0.62]">
                  <span role="status">
                    {job?.phase === "locked" ? "Settings are locked for this run." :
                    job?.phase === "render" ? "Rendering clips. You can still change the destination folder." :
                    job?.phase === "segments" ? "Downloading segments. Captions and clip size are still editable." :
                    job?.phase === "selection" ? "Selecting clips. Captions, size and finishing are still editable." :
                    job?.phase === "source" ? "Processing the source. The trim range is locked." :
                    "Queued. You can adjust the range until source processing starts."}
                  </span>
                </p>
              )}
            </div>

            <button
              type="button"
              onClick={uploading ? undefined : onClose}
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9]/68 transition-colors hover:border-[#F2EFE9]/20 hover:bg-[#262A35] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
              aria-label="Close modal"
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="grid items-start gap-5 pt-5 md:grid-cols-[minmax(0,1fr)_300px]">
            <div inert={!!uploading || !!refreshError} className="min-w-0 space-y-4">
              {locks.range && <LockedNote>Source range locked for processing</LockedNote>}
              <SourceSelection
                key={locks.range ? "fixed" : "editable"}
                url={videoUrl}
                remove={job ? undefined : onRemove}
                onRange={setSourceRange}
                onDurationLoading={setCheckingDuration}
                rangeLocked={locks.range}
                folderLocked={locks.folder}
                initialRange={savedRange(job)}
                onEditRange={() => setRangeEdited(true)}
                folder={folderTaskId}
                onFolder={setFolderTaskId}
                initialPreview={initialPreview}
              />
              {job && <LockedNote>Assets, clip count and copyright check are set at submission.</LockedNote>}
              <fieldset disabled={!!job} className="min-w-0 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed">
                <ClipAssetPicker
                  selected={assets}
                  lockedCount={job?.asset_count}
                  onChange={items => { setAssets(items); setAssetError(""); }}
                />
              </fieldset>
              {locks.niche && <LockedNote>Content niche locked for clip selection</LockedNote>}
              <fieldset disabled={locks.niche} className="min-w-0 disabled:opacity-65 disabled:[&_select]:cursor-not-allowed">
                {/* 1. Niche Dropdown */}
                <div className="space-y-1.5">
                  <label className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                    <Layers size={13} className="text-[#4D74FF]" aria-hidden="true" />
                    Content Niche
                  </label>
                  <div className="relative">
                    <select
                      aria-label="Content niche"
                      value={template}
                      onChange={(e) => setTemplate(e.target.value as RecipeConfig["template"])}
                      className="h-11 w-full cursor-pointer appearance-none rounded-xl border border-[#F2EFE9]/12 bg-[#0E0F12] px-3.5 pr-10 text-xs font-medium text-[#F2EFE9] outline-none transition-colors hover:border-[#F2EFE9]/24 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/25 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                    >
                      {!NICHE_OPTIONS.some(opt => opt.value === template) && (
                        <option value={template} className="bg-[#15171C] text-[#F2EFE9]">{template}</option>
                      )}
                      {NICHE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value} className="bg-[#15171C] py-1 text-[#F2EFE9]">
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    <div className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#F2EFE9]/55">
                      <ChevronDown size={14} aria-hidden="true" />
                    </div>
                  </div>
                </div>
              </fieldset>

              <fieldset disabled={!!job} className="min-w-0 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed">
                <div className="space-y-1.5">
                  <label className="flex items-center justify-between text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                    <span className="flex items-center gap-1.5">
                      <Film size={13} className="text-[#4D74FF]" aria-hidden="true" />
                      Number of Clips
                    </span>
                  </label>
                  <div className="grid grid-cols-4 gap-2">
                    {[1, 2, 3, 4].map((count) => {
                      const isSelected = clipCount === count;
                      return (
                        <button
                          key={count}
                          type="button"
                          onClick={() => setClipCount(count)}
                          aria-pressed={isSelected}
                          className={`h-10 cursor-pointer rounded-xl border text-xs font-semibold tabular-nums transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                            isSelected
                              ? "border-[#4D74FF] bg-[#4D74FF] text-white shadow-[0_4px_14px_rgba(77,116,255,0.28)]"
                              : "border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9]/75 hover:border-[#F2EFE9]/22 hover:text-[#F2EFE9]"
                          }`}
                        >
                          {count} {count === 1 ? "Clip" : "Clips"}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </fieldset>

              {locks.render && <LockedNote>Captions and clip size locked for rendering</LockedNote>}
              <fieldset disabled={locks.render} className="min-w-0 space-y-4 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed disabled:[&_select]:cursor-not-allowed">
                {/* 2. Caption style + language cards */}
                <div className="space-y-1.5">
                  <label className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                    <Type size={13} className="text-[#4D74FF]" aria-hidden="true" />
                    Caption Style
                  </label>
                  <div className="relative">
                    <select
                      aria-label="Caption style"
                      value={captionPreset}
                      onChange={(e) => setCaptionPreset(e.target.value as CaptionStyleValue["preset"])}
                      className="h-11 w-full cursor-pointer appearance-none rounded-xl border border-[#F2EFE9]/12 bg-[#0E0F12] px-3.5 pr-10 text-xs font-medium text-[#F2EFE9] outline-none transition-colors hover:border-[#F2EFE9]/24 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/25 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                    >
                      {!CAPTION_PRESETS.some(p => p.id === captionPreset) && (
                        <option value={captionPreset} className="bg-[#15171C] text-[#F2EFE9]">{captionPreset}</option>
                      )}
                      {CAPTION_PRESETS.map((p) => (
                        <option key={p.id} value={p.id} className="bg-[#15171C] py-1 text-[#F2EFE9]">
                          {p.label}
                        </option>
                      ))}
                    </select>
                    <div className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#F2EFE9]/55">
                      <ChevronDown size={14} aria-hidden="true" />
                    </div>
                  </div>
                </div>

                <fieldset className="space-y-2">
                  <legend className="text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                    Caption language
                  </legend>
                  <div className="grid grid-cols-3 gap-2">
                    {CAPTION_LANGUAGE_CARDS.map((lang) => {
                      const isSelected = captionLanguage === lang.value;
                      return (
                        <button
                          key={lang.value}
                          type="button"
                          aria-pressed={isSelected}
                          onClick={() => setCaptionLanguage(lang.value)}
                          className={`group cursor-pointer overflow-hidden rounded-xl border p-2.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                            isSelected
                              ? "border-[#4D74FF] bg-[#1D2028] ring-2 ring-[#4D74FF]/25"
                              : "border-[#F2EFE9]/10 bg-[#1D2028]/55 hover:border-[#F2EFE9]/22 hover:bg-[#1D2028]"
                          }`}
                        >
                          <span className="flex h-14 items-center justify-center rounded-lg border border-[#F2EFE9]/[0.06] bg-[#0E0F12] px-1">
                            <span
                              className={`text-center font-extrabold leading-none text-[#F2EFE9] ${
                                lang.value === "hi" ? "text-[19px]" : "text-[18px]"
                              }`}
                            >
                              {lang.preview}
                            </span>
                          </span>
                          <span className="mt-2 flex items-center justify-between">
                            <span className="text-[12px] font-semibold text-[#F2EFE9]">{lang.label}</span>
                            {isSelected && <Check size={12} className="text-[#4D74FF]" aria-hidden="true" />}
                          </span>
                          <span className="mt-0.5 block text-[10px] leading-snug text-[#F2EFE9]/55">
                            {lang.note}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                  <p className="text-xs text-[#F2EFE9]/55">Applies to captions, titles and descriptions. Audio stays original.</p>
                </fieldset>

                {/* 3. Captions: Position Dropdown & Accent Color Row */}
                <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                  {/* Position */}
                  <div className="space-y-1.5">
                    <label className="text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                      Caption Position
                    </label>
                    <div className="relative">
                      <select
                        value={captionPosition}
                        onChange={(e) =>
                          setCaptionPosition(e.target.value as "auto" | "lower" | "middle" | "upper")
                        }
                        className="h-11 w-full cursor-pointer appearance-none rounded-xl border border-[#F2EFE9]/12 bg-[#0E0F12] px-3.5 pr-10 text-xs font-medium text-[#F2EFE9] outline-none transition-colors hover:border-[#F2EFE9]/24 focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/25 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
                      >
                        {POSITION_OPTIONS.map((pos) => (
                          <option key={pos.value} value={pos.value} className="bg-[#15171C] py-1 text-[#F2EFE9]">
                            {pos.label}
                          </option>
                        ))}
                      </select>
                      <div className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#F2EFE9]/55">
                        <ChevronDown size={14} aria-hidden="true" />
                      </div>
                    </div>
                  </div>

                  {/* Accent Color Swatches */}
                  <div className="space-y-1.5">
                    <label className="text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                      Accent Color
                    </label>
                    <div className="flex h-11 items-center justify-between rounded-xl border border-[#F2EFE9]/12 bg-[#0E0F12] px-3">
                      {ACCENT_COLORS.map((color) => {
                        const isSelected = colorway === color.name;
                        return (
                          <button
                            key={color.name}
                            type="button"
                            onClick={() => setColorway(color.name)}
                            title={color.label}
                            aria-label={`${color.label} accent`}
                            aria-pressed={isSelected}
                            className={`relative flex h-6 w-6 cursor-pointer items-center justify-center rounded-full transition-transform focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transform-none ${
                              isSelected
                                ? "scale-110 ring-2 ring-[#F2EFE9] ring-offset-2 ring-offset-[#0E0F12]"
                                : "opacity-80 hover:scale-105 hover:opacity-100"
                            }`}
                            style={{ backgroundColor: color.hex }}
                          >
                            {isSelected && (
                              <Check
                                size={11}
                                aria-hidden="true"
                                className={color.name === "white" || color.name === "yellow" ? "text-[#0E0F12]" : "text-white"}
                              />
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </fieldset>

              {locks.finishing && <LockedNote>Finishing locked for segment downloads</LockedNote>}
              <fieldset disabled={locks.finishing} className="min-w-0 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed">
                {/* 4. AI Polish, Finishing & End Screen */}
                <div className="space-y-3 pt-2">
                  <label className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight text-[#F2EFE9]/82">
                    <Film size={13} className="text-[#E8A849]" aria-hidden="true" />
                    Finishing
                  </label>

                  {SHOW_AI_POLISH && (
                    <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/75 p-3.5">
                      <div>
                        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-[#F2EFE9]">
                          <span>AI motion &amp; polish</span>
                          <span className="rounded-full border border-[#4D74FF]/35 bg-[#4D74FF]/14 px-2 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-[#9CB3FF]">
                            +50 credits/clip
                          </span>
                        </div>
                      </div>
                      <button
                        type="button"
                        role="switch"
                        aria-label="AI Motion & Director Polish (+50 credits/clip)"
                        aria-checked={enableEditing}
                        onClick={() => setEnableEditing(!enableEditing)}
                        className={`relative h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                          enableEditing ? "bg-[#4D74FF]" : "border border-[#F2EFE9]/15 bg-[#0E0F12]"
                        }`}
                      >
                        <div
                          className={`h-5 w-5 transform rounded-full bg-[#F2EFE9] shadow-md transition-transform motion-reduce:transition-none ${
                            enableEditing ? "translate-x-5" : "translate-x-0"
                          }`}
                        />
                      </button>
                    </div>
                  )}

                  <fieldset disabled={!!job} className="min-w-0 disabled:opacity-70 disabled:[&_button]:cursor-not-allowed">
                    <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/75 p-3.5">
                      <div>
                        <div className="text-xs font-semibold text-[#F2EFE9]">Copyright risk review</div>
                        <p id="copyright-help" className="mt-1 text-xs leading-relaxed text-[#F2EFE9]/[0.62]">
                          Flags possible third-party music, footage or unclear ownership. We limit flagged clips to 59 seconds and pause YouTube auto-upload for your review.
                          <span className="mt-1 block font-medium text-[#F2EFE9]/78">This review can miss copyrighted content. It cannot confirm permission or prevent claims, blocks or strikes.</span>
                        </p>
                      </div>
                      <button
                        type="button"
                        role="switch"
                        aria-label="Copyright risk review"
                        aria-describedby="copyright-help"
                        aria-checked={copyrightCheck}
                        onClick={() => setCopyrightCheck(!copyrightCheck)}
                        className={`h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                          copyrightCheck ? "bg-[#4D74FF]" : "border border-[#F2EFE9]/15 bg-[#0E0F12]"
                        }`}
                      >
                        <span
                          className={`block h-5 w-5 rounded-full bg-[#F2EFE9] shadow transition-transform motion-reduce:transition-none ${
                            copyrightCheck ? "translate-x-5" : "translate-x-0"
                          }`}
                        />
                      </button>
                    </div>
                  </fieldset>

                  {/* Blurred Thumbnail Outro Toggle */}
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/75 p-3.5">
                    <div>
                      <div className="text-xs font-semibold text-[#F2EFE9]">
                        Blurred outro · 4s
                      </div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-label="Blurred outro · 4s"
                      aria-checked={includeThumbnailOutro}
                      onClick={() => setIncludeThumbnailOutro(!includeThumbnailOutro)}
                      className={`relative h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                        includeThumbnailOutro ? "bg-[#4D74FF]" : "border border-[#F2EFE9]/15 bg-[#0E0F12]"
                      }`}
                    >
                      <div
                        className={`h-5 w-5 transform rounded-full bg-[#F2EFE9] shadow-md transition-transform motion-reduce:transition-none ${
                          includeThumbnailOutro ? "translate-x-5" : "translate-x-0"
                        }`}
                      />
                    </button>
                  </div>

                  {/* Natural ending · 5s */}
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/75 p-3.5">
                    <div>
                      <div className="text-xs font-semibold text-[#F2EFE9]">
                        Natural ending · 5s
                      </div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-label="Natural ending · 5s"
                      aria-checked={includeNaturalTail}
                      onClick={() => setIncludeNaturalTail(!includeNaturalTail)}
                      className={`relative h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${
                        includeNaturalTail ? "bg-[#4D74FF]" : "border border-[#F2EFE9]/15 bg-[#0E0F12]"
                      }`}
                    >
                      <div
                        className={`h-5 w-5 transform rounded-full bg-[#F2EFE9] shadow-md transition-transform motion-reduce:transition-none ${
                          includeNaturalTail ? "translate-x-5" : "translate-x-0"
                        }`}
                      />
                    </button>
                  </div>
                </div>
              </fieldset>
            </div>

            <ClipSizePreview
              disabled={locks.render || !!uploading || !!refreshError}
              key={videoUrl}
              url={videoUrl}
              ratio={aspectRatio}
              onChange={setAspectRatio}
            >
              {job ? (
                <p className="text-sm font-semibold tabular-nums text-[#F2EFE9]">{totalCredits} credits reserved</p>
              ) : (
                <details>
                  <summary className="flex cursor-pointer items-center gap-1.5 rounded text-sm font-bold tabular-nums text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
                    <Zap size={16} className="fill-[#E8A849] text-[#E8A849]" aria-hidden="true" />
                    <span>{totalCredits} credits</span>
                    <span className="ml-auto text-xs font-normal text-[#F2EFE9]/[0.62]">Details</span>
                    <ChevronDown size={14} className="text-[#F2EFE9]/[0.62]" aria-hidden="true" />
                  </summary>
                  <div className="mt-2 space-y-1 text-xs tabular-nums text-[#F2EFE9]/72">
                    <p>Clips · {clipCount} × {BASE_CREDITS_PER_CLIP}</p>
                    {enableEditing && <p>AI polish · {clipCount} × {EDIT_POLISH_CREDITS_PER_CLIP}</p>}
                  </div>
                </details>
              )}
              {refreshError && <p role="alert" className="text-sm text-[#E8A849]">{refreshError}</p>}
              {assetError && <p role="alert" className="text-sm text-[#F87171]">{assetError}</p>}
              {invalidRange && !waitingForDuration && !assetError && (
                <p role="alert" className="text-xs text-[#E8A849]">
                  Select a valid range under 60 min to generate clips.
                </p>
              )}
              <button
                type="button"
                aria-live="polite"
                disabled={!!uploading || !template || !aspectRatio || !clipCount || invalidRange || waitingForDuration || !!refreshError}
                onClick={handleStart}
                className="w-full cursor-pointer rounded-xl bg-[#4D74FF] py-3 text-sm font-bold tabular-nums text-white transition-colors hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] disabled:cursor-not-allowed disabled:opacity-55"
              >
                {uploading || (waitingForDuration
                  ? "Checking video length…"
                  : isEditingActiveJob
                  ? locks.folder ? "Close" : "Apply changes to this run"
                  : `Generate ${clipCount} ${clipCount === 1 ? "clip" : "clips"}`)}
              </button>
            </ClipSizePreview>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>,
    document.body
  );
}
