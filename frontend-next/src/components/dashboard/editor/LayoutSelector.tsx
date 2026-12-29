"use client";

import { Columns2, Focus, PanelsTopLeft } from "lucide-react";
import type { FramingLayout } from "@/types/editor";

const OPTIONS = [
  { id: "auto_face" as const, label: "Auto face", detail: "Track the active speaker", icon: Focus },
  { id: "split_stack" as const, label: "Split stack", detail: "Speaker + context", icon: PanelsTopLeft },
  { id: "blur_fit" as const, label: "Blur fit", detail: "Keep the full landscape", icon: Columns2 },
];

export default function LayoutSelector({ value, onChange }: { value: FramingLayout; onChange: (layout: FramingLayout) => void }) {
  return (
    <div className="space-y-2">
      {OPTIONS.map(({ id, label, detail, icon: Icon }) => (
        <button
          key={id}
          type="button"
          onClick={() => onChange(id)}
          className={`flex w-full items-center gap-3 rounded-lg border p-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none ${value === id ? "border-[#4D74FF] bg-[#4D74FF]/[0.14]" : "border-[#F2EFE9]/[0.08] bg-[#1D2028]/60 hover:border-[#F2EFE9]/[0.16] hover:bg-[#1D2028]"}`}
        >
          <Icon className={`size-4 shrink-0 ${value === id ? "text-[#4D74FF]" : "text-[#F2EFE9]/50"}`} />
          <span>
            <span className="block text-xs font-semibold text-[#F2EFE9]">{label}</span>
            <span className="mt-0.5 block text-[11px] text-[#F2EFE9]/[0.62]">{detail}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
