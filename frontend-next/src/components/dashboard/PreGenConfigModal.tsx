"use client";

import ClipAssetPicker from "./ClipAssetPicker";
import type { Asset } from "@/lib/assetLibrary";
import { uploadClipAssets } from "@/lib/api";
import SourceSelection from "./SourceSelection";
import type { SourceRange } from "@/lib/sourceRange";
import ClipSizePreview from "./ClipSizePreview";
import type { ClipRatio } from "@/lib/clipSize";
import { YoutubeIcon } from "./SocialAccountsView";

import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X,
  Zap,
  Sliders,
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
  isEditingActiveJob?: boolean;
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

export default function PreGenConfigModal({
  isOpen,
  onClose,
  onRemove,
  videoUrl,
  onConfirm,
  isEditingActiveJob = false,
}: PreGenConfigModalProps) {
  const [template, setTemplate] = useState<RecipeConfig["template"]>("podcast");
  const [sourceRange, setSourceRange] = useState<SourceRange | null>();
  const [folderTaskId, setFolderTaskId] = useState<string>();
  const [aspectRatio, setAspectRatio] = useState<ClipRatio>("9:16");
  const [copyrightCheck, setCopyrightCheck] = useState(false);
  const [clipCount, setClipCount] = useState<number>(2);
  const [captionPreset, setCaptionPreset] = useState<CaptionStyleValue["preset"]>("impact");
  const [captionLanguage, setCaptionLanguage] = useState<"auto" | "en" | "hi" | "hinglish" | "ur">("auto");
  const [captionPosition, setCaptionPosition] = useState<"auto" | "lower" | "middle" | "upper">("auto");
  const [colorway, setColorway] = useState<string>("yellow");

  // Finisher, AI polish & Endscreen toggles
  const [polishSelected, setEnableEditing] = useState(false);
  const enableEditing = SHOW_AI_POLISH && polishSelected;
  const [includeThumbnailOutro, setIncludeThumbnailOutro] = useState<boolean>(true);
  const [includeNaturalTail, setIncludeNaturalTail] = useState<boolean>(true);
  const [prepareYouTubeUpload, setPrepareYouTubeUpload] = useState<boolean>(false);

  const [assets, setAssets] = useState<Asset[]>([]);
  const [uploading, setUploading] = useState("");
  const [assetError, setAssetError] = useState("");
  const creditsPerClip = BASE_CREDITS_PER_CLIP + (enableEditing ? EDIT_POLISH_CREDITS_PER_CLIP : 0);
  const totalCredits = clipCount * creditsPerClip;

  if (!isOpen) return null;

  const handleStart = async () => {
    if (uploading || sourceRange === null) return;
    let assetIds: string[] | undefined;
    if (assets.length) {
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
        ...(captionLanguage === "auto" ? {} : { language: captionLanguage }),
      },
    };

    onConfirm({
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
    });
  };

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-5 bg-black/80 backdrop-blur-md">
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
          className="relative w-full max-w-[850px] bg-white border border-[#141519]/10 rounded-2xl shadow-[0_32px_80px_rgba(20,21,25,0.28)] p-5 sm:p-7 overflow-y-auto max-h-[92vh] z-10 font-sans"
        >
          {/* Subtle Glow */}
          <div className="absolute -top-24 left-1/2 -translate-x-1/2 w-72 h-72 bg-blue-500/[0.09] rounded-full blur-3xl pointer-events-none" />

          {/* Header */}
          <div className="flex items-center justify-between pb-4 border-b border-[#141519]/10">
            <div>
              <h2 className="text-base sm:text-lg font-bold text-[#141519] tracking-tight flex items-center gap-2">
                <Sliders size={16} className="text-blue-600" />
                Clip Settings
              </h2>
            </div>

            <button
              type="button"
              onClick={uploading ? undefined : onClose}
              className="w-8 h-8 rounded-full bg-[#F6F3EC] hover:bg-[#EDE8DD] text-[#666E7D] hover:text-[#141519] flex items-center justify-center transition cursor-pointer"
              aria-label="Close modal"
            >
              <X size={15} />
            </button>
          </div>

          <div className="grid items-start gap-5 pt-5 md:grid-cols-[minmax(0,1fr)_300px]">
            <div inert={!!uploading} className="min-w-0 space-y-4">
              <SourceSelection url={videoUrl} remove={onRemove} onRange={setSourceRange}
                folder={folderTaskId} onFolder={setFolderTaskId} />
              <ClipAssetPicker selected={assets} onChange={items => { setAssets(items); setAssetError(""); }} />
              {/* 1. Niche Dropdown (No Emojis) */}
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold flex items-center gap-1.5">
                  <Layers size={13} className="text-blue-600" />
                  Content Niche
                </label>
                <div className="relative">
                  <select
                    value={template}
                    onChange={(e) => setTemplate(e.target.value as RecipeConfig["template"])}
                    className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-white border border-[#141519]/12 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-[#141519]/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                  >
                    {NICHE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value} className="bg-white text-[#141519] py-1">
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-[#666E7D]">
                    <ChevronDown size={14} />
                  </div>
                </div>
              </div>

              {/* 1b. Number of Clips Selector */}
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <Film size={13} className="text-blue-600" />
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
                        className={`h-10 rounded-xl border text-xs font-semibold transition cursor-pointer ${
                          isSelected
                            ? "bg-[#2546D8] border-[#2546D8] text-white"
                            : "bg-white border-[#141519]/10 text-[#4B5260] hover:border-[#141519]/20 hover:text-[#141519]"
                        }`}
                      >
                        {count} {count === 1 ? "Clip" : "Clips"}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* 2. Caption style + language cards */}
              <div className="space-y-1.5">
                <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold flex items-center gap-1.5">
                  <Type size={13} className="text-cyan-600" />
                  Caption Style
                </label>
                <div className="relative">
                  <select
                    value={captionPreset}
                    onChange={(e) => setCaptionPreset(e.target.value as CaptionStyleValue["preset"])}
                    className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-white border border-[#141519]/12 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-[#141519]/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                  >
                    {CAPTION_PRESETS.map((p) => (
                      <option key={p.id} value={p.id} className="bg-white text-[#141519] py-1">
                        {p.label}
                      </option>
                    ))}
                  </select>
                  <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-[#666E7D]">
                    <ChevronDown size={14} />
                  </div>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold">
                    Caption Language
                  </label>
                  <button
                    type="button"
                    onClick={() => setCaptionLanguage("auto")}
                    aria-pressed={captionLanguage === "auto"}
                    className={`rounded-full border px-2 py-1 text-[10px] font-semibold transition ${
                      captionLanguage === "auto"
                        ? "border-[#2546D8] bg-[#2546D8]/10 text-[#2546D8]"
                        : "border-[#141519]/15 text-[#666E7D] hover:border-[#141519]/30"
                    }`}
                  >
                    Auto-detect
                  </button>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  {CAPTION_LANGUAGE_CARDS.map((lang) => {
                    const isSelected = captionLanguage === lang.value;
                    return (
                      <button
                        key={lang.value}
                        type="button"
                        aria-pressed={isSelected}
                        onClick={() => setCaptionLanguage(lang.value)}
                        className={`group overflow-hidden rounded-xl border p-2.5 text-left transition cursor-pointer ${
                          isSelected
                            ? "border-[#2546D8] bg-white ring-2 ring-[#2546D8]/15"
                            : "border-[#141519]/10 bg-[#FAF8F3] hover:border-[#141519]/25"
                        }`}
                      >
                        <span className="flex h-14 items-center justify-center rounded-lg bg-[#17181B] px-1">
                          <span
                            className={`text-center font-extrabold leading-none text-white ${
                              lang.value === "hi" ? "text-[19px]" : "text-[18px]"
                            }`}
                          >
                            {lang.preview}
                          </span>
                        </span>
                        <span className="mt-2 flex items-center justify-between">
                          <span className="text-[12px] font-semibold text-[#141519]">{lang.label}</span>
                          {isSelected && <Check size={12} className="text-[#2546D8]" />}
                        </span>
                        <span className="mt-0.5 block text-[10px] leading-snug text-[#666E7D]">
                          {lang.note}
                        </span>
                      </button>
                    );
                  })}
                </div>
                <div className="flex items-center justify-between gap-3 text-[10px] leading-snug text-[#666E7D]">
                  <span>Auto follows the audio language. Hinglish writes Hindi audio in Roman letters instead of translating to English.</span>
                  <button
                    type="button"
                    onClick={() => setCaptionLanguage("ur")}
                    className={`shrink-0 rounded-full border px-2 py-1 font-semibold transition ${
                      captionLanguage === "ur"
                        ? "border-[#2546D8] text-[#2546D8]"
                        : "border-[#141519]/15 text-[#666E7D] hover:border-[#141519]/30"
                    }`}
                  >
                    Urdu
                  </button>
                </div>
              </div>

              {/* 3. Captions: Position Dropdown & Accent Color Row */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {/* Position */}
                <div className="space-y-1.5">
                  <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold">
                    Caption Position
                  </label>
                  <div className="relative">
                    <select
                      value={captionPosition}
                      onChange={(e) =>
                        setCaptionPosition(e.target.value as "auto" | "lower" | "middle" | "upper")
                      }
                      className="w-full appearance-none h-11 px-3.5 pr-10 rounded-xl bg-white border border-[#141519]/12 text-xs font-medium text-[#141519] shadow-[0_1px_2px_rgba(20,21,25,0.04)] hover:border-[#141519]/20 focus:border-blue-600/60 focus:ring-2 focus:ring-blue-600/20 outline-none transition cursor-pointer"
                    >
                      {POSITION_OPTIONS.map((pos) => (
                        <option key={pos.value} value={pos.value} className="bg-white text-[#141519] py-1">
                          {pos.label}
                        </option>
                      ))}
                    </select>
                    <div className="absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none text-[#666E7D]">
                      <ChevronDown size={14} />
                    </div>
                  </div>
                </div>

                {/* Accent Color Swatches */}
                <div className="space-y-1.5">
                  <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold">
                    Accent Color
                  </label>
                  <div className="h-11 px-3 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 flex items-center justify-between">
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

              {/* 4. AI Polish, Finishing & End Screen */}
              <div className="pt-2 space-y-3">
                <label className="text-[13px] tracking-tight text-[#4B5260] font-semibold flex items-center gap-1.5">
                  <Film size={13} className="text-amber-600" />
                  Finishing
                </label>

                {SHOW_AI_POLISH && <div className="p-3.5 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-[#141519]">
                      <span>AI motion &amp; polish</span>
                      <span className="rounded-full bg-blue-50 border border-blue-600/25 px-2 py-0.5 text-[10px] font-mono font-semibold text-blue-700">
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
                      enableEditing ? "bg-blue-600" : "bg-[#D6D0C2]"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        enableEditing ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>}

                <div className="flex items-center justify-between gap-3 rounded-xl border border-[#141519]/10 bg-[#FAF8F3] p-3.5">
                  <div>
                    <div className="text-xs font-semibold text-[#141519]">Copyright check</div>
                    <p id="copyright-help" className="mt-1 text-xs leading-relaxed text-[#4B5260]">
                      Clips with possible rights issues or unknown ownership are limited to 59s and held for manual review before YouTube upload. Claims are still possible.
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-label="Copyright check"
                    aria-describedby="copyright-help"
                    aria-checked={copyrightCheck}
                    onClick={() => setCopyrightCheck(value => !value)}
                    className={`h-6 w-11 shrink-0 cursor-pointer rounded-full p-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] ${copyrightCheck ? "bg-[#2546D8]" : "bg-[#D6D0C2]"}`}
                  >
                    <span className={`block h-5 w-5 rounded-full bg-white shadow transition-transform ${copyrightCheck ? "translate-x-5" : "translate-x-0"}`} />
                  </button>
                </div>

                {/* Blurred Thumbnail Outro Toggle (Requested by User) */}
                <div className="p-3.5 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-[#141519]">
                      Blurred outro · 4s
                    </div>

                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={includeThumbnailOutro}
                    onClick={() => setIncludeThumbnailOutro(!includeThumbnailOutro)}
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      includeThumbnailOutro ? "bg-blue-600" : "bg-[#D6D0C2]"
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
                <div className="p-3.5 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-[#141519]">
                      Natural ending · 5s
                    </div>

                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={includeNaturalTail}
                    onClick={() => setIncludeNaturalTail(!includeNaturalTail)}
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      includeNaturalTail ? "bg-blue-600" : "bg-[#D6D0C2]"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        includeNaturalTail ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>

                {/* YouTube upload toggle */}
                <div className="p-3.5 rounded-xl bg-[#FAF8F3] border border-[#141519]/10 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[#141519]">
                      <YoutubeIcon className="size-4 shrink-0 text-red-600" />
                      <span>Upload to YouTube</span>
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-[#666E7D]">
                      {prepareYouTubeUpload
                        ? "Clips will be ready to review and confirm for YouTube upload once finished."
                        : "Toggle on to prepare generated clips for YouTube upload after preview."}
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-label="Upload to YouTube"
                    aria-checked={prepareYouTubeUpload}
                    onClick={() => setPrepareYouTubeUpload(!prepareYouTubeUpload)}
                    className={`w-11 h-6 rounded-full transition-colors relative p-0.5 shrink-0 cursor-pointer ${
                      prepareYouTubeUpload ? "bg-emerald-600" : "bg-[#D6D0C2]"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full bg-white shadow-md transition-transform transform ${
                        prepareYouTubeUpload ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>
              </div>
            </div>

            <ClipSizePreview key={videoUrl} url={videoUrl} ratio={aspectRatio} onChange={setAspectRatio}>
              <details>
                <summary className="flex cursor-pointer items-center gap-1.5 text-sm font-bold">
                  <Zap size={16} className="fill-amber-400 text-amber-400" />
                  {totalCredits} credits
                  <span className="ml-auto text-xs font-normal text-white/70">Details</span>
                  <ChevronDown size={14} />
                </summary>
                <div className="mt-2 space-y-1 text-xs text-white/75">
                  <p>Clips · {clipCount} × {BASE_CREDITS_PER_CLIP}</p>
                  {enableEditing && <p>AI polish · {clipCount} × {EDIT_POLISH_CREDITS_PER_CLIP}</p>}
                </div>
              </details>
              {assetError && <p role="alert" className="text-sm text-red-200">{assetError}</p>}
              {sourceRange === null && !assetError && (
                <p role="alert" className="text-xs text-amber-200">
                  Select a valid range under 60 min to generate clips.
                </p>
              )}
              {!assetError && sourceRange !== null && (
                <button
                  type="button"
                  aria-live="polite"
                  disabled={!!uploading || !template || !clipCount || !aspectRatio}
                  onClick={handleStart}
                  className="w-full cursor-pointer rounded-xl bg-[#3458e5] py-3 text-sm font-bold text-white hover:bg-[#2546D8] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {uploading || (isEditingActiveJob
                    ? "Apply changes to this run"
                    : `Generate ${clipCount} ${clipCount === 1 ? "clip" : "clips"}`)}
                </button>
              )}
            </ClipSizePreview>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
