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
      <div className="mx-auto w-full max-w-[320px] rounded-3xl border border-white/10 bg-white/[0.03] p-3">
        <div className="relative aspect-[9/16] w-full overflow-hidden rounded-2xl bg-white/[0.04]">
          <div className="absolute inset-0 animate-pulse bg-gradient-to-br from-white/[0.07] via-transparent to-white/[0.02]" />
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center">
            <Loader2 className="h-6 w-6 animate-spin text-[#E7B84B]" />
            <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-400">
              {label}
            </span>
          </div>
        </div>
        <div className="mt-3 space-y-2">
          <div className="h-3 w-3/4 animate-pulse rounded bg-white/[0.08]" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-white/[0.05]" />
        </div>
      </div>
    );
  }

  return (
    <article className="relative min-w-0 rounded-2xl border border-white/[0.06] p-2 sm:p-3">
      <div className="relative aspect-[2/3] w-full overflow-hidden rounded-xl border border-white/[0.06] bg-[#141418]">
        <div className="absolute inset-0 animate-pulse bg-gradient-to-br from-white/[0.07] via-transparent to-white/[0.02]" />
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-3 text-center text-zinc-500">
          <Loader2 className="h-5 w-5 animate-spin text-amber-300/80" />
          <span className="font-mono text-[10px] uppercase tracking-wider">{label}</span>
        </div>
      </div>
      <div className="mt-2 space-y-2">
        <div className="h-3 w-3/4 animate-pulse rounded bg-white/[0.08]" />
        <div className="h-3 w-1/2 animate-pulse rounded bg-white/[0.05]" />
      </div>
    </article>
  );
}
