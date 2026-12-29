"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { CircleAlert, Loader2 } from "lucide-react";
import { submitYouTubeUrl } from "@/lib/api";
import { activeJobStorageKey } from "@/lib/accountStorage";
import { useAuth } from "@/lib/AuthContext";
import { getDashDashboardUrl } from "@/lib/domain";

interface SickLoadingTransitionProps {
  url: string;
  onComplete?: (taskId?: string) => void;
  autoRedirect?: boolean;
}

export default function SickLoadingTransition(props: SickLoadingTransitionProps) {
  return <Submission key={props.url.trim()} {...props} url={props.url.trim()} />;
}

function Submission({ url, onComplete, autoRedirect = true }: SickLoadingTransitionProps) {
  const { user, loading } = useAuth();
  const [error, setError] = useState("");
  const [taskId, setTaskId] = useState("");
  const request = useRef<{
    owner: string;
    result: ReturnType<typeof submitYouTubeUrl>;
  } | null>(null);

  const handoff = useEffectEvent((id: string) => {
    setTaskId(id);
    onComplete?.(id);
    if (autoRedirect) window.location.assign(getDashDashboardUrl("", { taskId: id }));
  });

  useEffect(() => {
    if (loading || !url || !user?.id || taskId) return;
    let disposed = false;
    const key = activeJobStorageKey(user.id);
    // Reuse the same submission when React replays this effect.
    request.current ??= { owner: user.id, result: submitYouTubeUrl(url) };
    const submission = request.current;
    submission.result.then((result) => {
      if (disposed) return;
      if (submission.owner !== user.id) {
        setError("Your account changed. Check the original account for this job.");
        return;
      }
      if (!result.taskId || result.status === "failed" || result.status === "cancelled") {
        setError("The studio could not start this job.");
        return;
      }
      try {
        if (key) localStorage.setItem(key, JSON.stringify({ taskId: result.taskId, url, savedAt: Date.now() }));
      } catch {
        // The dashboard also receives the confirmed ID in its URL.
      }
      handoff(result.taskId);
    }, (reason) => {
      if (!disposed) setError(reason instanceof Error && reason.message || "Could not confirm your submission.");
    });
    return () => { disposed = true; };
  }, [loading, url, user?.id, taskId]);

  const problem = error || (!url ? "Enter a YouTube URL." : !loading && !user ? "Sign in to submit your video." : "");
  return (
    <div className="fixed inset-0 z-[9999] grid place-items-center bg-[#0E0F12]/95 p-5 text-[#F2EFE9]">
      <div className="w-full max-w-md rounded-xl border border-white/15 bg-[#191B22] p-6 text-center">
        {problem ? (
          <div role="alert">
            <CircleAlert aria-hidden className="mx-auto mb-4 text-rose-300" />
            <p className="break-words text-rose-200">{problem}</p>
            {error && <p className="mt-2 text-sm text-zinc-300">Check your dashboard before submitting again.</p>}
          </div>
        ) : (
          <div role="status">
            {!taskId && <Loader2 aria-hidden className="mx-auto mb-4 text-blue-300 motion-safe:animate-spin" />}
            {taskId ? "Video submitted" : loading ? "Checking your session…" : "Submitting your video…"}
          </div>
        )}
        {(problem || taskId) && <a className="mt-5 inline-block rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-600"
          href={getDashDashboardUrl("", taskId ? { taskId } : {})}>
          Open dashboard
        </a>}
      </div>
    </div>
  );
}
