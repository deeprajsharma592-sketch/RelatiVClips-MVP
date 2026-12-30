"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Link2 } from "lucide-react";
import { submitYouTubeUrl } from "@/lib/api";
import { clipSourceUrl } from "@/lib/youtube";
import SickLoadingTransition from "./SickLoadingTransition";
import { getDashDashboardUrl } from "@/lib/domain";

interface VideoIntakeProps {
  className?: string;
  onStartProcess?: (taskId: string) => void;
}

export default function VideoIntake({
  className = "",
  onStartProcess,
}: VideoIntakeProps) {
  const router = useRouter();
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isTransitioning, setIsTransitioning] = useState(false);
  const handleYoutubeSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = clipSourceUrl(youtubeUrl);
    if (isTransitioning) return;
    if (!trimmed) {
      setError("Please enter a valid YouTube URL (youtube.com or youtu.be)");
      return;
    }
    setError(null);
    setYoutubeUrl(trimmed);
    setIsTransitioning(true);
    if (onStartProcess) {
      try {
        const { taskId } = await submitYouTubeUrl(trimmed);
        if (!taskId) throw new Error("The processing service did not return a clip job.");
        onStartProcess(taskId);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Could not start processing.");
      } finally {
        setIsTransitioning(false);
      }
    }
  };

  return (
    <div className={className}>
      <form onSubmit={handleYoutubeSubmit} className="space-y-4">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 bg-[#FAF8F3] rounded-2xl border border-[#141519]/12 p-2 sm:p-2.5 focus-within:border-[#2546D8] shadow-sm transition-all">
          <div className="pl-3 pr-1 text-zinc-400 hidden sm:block">
            <Link2 className="w-5 h-5 text-cyan-600 dark:text-cyan-400" />
          </div>
          <input
            type="text" inputMode="url" aria-label="YouTube video link"
            value={youtubeUrl}
            onChange={(e) => setYoutubeUrl(e.target.value)}
            placeholder="https://www.youtube.com/watch?v=..."
            className="flex-1 min-w-0 bg-transparent py-2.5 px-3 sm:px-0 text-sm sm:text-base text-zinc-950 dark:text-white outline-none placeholder:text-zinc-400 dark:placeholder:text-zinc-500 font-sans"
          />
          <button
            type="submit"
            disabled={isTransitioning || !youtubeUrl.trim()}
            className="inline-flex items-center justify-center gap-2 px-7 py-3 rounded-full bg-zinc-900 text-white hover:bg-black dark:bg-white dark:text-black dark:hover:bg-zinc-100 text-sm font-semibold shadow-md transition-all active:scale-[0.98] disabled:bg-zinc-200 disabled:text-zinc-400 dark:disabled:bg-white/10 dark:disabled:text-white/30 disabled:cursor-not-allowed cursor-pointer shrink-0"
          >
            <span>Get clips</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </form>
      {error && <p role="alert" className="mt-3 text-sm text-rose-600">{error}</p>}
      {!onStartProcess && isTransitioning && youtubeUrl && (
        <SickLoadingTransition
          url={youtubeUrl}
          autoRedirect={false}
          onComplete={(taskId) => {
            setIsTransitioning(false);
            router.push(
              getDashDashboardUrl(
                "",
                taskId ? { taskId } : { url: youtubeUrl.trim() }
              )
            );
          }}
        />
      )}
    </div>
  );
}
