"use client";

import Link from "next/link";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { X, Shield, ArrowRight, Code2 } from "lucide-react";
import InteractiveTierCards from "@/components/pricing/InteractiveTierCards";

interface UpgradeModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectPlan?: (planId: string) => void;
}

export default function UpgradeModal({
  isOpen,
  onClose,
  onSelectPlan,
}: UpgradeModalProps) {
  const reducedMotion = useReducedMotion();
  if (!isOpen) return null;

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-5 bg-[#07080B]/80 backdrop-blur-md">
        {/* Backdrop click to close */}
        <motion.div
          initial={reducedMotion ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={reducedMotion ? undefined : { opacity: 0 }}
          onClick={onClose}
          className="absolute inset-0 cursor-pointer"
        />

        {/* Modal Window */}
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-labelledby="upgrade-modal-title"
          initial={reducedMotion ? false : { opacity: 0, scale: 0.97, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={reducedMotion ? undefined : { opacity: 0, scale: 0.97, y: 12 }}
          transition={reducedMotion ? { duration: 0 } : { duration: 0.2, ease: "easeOut" }}
          className="relative w-full max-w-5xl bg-[#15171C] border border-[#F2EFE9]/10 text-[#F2EFE9] rounded-2xl p-5 sm:p-8 shadow-[0_32px_90px_rgba(0,0,0,0.7)] overflow-y-auto max-h-[94vh] z-10"
        >
          {/* Restrained Studio Cobalt Top Wash */}
          <div className="absolute -top-36 left-1/2 -translate-x-1/2 w-[28rem] h-72 bg-[#4D74FF]/[0.07] rounded-full blur-3xl pointer-events-none" />

          {/* Close Button */}
          <button
            type="button"
            onClick={onClose}
            className="absolute top-4 right-4 sm:top-5 sm:right-5 w-8 h-8 rounded-full bg-[#1D2028] hover:bg-[#262A34] border border-[#F2EFE9]/12 flex items-center justify-center text-[#F2EFE9]/65 hover:text-[#F2EFE9] transition z-20 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            aria-label="Close modal"
          >
            <X size={16} />
          </button>

          {/* Header */}
          <div className="relative text-center max-w-xl mx-auto mb-6 sm:mb-8">
            <h2
              id="upgrade-modal-title"
              className="text-2xl sm:text-3xl font-bold tracking-tight text-[#F2EFE9] mb-2 font-display"
            >
              Upgrade your plan
            </h2>
            <p className="text-xs sm:text-sm text-[#F2EFE9]/62 font-sans">
              Get watermark-free 4K exports, auto-reframe, and automated cross-platform posting.
            </p>
          </div>

          {/* ── 3 INTERACTIVE TIER CARDS ── */}
          <InteractiveTierCards onSelectPlan={onSelectPlan} />

          {/* API Endpoint & Custom Volume Callout */}
          <div className="mt-8 p-4 rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028] flex flex-col sm:flex-row items-center justify-between gap-3 text-center sm:text-left">
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 rounded-lg bg-[#4D74FF]/14 border border-[#4D74FF]/25 flex items-center justify-center shrink-0">
                <Code2 size={15} className="text-[#8BA6FF]" />
              </div>
              <div>
                <div className="text-xs font-semibold text-[#F2EFE9]">
                  Need more with API endpoint?
                </div>
                <div className="text-[11px] text-[#F2EFE9]/62">
                  Custom high-volume pipelines, dedicated instances, and automated webhook integrations.
                </div>
              </div>
            </div>
            <Link
              href="/contact?intent=api"
              onClick={onClose}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#4D74FF] hover:bg-[#3D64F0] text-[#F2EFE9] text-xs font-semibold transition shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]"
            >
              <span>Contact us</span>
              <ArrowRight size={12} />
            </Link>
          </div>

          {/* Footer Guarantee */}
          <div className="mt-6 pt-4 border-t border-[#F2EFE9]/[0.08] flex flex-wrap items-center justify-between text-xs text-[#F2EFE9]/55 gap-2 font-mono">
            <div className="flex items-center gap-1.5">
              <Shield size={14} className="text-emerald-400" />
              <span>Cancel anytime in 1 click. Instant activation.</span>
            </div>
            <span>Need custom quotas? Contact support@relativclips.com</span>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
