"use client";

import { motion, AnimatePresence } from "framer-motion";
import { Download, X, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { signInWithGoogle } from "@/lib/auth";
import { useState } from "react";

interface AuthExportModalProps {
  isOpen: boolean;
  onClose: () => void;
  clipTitle?: string;
}

export default function AuthExportModal({
  isOpen,
  onClose,
  clipTitle,
}: AuthExportModalProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!isOpen) return null;

  const handleGoogleAuth = async () => {
    setLoading(true);
    setError("");
    try {
      await signInWithGoogle(`${window.location.pathname}${window.location.search}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Google sign-in is unavailable.");
      setLoading(false);
    }
  };

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
        {/* Backdrop */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className="absolute inset-0 bg-black/80 backdrop-blur-md"
        />

        {/* Modal Window */}
        <motion.div
          initial={{ opacity: 0, scale: 0.95, y: 10 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: 10 }}
          className="relative z-10 w-full max-w-md rounded-3xl border border-(color:--border-subtle) bg-(--surface-primary) p-6 sm:p-8 text-(color:--text-primary) shadow-[0_28px_80px_rgba(20,21,25,0.24)]"
        >
          {/* Close button */}
          <button
            onClick={onClose}
            className="absolute top-5 right-5 text-(color:--text-muted) hover:text-(color:--text-primary) transition-colors"
          >
            <X className="w-5 h-5" />
          </button>

          {/* Icon Badge */}
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-blue-600 to-cyan-500 flex items-center justify-center shadow-lg shadow-blue-500/30 mb-5">
            <Download className="w-6 h-6 text-white" />
          </div>

          <h3 className="font-display font-bold text-2xl text-(color:--text-primary) tracking-tight">
            Your 9:16 clips are ready!
          </h3>
          <p className="mt-2 text-xs sm:text-sm text-(color:--text-secondary) leading-relaxed">
            Sign in to save clips to your creator workspace. Once you return, choose the clip again to export it.
          </p>

          {clipTitle && (
            <div className="mt-4 px-3 py-2 rounded-xl bg-(--color-bg-deep) border border-(color:--border-subtle) text-xs font-mono text-(color:--text-secondary) truncate">
              📹 {clipTitle}
            </div>
          )}

          {error && <p className="mt-4 text-xs font-medium text-[color:light-dark(#be123c,#fda4af)]" role="alert">{error}</p>}

          <div className="mt-6 space-y-3">
            {/* 1-Click Google OAuth */}
            <button
              onClick={handleGoogleAuth}
              disabled={loading}
              className="w-full flex items-center justify-center gap-3 py-3 px-4 rounded-xl font-medium text-sm text-(color:--text-primary) bg-(--surface-primary) border border-(color:--border-interactive) hover:bg-(--color-bg-deep) active:scale-[0.99] transition-all shadow-[0_1px_2px_rgba(20,21,25,0.06)] font-semibold"
            >
              <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                />
                <path
                  fill="#34A853"
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                />
                <path
                  fill="#EA4335"
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                />
              </svg>
              <span>Continue with Google</span>
            </button>

            <Link href={`/login?next=${encodeURIComponent(`${window.location.pathname}${window.location.search}`)}`} onClick={onClose} className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl text-xs font-medium text-(color:--text-secondary) hover:text-(color:--text-primary) hover:bg-(--color-bg-deep) border border-(color:--border-subtle) transition-all">
              Sign in with email
            </Link>
          </div>

          <div className="mt-5 flex items-center justify-center gap-2 text-[11px] text-(color:--text-muted) font-mono">
            <ShieldCheck className="w-3.5 h-3.5 text-[color:light-dark(#047857,#6ee7b7)]" />
            <span>Protected by Supabase Auth</span>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
