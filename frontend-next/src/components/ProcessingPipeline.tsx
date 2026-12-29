"use client";

import { useEffect, useEffectEvent, useState } from "react";
import ProcessingLogs from "./ProcessingLogs";
import type { ProcessStep, StatusResponse } from "@/types";
import { pollUntilComplete } from "@/lib/api";
import { formatEstimatedDuration } from "@/lib/timeEstimate";

interface ProcessingPipelineProps {
  taskId: string;
  onComplete: (response: StatusResponse) => void;
  onError: (error: string) => void;
}

export default function ProcessingPipeline(props: ProcessingPipelineProps) {
  return <TaskProgress key={props.taskId} {...props} />;
}

function TaskProgress({ taskId, onComplete, onError }: ProcessingPipelineProps) {
  const [report, setReport] = useState<StatusResponse>();
  const [error, setError] = useState("");
  const complete = useEffectEvent(onComplete);
  const fail = useEffectEvent(onError);

  useEffect(() => {
    let disposed = false;
    pollUntilComplete(taskId, (_, status, _step, response) => {
      // The shared poller stops on complete or failed only.
      if (disposed) throw new Error("Stopped watching this job");
      setReport(response);
      if (status === "cancelled") throw new Error("Processing cancelled");
    }).then((response) => {
      if (!disposed) {
        setReport(response);
        complete(response);
      }
    }, (reason) => {
      if (disposed) return;
      const message = reason instanceof Error && reason.message || "Could not retrieve processing status.";
      setError(message);
      fail(message);
    });
    return () => { disposed = true; };
  }, [taskId]);

  const done = report?.status === "complete";
  const failed = report?.status === "failed";
  const progress = done ? 100 : report?.progress;
  const elapsed = report?.time_elapsed_seconds;
  const remaining = report?.time_estimate_seconds;
  const step = report?.step_name || report?.current_step;
  const steps: ProcessStep[] = [];
  if (failed) steps.push({ label: step || "Processing", status: "error" });
  else if (done) steps.push({ label: "Processing", status: "done" });
  else if (!error && report?.status === "processing") steps.push({ label: step || "Processing", status: "active" });
  else if (!error && report?.status === "queued") steps.push({ label: "Queued", status: "pending" });

  return (
    <section className="space-y-4 rounded-xl border border-white/15 bg-[#0E0F12] p-5 text-[#F2EFE9]">
      <h2 className="text-lg font-semibold">Video processing</h2>
      {error && <p role="alert" className="break-words text-rose-300">{error}</p>}
      {!error && progress != null && Number.isFinite(progress) && progress >= 0 && progress <= 100 && (
        <div className="flex items-center gap-3 text-sm tabular-nums text-blue-200">
          <progress aria-label="Processing progress" className="h-2 min-w-0 flex-1 accent-blue-400" value={progress} max={100} />
          {progress}%
        </div>
      )}
      {!error && (
        <div className="flex flex-wrap gap-4 text-sm tabular-nums text-zinc-300">
          {elapsed != null && elapsed >= 0 && <span>{formatEstimatedDuration(elapsed)} elapsed</span>}
          {!done && remaining != null && remaining >= 0 && (
            <span>{remaining === 0 ? "Taking longer than estimated" : `Est. ${formatEstimatedDuration(remaining)} left`}</span>
          )}
        </div>
      )}
      {(!error || failed) && <ProcessingLogs steps={steps} currentLog={report ? report.honest_message || undefined : "Checking job status…"} />}
    </section>
  );
}
