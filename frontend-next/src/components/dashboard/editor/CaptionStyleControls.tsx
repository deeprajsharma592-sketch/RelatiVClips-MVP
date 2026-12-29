"use client";

import type { CaptionPreset, CaptionStyleConfig, TextPosition } from "@/types/editor";

const PRESETS: Array<{ id: CaptionPreset; label: string; sample: string }> = [
  { id: "karaoke", label: "Karaoke glow", sample: "WORD SYNC" },
  { id: "hormozi", label: "Hormozi bold", sample: "BIG IDEA" },
  { id: "beast", label: "MrBeast pop", sample: "NO WAY" },
  { id: "minimal", label: "Clean minimal", sample: "A clean thought" },
  { id: "neon", label: "Cyber neon", sample: "SIGNAL LIVE" },
];

const COLORS = ["#FACC15", "#06B6D4", "#22C55E", "#EC4899", "#FFFFFF"];
const POSITIONS: TextPosition[] = ["top", "center", "bottom"];

export default function CaptionStyleControls({
  value,
  onChange,
}: {
  value: CaptionStyleConfig;
  onChange: (next: CaptionStyleConfig) => void;
}) {
  const patch = (next: Partial<CaptionStyleConfig>) => onChange({ ...value, ...next });

  return (
    <div className="space-y-6">
      <section>
        <div className="mb-2.5 text-xs font-medium text-[#F2EFE9]/[0.62]">Caption style</div>
        <div className="grid grid-cols-2 gap-2">
          {PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              onClick={() => patch({ preset: preset.id })}
              className={`min-h-20 rounded-lg border px-3 py-2.5 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none ${
                value.preset === preset.id
                  ? "border-[#4D74FF] bg-[#4D74FF]/[0.14]"
                  : "border-[#F2EFE9]/[0.08] bg-[#1D2028]/60 hover:border-[#F2EFE9]/[0.16] hover:bg-[#1D2028]"
              }`}
            >
              <div
                className={`text-sm font-black ${preset.id === "minimal" ? "normal-case font-medium" : "uppercase"}`}
                style={{ color: value.preset === preset.id ? value.highlightColor : "#F2EFE9" }}
              >
                {preset.sample}
              </div>
              <div className="mt-2 text-[11px] text-[#F2EFE9]/[0.62]">{preset.label}</div>
            </button>
          ))}
        </div>
      </section>

      <section className="space-y-4 border-t border-[#F2EFE9]/[0.08] pt-5">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-[#F2EFE9]/[0.62]">Typeface</span>
          <select
            value={value.fontFamily}
            onChange={(event) => patch({ fontFamily: event.target.value as CaptionStyleConfig["fontFamily"] })}
            className="h-10 w-full rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12] px-3 text-sm text-[#F2EFE9] outline-none transition hover:border-[#F2EFE9]/[0.16] focus:border-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            {["Montserrat", "Anton", "Inter", "Poppins", "Komika"].map((font) => <option key={font}>{font}</option>)}
          </select>
        </label>

        <label className="block">
          <span className="mb-1.5 flex items-center justify-between text-xs font-medium text-[#F2EFE9]/[0.62]">
            Size <span className="font-mono tabular-nums text-[#F2EFE9]">{value.fontSize}px</span>
          </span>
          <input
            type="range"
            min={24}
            max={64}
            value={value.fontSize}
            onChange={(event) => patch({ fontSize: Number(event.target.value) })}
            className="w-full accent-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          />
        </label>

        <div>
          <div className="mb-2 text-xs font-medium text-[#F2EFE9]/[0.62]">Active word highlight</div>
          <div className="flex gap-2">
            {COLORS.map((color) => (
              <button
                key={color}
                type="button"
                title={color}
                onClick={() => patch({ highlightColor: color })}
                className={`size-8 rounded-lg border-2 transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none ${value.highlightColor === color ? "scale-105 border-[#F2EFE9] ring-2 ring-[#4D74FF]/60" : "border-[#F2EFE9]/15 hover:border-[#F2EFE9]/40"}`}
                style={{ backgroundColor: color }}
              />
            ))}
          </div>
        </div>

        <div>
          <div className="mb-2 text-xs font-medium text-[#F2EFE9]/[0.62]">Safe zone</div>
          <div className="grid grid-cols-3 overflow-hidden rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12]">
            {POSITIONS.map((position) => (
              <button
                key={position}
                type="button"
                onClick={() => patch({ positionY: position })}
                className={`h-9 text-xs capitalize transition focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#4D74FF] ${value.positionY === position ? "bg-[#4D74FF] font-semibold text-[#F2EFE9]" : "text-[#F2EFE9]/[0.62] hover:bg-[#1D2028] hover:text-[#F2EFE9]"}`}
              >
                {position}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => patch({ uppercase: !value.uppercase })}
            className={`h-10 rounded-lg border text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] ${value.uppercase ? "border-[#4D74FF]/60 bg-[#4D74FF]/[0.14] text-[#F2EFE9]" : "border-[#F2EFE9]/[0.08] bg-[#1D2028]/50 text-[#F2EFE9]/[0.62] hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9]"}`}
          >
            AA Uppercase
          </button>
          <select
            aria-label="Words per caption"
            value={value.maxWordsPerScreen}
            onChange={(event) => patch({ maxWordsPerScreen: Number(event.target.value) })}
            className="h-10 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12] px-2.5 text-xs tabular-nums text-[#F2EFE9] outline-none transition hover:border-[#F2EFE9]/[0.16] focus:border-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <option value={1}>1 word / beat</option>
            <option value={2}>2 words / beat</option>
            <option value={3}>3 words / beat</option>
          </select>
        </div>
      </section>
    </div>
  );
}
