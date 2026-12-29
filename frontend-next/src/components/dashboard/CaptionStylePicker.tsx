"use client";

import { Check } from "lucide-react";
import registry from "@/lib/caption_styles.json";

export interface CaptionStyleValue {
  preset: keyof typeof registry.presets;
  overrides: {
    colorway?: string;
    colors?: { primary?: string; accent?: string };
    sizes?: { normal?: number };
    outline_px?: number;
    case?: "upper" | "as_is";
    position_mode?: "auto" | "lower" | "middle" | "upper" | "custom";
    position?: { y_percent?: number };
    language?: "en" | "hi" | "hinglish";
  };
}

type Props = { value: CaptionStyleValue; onChange: (value: CaptionStyleValue) => void };

export default function CaptionStylePicker({ value, onChange }: Props) {
  const preset = registry.presets[value.preset];
  const overrides = value.overrides || {};
  const update = (next: Partial<CaptionStyleValue["overrides"]>) =>
    onChange({ ...value, overrides: { ...overrides, ...next } });

  return (
    <section
      className="space-y-4 rounded-xl border border-[#F2EFE9]/10 bg-[#15171C] p-5 text-[#F2EFE9]"
      aria-labelledby="caption-style-title"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="caption-style-title" className="text-sm font-semibold tracking-tight text-[#F2EFE9]">
          Caption style
        </h3>
        <span className="font-mono text-[11px] tabular-nums text-[#F2EFE9]/50">
          1080 × 1920 safe preview
        </span>
      </div>

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        {(Object.keys(registry.presets) as CaptionStyleValue["preset"][]).map((id) => {
          const item = registry.presets[id];
          const selected = value.preset === id;
          const family = item.font.family;
          return (
            <button
              key={id}
              type="button"
              aria-pressed={selected}
              onClick={() => onChange({ preset: id, overrides })}
              className={`group relative h-32 cursor-pointer overflow-hidden rounded-xl border bg-[#0E0F12] p-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none ${
                selected
                  ? "border-[#4D74FF] ring-2 ring-[#4D74FF]/35 shadow-[0_8px_24px_rgba(77,116,255,0.16)]"
                  : "border-[#F2EFE9]/10 hover:border-[#F2EFE9]/22"
              }`}
            >
              {/* Monitor safe-frame guide */}
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-2 rounded-md border border-dashed border-[#F2EFE9]/[0.06]"
              />
              {/* Subtle vignette */}
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/55 via-transparent to-black/25"
              />

              <div className="relative flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium text-[#F2EFE9]/72">
                  {item.label}
                </span>
                {selected && (
                  <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-[#4D74FF] text-white">
                    <Check size={10} strokeWidth={3} aria-hidden="true" />
                  </span>
                )}
              </div>

              <span
                className="absolute inset-x-3 bottom-3.5 whitespace-pre-line text-center leading-[0.95]"
                style={{
                  fontFamily: `'${family}'`,
                  fontSize: id === "hookcard" ? 23 : 20,
                  color: item.colors.primary,
                  WebkitTextStroke: `${Math.min(2, item.outline_px / 4)}px ${item.colors.outline}`,
                  textTransform: item.case === "upper" ? "uppercase" : "none",
                }}
              >
                {id === "stack"
                  ? "Taste beats templates"
                  : id === "hookcard"
                  ? "INSIDE\nTHE STORY"
                  : "THE CHEAT CODE"}
              </span>
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-2 gap-3.5 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028]/65 p-3.5 text-xs sm:grid-cols-4">
        <label className="space-y-1.5 text-[#F2EFE9]/[0.62]">
          <span className="block font-medium">Accent</span>
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {Object.entries(preset.colorways).map(([name, color]) => {
              const isActive = overrides.colorway === name;
              return (
                <button
                  key={name}
                  type="button"
                  aria-label={`${name} accent`}
                  aria-pressed={isActive}
                  title={name}
                  onClick={() => update({ colorway: name })}
                  className={`h-6 w-6 cursor-pointer rounded-full border-2 transition-transform focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transform-none ${
                    isActive
                      ? "scale-110 border-[#F2EFE9] ring-2 ring-[#4D74FF]/55"
                      : "border-transparent opacity-85 hover:scale-105 hover:opacity-100"
                  }`}
                  style={{ backgroundColor: color }}
                />
              );
            })}
          </div>
        </label>

        <label className="space-y-1.5 text-[#F2EFE9]/[0.62]">
          <span className="block font-medium">Position</span>
          <select
            value={overrides.position_mode || "auto"}
            onChange={(e) =>
              update({
                position_mode: e.target.value as CaptionStyleValue["overrides"]["position_mode"],
              })
            }
            className="block h-9 w-full cursor-pointer rounded-lg border border-[#F2EFE9]/12 bg-[#0E0F12] px-2.5 text-xs font-medium text-[#F2EFE9] outline-none transition-colors hover:border-[#F2EFE9]/24 focus:border-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          >
            <option value="auto" className="bg-[#15171C] text-[#F2EFE9]">Auto · avoid face</option>
            <option value="lower" className="bg-[#15171C] text-[#F2EFE9]">Lower</option>
            <option value="middle" className="bg-[#15171C] text-[#F2EFE9]">Middle</option>
            <option value="upper" className="bg-[#15171C] text-[#F2EFE9]">Upper</option>
            <option value="custom" className="bg-[#15171C] text-[#F2EFE9]">Custom</option>
          </select>
        </label>

        <label className="space-y-1.5 text-[#F2EFE9]/[0.62]">
          <span className="block font-medium tabular-nums">
            Size · {overrides.sizes?.normal || preset.sizes.normal}px
          </span>
          <input
            type="range"
            min="58"
            max="150"
            value={overrides.sizes?.normal || preset.sizes.normal}
            onChange={(e) =>
              update({ sizes: { ...overrides.sizes, normal: Number(e.target.value) } })
            }
            className="mt-2 w-full cursor-pointer accent-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          />
        </label>

        <label className="space-y-1.5 text-[#F2EFE9]/[0.62]">
          <span className="block font-medium tabular-nums">
            Outline · {overrides.outline_px ?? preset.outline_px}px
          </span>
          <input
            type="range"
            min="0"
            max="12"
            value={overrides.outline_px ?? preset.outline_px}
            onChange={(e) => update({ outline_px: Number(e.target.value) })}
            className="mt-2 w-full cursor-pointer accent-[#4D74FF] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
          />
        </label>
      </div>
    </section>
  );
}
