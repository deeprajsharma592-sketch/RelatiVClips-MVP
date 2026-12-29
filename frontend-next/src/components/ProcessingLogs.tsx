"use client";

import type { ProcessStep } from "@/types";

interface ProcessingLogsProps {
  steps: ProcessStep[];
  currentLog?: string;
}

const states = {
  done: ["Complete", "text-emerald-300"],
  active: ["In progress", "text-blue-300"],
  pending: ["Pending", "text-zinc-300"],
  error: ["Failed", "text-rose-300"],
} as const;

export default function ProcessingLogs({ steps, currentLog }: ProcessingLogsProps) {
  return (
    <section className="space-y-3 rounded-lg bg-[#191B22] p-4 text-[#F2EFE9]">
      <h3 className="text-sm font-semibold">Processing updates</h3>
      <div role="log" className="space-y-2">
        {steps.map(({ label, status }, index) => (
          <div key={index} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-white/15 bg-[#101116] p-3 text-sm">
            <span className="min-w-0 break-words">{label.replaceAll("_", " ")}</span>
            <span className={states[status][1]}>{states[status][0]}</span>
          </div>
        ))}
        {currentLog && <p className="break-words text-sm text-zinc-300">{currentLog}</p>}
      </div>
    </section>
  );
}
