"use client";

import React, { useState, useEffect, useEffectEvent } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { X, Check } from "lucide-react";

export interface DislikeFeedbackData {
  reason_codes: string[];
  reason_other_text?: string;
}

interface DislikeFeedbackPopupProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (data: DislikeFeedbackData) => void;
  initialTimerSeconds?: number;
}

const REASON_OPTIONS = [
  { id: "hook_bad", label: "Hook is not good" },
  { id: "face_track_bad", label: "Face not tracked well" },
  { id: "no_context", label: "Wrong moment / no context" },
  { id: "captions_bad", label: "Captions are off" },
  { id: "length_bad", label: "Too long / too short" },
  { id: "other", label: "Other" },
];

export default function DislikeFeedbackPopup({ isOpen, ...props }: DislikeFeedbackPopupProps) {
  return isOpen ? <FeedbackForm key={props.initialTimerSeconds} {...props} /> : null;
}

function FeedbackForm({
  onClose,
  onSubmit,
  initialTimerSeconds = 5,
}: Omit<DislikeFeedbackPopupProps, "isOpen">) {
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);
  const [otherText, setOtherText] = useState("");
  const [timeLeftMs, setTimeLeftMs] = useState(initialTimerSeconds * 1000);
  const [isTyping, setIsTyping] = useState(false);

  const totalDurationMs = initialTimerSeconds * 1000;
  const submitOnTimeout = useEffectEvent(() => {
    onSubmit({
      reason_codes: selectedCodes,
      reason_other_text: otherText ? otherText.slice(0, 280) : undefined,
    });
    onClose();
  });

  useEffect(() => {
    if (isTyping) return;
    const timer = setTimeout(() => {
      if (timeLeftMs <= 100) submitOnTimeout();
      else setTimeLeftMs(timeLeftMs - 100);
    }, 100);
    return () => clearTimeout(timer);
  }, [isTyping, timeLeftMs]);

  const toggleReason = (id: string) => {
    setSelectedCodes((prev) => {
      const next = prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id];
      return next;
    });

    // If selecting "Other", give extra time
    if (id === "other") {
      setTimeLeftMs((prev) => Math.max(prev, 8000));
    }
  };

  const handleManualSubmit = () => {
    onSubmit({
      reason_codes: selectedCodes,
      reason_other_text: otherText.trim() ? otherText.trim().slice(0, 280) : undefined,
    });
    onClose();
  };

  const progressPercent = Math.max(0, Math.min(100, (timeLeftMs / totalDurationMs) * 100));

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0, y: 10, scale: 0.95 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 10, scale: 0.95 }}
        transition={{ duration: 0.18, ease: "easeOut" }}
        onClick={(e) => e.stopPropagation()}
        className="absolute z-50 left-0 top-12 w-80 max-w-[calc(100vw-5rem)] sm:w-96 bg-(--surface-primary) border border-(color:--border-interactive) rounded-xl shadow-[0_18px_48px_rgba(20,21,25,0.18)] text-(color:--text-primary) font-sans p-4 select-none backdrop-blur-md"
      >
        {/* Countdown Bar */}
        <div className="absolute top-0 left-0 right-0 h-1 bg-(--surface-secondary) rounded-t-xl overflow-hidden">
          <motion.div
            className={`h-full transition-all duration-100 ${
              isTyping ? "bg-amber-400" : "bg-emerald-500"
            }`}
            style={{ width: isTyping ? "100%" : `${progressPercent}%` }}
          />
        </div>

        {/* Header */}
        <div className="flex items-center justify-between pb-2 mb-3 border-b border-(color:--border-subtle)">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-(color:--text-primary)">Why didn’t this clip work?</span>
            {isTyping ? (
              <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/10 text-[color:light-dark(#92400e,#fcd34d)] border border-amber-600/20">
                Timer Paused
              </span>
            ) : (
              <span className="text-[11px] font-mono text-(color:--text-muted)">
                {Math.ceil(timeLeftMs / 1000)}s
              </span>
            )}
          </div>
          <button
            onClick={() => {
              // Auto-dismiss saves without reasons
              onSubmit({ reason_codes: [] });
              onClose();
            }}
            className="p-1 rounded-md text-(color:--text-muted) hover:text-(color:--text-primary) hover:bg-(--surface-secondary) transition"
            title="Dismiss popup"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Reason Chips (Multi-select) */}
        <div className="flex flex-wrap gap-1.5 mb-3">
          {REASON_OPTIONS.map((opt) => {
            const isSelected = selectedCodes.includes(opt.id);
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => toggleReason(opt.id)}
                className={`text-xs px-2.5 py-1.5 rounded-lg border transition-all cursor-pointer flex items-center gap-1.5 ${
                  isSelected
                    ? "bg-emerald-500/10 border-emerald-600/50 text-[color:light-dark(#047857,#6ee7b7)] font-medium shadow-[0_1px_2px_rgba(5,150,105,0.12)]"
                    : "bg-(--surface-primary) border-(color:--border-subtle) text-(color:--text-secondary) hover:border-(color:--border-interactive) hover:text-(color:--text-primary)"
                }`}
              >
                {isSelected && <Check className="w-3 h-3 text-[color:light-dark(#047857,#6ee7b7)] shrink-0" />}
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>

        {/* "Other" text input when selected */}
        {selectedCodes.includes("other") && (
          <div className="mb-3">
            <div className="relative">
              <textarea
                value={otherText}
                maxLength={280}
                placeholder="Briefly tell us what felt off (max 280 chars)..."
                onChange={(e) => {
                  setOtherText(e.target.value);
                  setIsTyping(true);
                }}
                onFocus={() => setIsTyping(true)}
                onBlur={() => setIsTyping(false)}
                rows={2}
                className="w-full text-xs bg-(--surface-primary) border border-(color:--border-interactive) focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/15 rounded-lg p-2 text-(color:--text-primary) placeholder:text-(color:--text-muted) focus:outline-none resize-none transition"
              />
              <span className="absolute bottom-1.5 right-2 text-[10px] font-mono text-(color:--text-muted)">
                {otherText.length}/280
              </span>
            </div>
          </div>
        )}

        {/* Submit Button (saves immediately on tap) */}
        <div className="flex items-center justify-between pt-1">
          <span className="text-[10px] text-(color:--text-muted)">Auto-saves on timeout</span>
          <button
            type="button"
            onClick={handleManualSubmit}
            className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-medium transition cursor-pointer shadow-sm flex items-center gap-1"
          >
            <span>Submit</span>
          </button>
        </div>
      </motion.div>
    </AnimatePresence>
  );
}
