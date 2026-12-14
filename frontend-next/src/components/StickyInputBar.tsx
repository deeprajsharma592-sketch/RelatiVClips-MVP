"use client";

/**
 * StickyConversionDock — OpusClip-style unobtrusive floating bottom dock
 * Replaces the buggy top bar that was covering section headings on scroll.
 */

import { useEffect, useState } from "react";
import { motion, AnimatePresence, useScroll, useMotionValueEvent } from "framer-motion";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2 } from "lucide-react";
import { getActiveProcessingTasks } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";

interface StickyInputBarProps {
  threshold?: number;
}

export default function StickyInputBar({ threshold = 500 }: StickyInputBarProps) {
  const router = useRouter();
  const { user } = useAuth();
  const { scrollY } = useScroll();
  const [visible, setVisible] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [url, setUrl] = useState("");
  const [clipCount, setClipCount] = useState(2);
  const [isProcessing, setIsProcessing] = useState(false);

  useEffect(() => {
    if (!user) {
      setIsProcessing(false);
      return;
    }
    let cancelled = false;
    const sync = async () => {
      const res = await getActiveProcessingTasks();
      if (!cancelled) setIsProcessing(res.active);
    };
    void sync();
    window.addEventListener("focus", sync);
    return () => {
      cancelled = true;
      window.removeEventListener("focus", sync);
    };
  }, [user]);

  useEffect(() => {
    const comparison = document.getElementById("compare");
    if (!comparison) return;
    const observer = new IntersectionObserver(([entry]) => setComparing(entry.isIntersecting));
    observer.observe(comparison);
    return () => observer.disconnect();
  }, []);

  useMotionValueEvent(scrollY, "change", (latest) => {
    const hero = document.getElementById("homepage-hero");
    const heroExit = hero
      ? hero.getBoundingClientRect().bottom + window.scrollY - window.innerHeight
      : threshold;
    const footer = document.getElementById("site-footer");
    const isPast = latest > Math.max(threshold, heroExit) &&
      (!footer || footer.getBoundingClientRect().top > window.innerHeight);
    setVisible((prev) => (isPast !== prev ? isPast : prev));
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isProcessing) return;
    const source = url.trim();
    if (source) router.push(`/process?${new URLSearchParams({ url: source, clipCount: String(clipCount) })}`);
  };

  return (
    <>
      <AnimatePresence>
        {visible && (
          <motion.div
            key="sticky-conversion-dock"
            initial={{ y: 80, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 80, opacity: 0 }}
            transition={{ type: "spring", stiffness: 280, damping: 25 }}
            className={`fixed bottom-6 inset-x-0 z-50 pointer-events-none justify-center px-4 ${comparing ? "hidden lg:flex" : "flex"}`}
          >
            <div className="pointer-events-auto flex items-center gap-3 p-1.5 pl-4 rounded-[28px] border border-black/10 dark:border-white/20 bg-white/95 dark:bg-zinc-950/90 text-zinc-900 dark:text-white backdrop-blur-2xl shadow-[0_12px_40px_rgba(0,0,0,0.12)] dark:shadow-[0_12px_40px_rgba(0,0,0,0.8),0_0_20px_rgba(255,255,255,0.08)] max-w-4xl w-full transition-colors">
              <div className="flex items-center gap-2 text-xs font-mono text-zinc-600 dark:text-zinc-300 whitespace-nowrap hidden sm:flex">
                <span className="flex h-2 w-2 relative">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-400" />
                </span>
                <span>2 clips free · no card</span>
              </div>

              <form onSubmit={handleSubmit} className="flex-1 flex items-center gap-2">
                <input
                  required
                  type="text"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="Paste YouTube link to clip..."
                  className="w-full bg-transparent text-xs sm:text-sm text-zinc-900 dark:text-white placeholder-zinc-400 dark:placeholder-zinc-500 outline-none focus:outline-none focus-visible:outline-none focus:ring-0"
                  style={{ outline: "none", boxShadow: "none" }}
                />
                <select
                  aria-label="Number of clips"
                  value={clipCount}
                  disabled={isProcessing}
                  onChange={(e) => setClipCount(Number(e.target.value))}
                  className="h-8 rounded-full border border-black/10 dark:border-white/15 bg-black/5 dark:bg-white/10 px-2.5 text-[11px] font-medium text-zinc-800 dark:text-zinc-200 outline-none cursor-pointer shrink-0 disabled:opacity-50"
                >
                  {[1, 2, 3, 4].map((n) => (
                    <option key={n} value={n} className="bg-white text-[#141519]">
                      {n} {n === 1 ? "clip" : "clips"}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={isProcessing}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[20px] text-xs font-semibold bg-zinc-900 text-white hover:bg-black dark:bg-white dark:text-black dark:hover:bg-zinc-200 transition-all duration-200 active:scale-95 shrink-0 cursor-pointer shadow-sm hover:shadow-md disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {isProcessing ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Processing...</span>
                    </>
                  ) : (
                    <>
                      <span>Clip now</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </>
                  )}
                </button>
              </form>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

    </>
  );
}
