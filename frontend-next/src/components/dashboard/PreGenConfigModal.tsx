"use client";

import { useAuth } from "@/lib/AuthContext";
import { readFinishing, saveFinishing, type FinishingKey } from "@/lib/finishing";
import { getLiveSettings, type UpdateActiveTaskOptionsPayload } from "@/lib/api";
import SourceSelection, { DestinationFolder, type SourcePreview } from "./SourceSelection";
import { initialModalSourceRange, type SourceRange } from "@/lib/sourceRange";
import { extractYouTubeVideoId } from "@/lib/youtube";
import ClipSizePreview from "./ClipSizePreview";
import { parseClipRatio, type ClipRatio } from "@/lib/clipSize";

import { useEffect, useState } from "react";
import { changedSettings, locksFor, savedRange, type LiveSettings } from "@/lib/liveClipSettings";
import { motion, AnimatePresence } from "framer-motion";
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
  captionStyle: CaptionStyleValue;
}

import { affordableClips, type ClipPricing } from "./ClipControls";
const SHOW_AI_POLISH = false;


interface PreGenConfigModalProps {
  pricing: ClipPricing;
  count:number;
  changeCount:(count:number)=>void;
  isOpen: boolean;
  onClose: () => void;
  onRemove: () => void;
  videoUrl: string;
  onConfirm: (config: RecipeConfig) => void;
  onOpenUpgrade?: () => void;
  taskId?: string | null;
  onUpdate?: (id: string, patch: UpdateActiveTaskOptionsPayload) => Promise<void>;
  initialFolder?: string;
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
  if (!props.isOpen) return null;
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
  if (!job) return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4">
      <div role="status" className="rounded-xl bg-zinc-900 text-white p-5 text-sm">
        {error || "Loading clip settings…"}
        <button type="button" onClick={props.onClose} className="ml-4 text-blue-300">Close</button>
      </div>
    </div>
  );
  return <SettingsForm {...props} videoUrl={job.url || props.videoUrl} job={job} refreshError={error} />;
}

