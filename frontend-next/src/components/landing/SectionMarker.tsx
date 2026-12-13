interface SectionMarkerProps {
  timecode: string;
  label: string;
  tone?: "light" | "dark";
  className?: string;
}

/** Film-slate style section marker: timecode, rule, chapter name. */
export default function SectionMarker({
  timecode,
  label,
  tone = "light",
  className = "",
}: SectionMarkerProps) {
  const isDark = tone === "dark";
  return (
    <div
      className={`flex items-center gap-3 text-[11px] ${
        isDark ? "text-[#F3EFE4]/60" : "text-[#6B6F78]"
      } ${className}`}
    >
      <span className="font-mono tabular-nums tracking-[0.04em]">{timecode}</span>
      <span
        aria-hidden="true"
        className={`h-px w-8 ${isDark ? "bg-[#F3EFE4]/25" : "bg-[#141519]/20"}`}
      />
      <span className="font-sans text-[12px] font-medium tracking-normal">{label}</span>
    </div>
  );
}
