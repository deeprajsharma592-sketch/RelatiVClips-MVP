"use client";

import { useState } from "react";
import { Loader2, SlidersHorizontal, X } from "lucide-react";
import Wave from "@/app/edit/studio/Wave";

interface VideoProcessingViewProps {
  fitStage?: boolean;
  children?: React.ReactNode;
  thumbnailUrl?: string | null;
  progress?: number;
  videoTitle?: string | null;
  estimatedRemainingSeconds?: number | null;
  estimatedTotalSeconds?: number | null;
  elapsedSeconds?: number;
  clipsRequested?: number | null;
  clipsReady?: number;
  stepName?: string | null;
  onCancel?: () => void;
  isCancelling?: boolean;
  onEditSettings?: () => void;
  canEditSettings?: boolean;
}

export default function VideoProcessingView({
  fitStage,
  children,
  progress,
  elapsedSeconds,
  stepName,
  clipsReady = 0,
  onCancel,
  isCancelling = false,
  onEditSettings,
  canEditSettings = false,
}: VideoProcessingViewProps) {
  const [confirmingCancel, setConfirmingCancel] = useState(false);

  return (
    <div className={fitStage ? "flex w-full min-h-0 flex-1 flex-col gap-2" : "w-full rounded-2xl bg-[#101113] p-3"}>
      {children ?? <div className={fitStage ? "relative min-h-24 flex-1" : undefined}>
      <Wave
        inline={!fitStage}
        progress={progress}
        elapsedSeconds={elapsedSeconds}
        phase={stepName ?? undefined}
      />
      </div>}
      {(onCancel || canEditSettings) && <div className="flex flex-wrap justify-center gap-2">
        {canEditSettings && onEditSettings && (
          <button
            type="button"
            onClick={onEditSettings}
            disabled={isCancelling}
            className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-[#141519]/12 bg-[#FAF8F3] px-3 py-1.5 text-xs font-medium text-[#141519] transition hover:border-[#2546D8]/40 hover:text-[#2546D8] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <SlidersHorizontal className="size-3.5" aria-hidden="true" />
            <span>Clip settings</span>
          </button>
        )}
        {onCancel && !confirmingCancel && (
          <button
            type="button"
            onClick={() => setConfirmingCancel(true)}
            disabled={isCancelling}
            className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-rose-600/25 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 transition hover:bg-rose-100/80 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isCancelling ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <X className="size-3.5" aria-hidden="true" />
            )}
            <span>{isCancelling ? "Cancelling…" : "Cancel generation"}</span>
          </button>
        )}
      </div>}
      {confirmingCancel && onCancel && (
        <div
          role="alertdialog"
          aria-label="Confirm cancel generation"
          className="mb-4 flex flex-col gap-3 rounded-xl border border-rose-600/20 bg-rose-50 px-4 py-3 text-xs text-[#141519] sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="leading-relaxed text-[#4B5260]">
            <strong className="font-semibold text-[#141519]">
              Cancel this generation?
            </strong>{" "}
            {clipsReady > 0
              ? "Finished clips will be kept and unused credits will be refunded."
              : (progress || 0) < 25
                ? "Processing just started — all reserved credits will be refunded."
                : "Credits for compute used so far will be deducted and the remaining balance refunded."}
          </p>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              disabled={isCancelling}
              onClick={() => setConfirmingCancel(false)}
              className="cursor-pointer rounded-lg border border-[#141519]/15 bg-white px-3 py-1.5 text-xs font-medium text-[#141519] hover:bg-[#FAF8F3] disabled:opacity-50"
            >
              Keep processing
            </button>
            <button
              type="button"
              disabled={isCancelling}
              onClick={() => {
                setConfirmingCancel(false);
                onCancel();
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              {isCancelling && (
                <Loader2 className="size-3 animate-spin" aria-hidden="true" />
              )}
              <span>Yes, cancel</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
