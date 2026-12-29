"use client";

import { Loader2 } from "lucide-react";

interface ClipPlaceholderProps {
  index: number;
  total?: number | null;
  variant?: "dashboard" | "process";
}

/** Skeleton card shown for clips the backend has requested but not rendered yet. */
export default function ClipPlaceholder({
  index,
  total,
  variant = "dashboard",
}: ClipPlaceholderProps) {
  const label = `Rendering clip ${index + 1}${total ? ` of ${total}` : ""}`;

  if (variant === "process") {
    return (
      <div className="mx-auto w-full max-w-[320px] rounded-3xl border border-[#141519]/10 bg-white p-3 shadow-xs">
        <div className="relative aspect-[9/16] w-full overflow-hidden rounded-2xl bg-[#F6F3EC]">
          <div className="absolute inset-0 animate-pulse bg-gradient-to-br from-white/[0.07] via-transparent to-white/[0.02]" />
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center">
            <Loader2 className="h-6 w-6 animate-spin text-[#B45309]" />
            <span className="font-mono text-[11px] uppercase tracking-wider text-[#666E7D]">
              {label}
            </span>
          </div>
        </div>
        <div className="mt-3 space-y-2">
          <div className="h-3 w-3/4 animate-pulse rounded bg-[#EDE8DD]" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-[#F3EFE6]" />
        </div>
      </div>
    );
  }

  return (
    <article className="relative min-w-0 rounded-2xl border border-(color:--border-subtle) bg-(--surface-primary) p-2 sm:p-3 shadow-xs">
      <div className="relative aspect-[2/3] w-full overflow-hidden rounded-xl border border-(color:--border-subtle) bg-(--surface-secondary)">
        <div className="absolute inset-0 animate-pulse bg-gradient-to-br from-white/[0.07] via-transparent to-white/[0.02]" />
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-3 text-center text-(color:--text-muted)">
          <Loader2 className="h-5 w-5 animate-spin text-(color:--studio-live)" />
          <span className="font-mono text-[10px] uppercase tracking-wider">{label}</span>
        </div>
      </div>
      <div className="mt-2 space-y-2">
        <div className="h-3 w-3/4 animate-pulse rounded bg-(--surface-secondary)" />
        <div className="h-3 w-1/2 animate-pulse rounded bg-(--color-bg-tint)" />
      </div>
    </article>
  );
}