function LockedNote({ children }: { children: string }) {
  return <p className="flex items-center gap-1.5 text-xs font-medium text-zinc-400">
    <LockKeyhole size={13} aria-hidden />{children}
  </p>;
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
  pricing, count, changeCount,
  owner,
  isOpen,
  onClose,
  onRemove,
  videoUrl,
  onConfirm,
  job,
  onUpdate,
  refreshError,
  initialFolder,
  initialPreview,
}: PreGenConfigModalProps & { owner?: string; job?: LiveSettings; refreshError?: string }) {
  const defaultsKey = owner ? "relativ:clip-defaults:" + owner : null;
  const [defaults] = useState(() => {
    if (!defaultsKey) return {};
    try {
      const saved = JSON.parse(localStorage.getItem(defaultsKey) || "{}");
      return {
        template: NICHE_OPTIONS.find(item => item.value === saved.template)?.value,
        ratio: parseClipRatio(saved.aspectRatio),
        preset: CAPTION_PRESETS.find(item => item.id === saved.captionPreset)?.id as CaptionStyleValue["preset"] | undefined,
        language: CAPTION_LANGUAGE_CARDS.find(item => item.value === saved.captionLanguage)?.value,
        position: POSITION_OPTIONS.find(item => item.value === saved.captionPosition)?.value as CaptionStyleValue["overrides"]["position_mode"],
        color: ACCENT_COLORS.find(item => item.name === saved.colorway)?.name,
      };
    } catch { return {}; }
  });
  const [savedMessage, setSavedMessage] = useState("");
  const locks = locksFor(job?.phase);
  const isEditingActiveJob = !!job;
  const hasYouTubeSource = Boolean(extractYouTubeVideoId(videoUrl));
  const [rangeEdited, setRangeEdited] = useState(false);
  const [templateDraft, setTemplate] = useState(job ? job.niche || "general" : defaults.template || "podcast");
  const template = locks.niche ? job?.niche || "general" : templateDraft;
  const [sourceRange, setSourceRange] = useState<SourceRange | null | undefined>(() =>
    initialModalSourceRange(hasYouTubeSource, initialPreview, savedRange(job))
  );
  const [checkingDuration, setCheckingDuration] = useState<boolean>(() =>
    Boolean(!job && hasYouTubeSource && !(initialPreview && initialPreview.duration > 0))
  );
  const [folderDraft, setFolderTaskId] = useState(job ? job.folder_task_id ?? undefined : initialFolder);
  const folderTaskId = locks.folder ? job?.folder_task_id ?? undefined : folderDraft;
  const [ratioDraft, setAspectRatio] = useState<ClipRatio>(job?.aspect_ratio || defaults.ratio || "9:16");
  const aspectRatio = locks.render ? job?.aspect_ratio || "9:16" : ratioDraft;
  const [copyrightCheck, setCopyrightCheck] = useFinishing(owner, "copyright", !!job?.copyright_check);
  const clipCount = job?.clip_count ?? count;
  const style = job?.caption_style;
  const [presetDraft, setCaptionPreset] = useState<CaptionStyleValue["preset"]>(style?.preset || defaults.preset || "impact");
  const [languageDraft, setCaptionLanguage] = useState(style?.overrides?.language || defaults.language || "en");
  const [positionDraft, setCaptionPosition] = useState(style?.overrides?.position_mode || defaults.position || "auto");
  const [colorDraft, setColorway] = useState(style?.overrides?.colorway || defaults.color || "yellow");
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

  const [uploading, setUploading] = useState("");
  const [assetError, setAssetError] = useState("");
  const creditsPerClip = pricing.rate + (enableEditing ? pricing.polish : 0);
  const limit = affordableClips({...pricing, rate:creditsPerClip});
  const insufficient = !job && clipCount > limit;
  const totalCredits = job?.reserved ?? clipCount * creditsPerClip;

  if (!isOpen) return null;

  const waitingForDuration = !job && !locks.range && checkingDuration;
  const invalidRange = !locks.range && sourceRange === null && (!job || rangeEdited);
  const handleStart = async () => {
    if (insufficient || uploading || invalidRange || waitingForDuration || refreshError) return;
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

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-[9999] flex items-center justify-center p-3 sm:p-5 bg-black/80 backdrop-blur-md">
        {/* Backdrop */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={uploading ? undefined : onClose}
          className="absolute inset-0 cursor-pointer"
        />

        {/* Modal Window */}
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: 14 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 14 }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          role="dialog" aria-modal="true" aria-labelledby="clip-settings-title"
          onKeyDown={event => { if (event.key === "Escape" && !uploading) onClose(); }}
          className="relative w-full max-w-[850px] bg-[#101012] border border-white/10 rounded-2xl shadow-[0_32px_80px_rgba(20,21,25,0.28)] p-3 sm:p-6 overflow-y-auto max-h-[92vh] z-10 font-sans"
        >
          {/* Header */}
          <div className="flex items-center justify-between pb-4 border-b border-white/10">
            <div>
              <h2 id="clip-settings-title" className="text-base sm:text-lg font-bold text-white tracking-tight flex items-center gap-2">
                <Sliders size={16} className="text-blue-300" />
                Clip Settings
              </h2>
              {isEditingActiveJob && (
                <p className="mt-0.5 text-xs text-zinc-400">
                  <span role="status">{job?.phase === "locked" ? "Settings are locked for this run." :
                    job?.phase === "render" ? "Rendering clips. You can still change the destination folder." :
                    job?.phase === "segments" ? "Downloading segments. Captions and clip size are still editable." :
                    job?.phase === "selection" ? "Selecting clips. Captions, size and finishing are still editable." :
                    job?.phase === "source" ? "Processing the source. The trim range is locked." :
                    "Queued. You can adjust the range until source processing starts."}</span>
                </p>
              )}
            </div>

            <button
              type="button"
              onClick={uploading ? undefined : onClose}
              className="w-8 h-8 rounded-full bg-white/10 hover:bg-white/15 text-zinc-400 hover:text-white flex items-center justify-center transition cursor-pointer"
              aria-label="Close modal"
            >
              <X size={15} />
            </button>
          </div>

          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3 pt-4 md:gap-5 md:grid-cols-[minmax(0,1fr)_300px]">
            <div inert={!!uploading || !!refreshError} className="contents md:block md:min-w-0 md:space-y-4">
              {locks.range && <LockedNote>Source range locked for processing</LockedNote>}
              <SourceSelection key={locks.range ? "fixed" : "editable"} url={videoUrl}
                remove={job ? undefined : onRemove} onRange={setSourceRange}
                onDurationLoading={setCheckingDuration}
                rangeLocked={locks.range} initialRange={savedRange(job)}
                onEditRange={() => setRangeEdited(true)}
                initialPreview={initialPreview} />
              {locks.render && <LockedNote>Captions and clip size locked for rendering</LockedNote>}
              <fieldset disabled={locks.render} className="min-w-0 space-y-4 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed disabled:[&_select]:cursor-not-allowed">
              {/* 2. Caption style + language cards */}
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-zinc-200 font-semibold flex items-center gap-1.5">
                  <Type size={13} className="text-zinc-400" />
                  Caption Style
                </label>
                <div className="relative">
                  <select
                    aria-label="Caption style"
                    value={captionPreset}
                    onChange={(e) => setCaptionPreset(e.target.value as CaptionStyleValue["preset"])}
                    className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-[#19191d] border border-white/12 text-xs font-medium text-white shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-white/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                  >
                    {!CAPTION_PRESETS.some(p => p.id === captionPreset) && <option value={captionPreset}>{captionPreset}</option>}
                    {CAPTION_PRESETS.map((p) => (
                      <option key={p.id} value={p.id} className="bg-[#19191d] text-white py-1">
                        {p.label}
                      </option>
                    ))}
                  </select>
                  <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-zinc-400">
                    <ChevronDown size={14} />
                  </div>
                </div>
              </div>

              <fieldset className="space-y-2">
                <legend className="text-[13px] tracking-tight text-zinc-200 font-semibold">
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
                        className={`group overflow-hidden rounded-xl border p-1.5 sm:p-2.5 text-left transition cursor-pointer ${
                          isSelected
                            ? "border-white/70 bg-white/10"
                            : "border-white/10 bg-[#1c1c20] hover:border-white/25"
                        }`}
                      >
                        <span className="flex h-9 sm:h-14 items-center justify-center rounded-lg bg-[#17181B] px-1">
                          <span
                            className={`text-center font-extrabold leading-none text-white ${
                              lang.value === "hi" ? "text-[clamp(12px,3vw,19px)]" : "text-[clamp(11px,2.7vw,18px)]"
                            }`}
                          >
                            {lang.preview}
                          </span>
                        </span>
                        <span className="mt-2 flex items-center justify-between">
                          <span className="text-[12px] font-semibold text-white">{lang.label}</span>
                          {isSelected && <Check size={12} className="text-blue-300" />}
                        </span>
                        <span className="mt-0.5 hidden sm:block text-[10px] leading-snug text-zinc-400">
                          {lang.note}
                        </span>
                      </button>
                    );
                  })}
                </div>
                <p className="text-xs text-zinc-400">Applies to captions, titles and descriptions. Audio stays original.</p>
              </fieldset>

              </fieldset>
              <details className="order-3 min-w-0 border-t border-white/10 pt-3">
                <summary className="cursor-pointer text-sm font-semibold text-white">Advanced</summary>
                <div className="mt-4 space-y-4">
              <DestinationFolder url={videoUrl} folderLocked={locks.folder} folder={folderTaskId} onFolder={setFolderTaskId} />
              {job && <LockedNote>Assets, clip count and copyright check are set at submission.</LockedNote>}
              {locks.niche && <LockedNote>Content niche locked for clip selection</LockedNote>}
              <fieldset disabled={locks.niche} className="min-w-0 disabled:opacity-65 disabled:[&_select]:cursor-not-allowed">
              {/* 1. Niche Dropdown (No Emojis) */}
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-zinc-200 font-semibold flex items-center gap-1.5">
                  <Layers size={13} className="text-blue-300" />
                  Content Niche
                </label>
                <div className="relative">
                  <select
                    aria-label="Content niche"
                    value={template}
                    onChange={(e) => setTemplate(e.target.value as RecipeConfig["template"])}
                    className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-[#19191d] border border-white/12 text-xs font-medium text-white shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-white/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                  >
                    {!NICHE_OPTIONS.some(opt => opt.value === template) && <option value={template}>{template}</option>}
                    {NICHE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value} className="bg-[#19191d] text-white py-1">
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-zinc-400">
                    <ChevronDown size={14} />
                  </div>
                </div>
              </div>

              </fieldset>
              <fieldset disabled={!!job} className="min-w-0 disabled:opacity-65 disabled:[&_button]:cursor-not-allowed">
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-zinc-200 font-semibold flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <Film size={13} className="text-blue-300" />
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
                        disabled={!job && count > limit}
                        onClick={() => changeCount(count)}
                        aria-pressed={isSelected}
                        className={`disabled:opacity-40 disabled:cursor-not-allowed h-10 rounded-xl border text-xs font-semibold transition cursor-pointer ${
                          isSelected
                            ? "bg-[#2546D8] border-[#2546D8] text-white"
                            : "bg-[#19191d] border-white/10 text-zinc-200 hover:border-white/20 hover:text-white"
                        }`}
                      >
                        {count} {count === 1 ? "Clip" : "Clips"}
                      </button>
                    );
                  })}
                </div>
              </div>
              </fieldset>

              <fieldset disabled={locks.render} className="min-w-0 disabled:opacity-65">
              {/* 3. Captions: Position Dropdown & Accent Color Row */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {/* Position */}
                <div className="space-y-1.5">
                  <label className="text-[13px] tracking-tight text-zinc-200 font-semibold">
                    Caption Position
                  </label>
                  <div className="relative">
                    <select
                      value={captionPosition}
                      onChange={(e) =>
                        setCaptionPosition(e.target.value as "auto" | "lower" | "middle" | "upper")
                      }
                      className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-[#19191d] border border-white/12 text-xs font-medium text-white shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-white/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                    >
                      {POSITION_OPTIONS.map((pos) => (
                        <option key={pos.value} value={pos.value} className="bg-[#19191d] text-white py-1">
                          {pos.label}
                        </option>
                      ))}
                    </select>
                    <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-zinc-400">
                      <ChevronDown size={14} />
                    </div>
                  </div>
                </div>

                {/* Accent Color Swatches */}
                <div className="space-y-1.5">
                  <label className="text-[13px] tracking-tight text-zinc-200 font-semibold">
                    Accent Color
                  </label>
                  <div className="h-11 px-3 rounded-xl bg-[#1c1c20] border border-white/10 flex items-center justify-between">
                    {ACCENT_COLORS.map((color) => {
                      const isSelected = colorway === color.name;
                      return (
                        <button
                          key={color.name}
                          type="button"
                          onClick={() => setColorway(color.name)}
                          title={color.label}
                          className={`w-6 h-6 rounded-full transition-transform cursor-pointer relative flex items-center justify-center ${
                            isSelected ? "scale-115 ring-2 ring-[#141519] ring-offset-2 ring-offset-[#FAF8F3]" : "hover:scale-105 opacity-80"
                          }`}
                          style={{ backgroundColor: color.hex }}
                        >
                          {isSelected && <Check size={11} className={color.name === "white" || color.name === "yellow" ? "text-black" : "text-white"} />}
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
              <div className="pt-2 space-y-3">
                <label className="text-[13px] tracking-tight text-zinc-200 font-semibold flex items-center gap-1.5">
                  <Film size={13} className="text-amber-600" />
                  Finishing
                </label>

                {SHOW_AI_POLISH && <div className="p-3.5 rounded-xl bg-[#1c1c20] border border-white/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-white">
                      <span>AI motion &amp; polish</span>
                      <span className="rounded-full bg-blue-50 border border-blue-600/25 px-2 py-0.5 text-[10px] font-mono font-semibold text-blue-300">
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
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      enableEditing ? "bg-blue-600" : "bg-zinc-600"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        enableEditing ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>}

                <fieldset disabled={!!job} className="min-w-0 disabled:opacity-70 disabled:[&_button]:cursor-not-allowed">
                <div className="flex items-center justify-between gap-3 rounded-xl border border-white/10 bg-[#1c1c20] p-3.5">
                  <div>
                    <div className="text-xs font-semibold text-white">Copyright risk review</div>
                    <p id="copyright-help" className="mt-1 text-xs leading-relaxed text-zinc-200">
                      Flags possible third-party music, footage or unclear ownership. We limit flagged clips to 59 seconds and pause YouTube auto-upload for your review.
                      <span className="mt-1 block font-medium">This review can miss copyrighted content. It cannot confirm permission or prevent claims, blocks or strikes.</span>
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-label="Copyright risk review"
                    aria-describedby="copyright-help"
                    aria-checked={copyrightCheck}
                    onClick={() => setCopyrightCheck(!copyrightCheck)}
                    className={`h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] ${copyrightCheck ? "bg-[#2546D8]" : "bg-zinc-600"}`}
                  >
                    <span className={`block h-5 w-5 rounded-full bg-white shadow transition-transform ${copyrightCheck ? "translate-x-5" : "translate-x-0"}`} />
                  </button>
                </div>
                </fieldset>

                {/* Blurred Thumbnail Outro Toggle (Requested by User) */}
                <div className="p-3.5 rounded-xl bg-[#1c1c20] border border-white/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-white">
                      Blurred outro · 4s
                    </div>

                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={includeThumbnailOutro}
                    onClick={() => setIncludeThumbnailOutro(!includeThumbnailOutro)}
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      includeThumbnailOutro ? "bg-blue-600" : "bg-zinc-600"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        includeThumbnailOutro ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>

                {/* Natural ending · 5s */}
                <div className="p-3.5 rounded-xl bg-[#1c1c20] border border-white/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-white">
                      Natural ending · 5s
                    </div>

                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={includeNaturalTail}
                    onClick={() => setIncludeNaturalTail(!includeNaturalTail)}
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      includeNaturalTail ? "bg-blue-600" : "bg-zinc-600"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        includeNaturalTail ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>

              </div>
              </fieldset>
              {defaultsKey && <div className="space-y-2">
                <button type="button" className="w-full rounded-xl border border-white/20 py-3 text-sm font-medium text-white hover:bg-white/10"
                  onClick={() => {
                    try {
                      localStorage.setItem(defaultsKey, JSON.stringify({ template, aspectRatio, captionPreset, captionLanguage, captionPosition, colorway }));
                      setSavedMessage("Saved your clip size, niche and captions for this device.");
                    } catch { setSavedMessage("This browser couldn’t save your defaults."); }
                  }}>Save as my defaults</button>
                <p role="status" className="text-xs text-zinc-400">{savedMessage || "Finishing switches are remembered automatically."}</p>
              </div>}
                </div>
              </details>
            </div>

            <ClipSizePreview disabled={locks.render || !!uploading || !!refreshError} key={videoUrl} url={videoUrl} ratio={aspectRatio} onChange={setAspectRatio}
              preset={captionPreset} language={captionLanguage} position={captionPosition}
              accent={ACCENT_COLORS.find(c => c.name === colorway)?.hex}>
              {job ? <p className="text-sm font-semibold tabular-nums">{totalCredits} credits reserved</p> : (
                <details>
                  <summary className="flex cursor-pointer items-center gap-1.5 text-sm font-bold">
                    <Zap size={16} className="fill-amber-400 text-amber-400" />
                    {totalCredits} credits
                    <span className="ml-auto text-xs font-normal text-white/70">Details</span>
                    <ChevronDown size={14} />
                  </summary>
                  <div className="mt-2 space-y-1 text-xs text-white/75">
                    <p>Clips · {clipCount} × {pricing.rate}</p>
                    {enableEditing && <p>AI polish · {clipCount} × {pricing.polish}</p>}
                  </div>
                </details>
              )}
              {refreshError && <p role="alert" className="text-sm text-amber-200">{refreshError}</p>}
              {insufficient && <p role="status" className="text-xs text-amber-200">{pricing.balance === null ? "Waiting for credit balance…" : "Not enough credits for this selection."}</p>}
              {assetError && <p role="alert" className="text-sm text-red-200">{assetError}</p>}
              {invalidRange && !waitingForDuration && !assetError && (
                <p role="alert" className="text-xs text-amber-200">
                  Select a valid range under 60 min to generate clips.
                </p>
              )}
              <button
                type="button"
                aria-live="polite"
                disabled={insufficient || !!uploading || !template || !aspectRatio || !clipCount || invalidRange || waitingForDuration || !!refreshError}
                onClick={handleStart}
                className="w-full cursor-pointer rounded-xl bg-white py-3 text-sm font-semibold text-black hover:bg-zinc-200 disabled:cursor-not-allowed disabled:opacity-60"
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
    </AnimatePresence>
  );
}
