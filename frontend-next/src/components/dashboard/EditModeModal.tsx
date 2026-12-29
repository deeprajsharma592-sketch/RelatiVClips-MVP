"use client";

import { useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  ArrowRight,
  Clapperboard,
  Layers,
  Mic,
  Scissors,
  Sparkles,
  Video,
  X,
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";

export interface EditModeModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

export default function EditModeModal({ isOpen, onClose }: EditModeModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const firstCardRef = useRef<HTMLAnchorElement>(null);
  const onCloseRef = useRef(onClose);

  useLayoutEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useLayoutEffect(() => {
    if (!isOpen || typeof document === "undefined") return;

    const previouslyFocused = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const dialog = dialogRef.current!;
    const focusStart = () => (firstCardRef.current ?? dialog).focus();
    const keepFocusInside = (event: FocusEvent) => {
      if (event.target instanceof Node && !dialog.contains(event.target)) focusStart();
    };
    focusStart();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const focusables = Array.from(
        dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
      ).filter((el) => el.tabIndex >= 0 && !el.closest("[hidden], [inert]"));
      const index = focusables.findIndex((el) => el === document.activeElement);
      const last = focusables.length - 1;
      if (index === -1 || index === (event.shiftKey ? 0 : last)) {
        event.preventDefault();
        (focusables[event.shiftKey ? last : 0] ?? dialog).focus();
      }
    };

    document.addEventListener("focusin", keepFocusInside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("focusin", keepFocusInside);
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = prevOverflow;
      if (previouslyFocused?.isConnected) previouslyFocused.focus({ preventScroll: true });
    };
  }, [isOpen]);

  if (!isOpen || typeof document === "undefined") return null;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#07080B]/80 p-3 sm:p-5 backdrop-blur-md"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          event.preventDefault();
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="edit-mode-modal-title"
        aria-describedby="edit-mode-modal-subtitle"
        tabIndex={-1}
        className="relative w-full max-w-[820px] max-h-[92vh] overflow-y-auto rounded-2xl border border-[#F2EFE9]/10 bg-[#0E0F12] text-[#F2EFE9] shadow-[0_32px_90px_rgba(0,0,0,0.72)] font-sans focus:outline-none"
      >
        {/* Subtle top rim */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-[#4D74FF]/55 to-transparent"
        />

        {/* Modal Header */}
        <div className="border-b border-[#F2EFE9]/[0.08] px-5 pt-5 pb-5 sm:px-7 sm:pt-6">
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-2.5">
              <BrandLogo onDark iconWidth={24} />
              <span
                aria-hidden="true"
                className="h-4 w-px bg-[#F2EFE9]/14"
              />
              <span className="rounded-md border border-[#F2EFE9]/10 bg-[#15171C] px-2 py-0.5 text-xs font-medium text-[#F2EFE9]/75">
                Edit Studio
              </span>
            </div>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close Edit Studio chooser"
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border border-[#F2EFE9]/10 bg-[#15171C] text-[#F2EFE9]/65 transition-colors duration-150 hover:border-[#F2EFE9]/20 hover:bg-[#1D2028] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none"
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>

          <h2
            id="edit-mode-modal-title"
            className="mt-4 text-xl sm:text-2xl font-semibold tracking-tight text-[#F2EFE9]"
          >
            Choose what you want to create
          </h2>
          <p
            id="edit-mode-modal-subtitle"
            className="mt-1.5 max-w-xl text-sm leading-relaxed text-[#F2EFE9]/[0.62]"
          >
            Talking Head Edits and Faceless Videos run on dedicated editing pipelines so every reel stays tight, deliberate, and ready to publish.
          </p>
        </div>

        {/* 2-Card Mode Grid */}
        <div className="grid grid-cols-1 gap-4 p-5 sm:p-7 md:grid-cols-2">
          {/* LEFT CARD — Talking Head Edits */}
          <Link
            ref={firstCardRef}
            href="/edit/talking-head"
            onClick={onClose}
            className="group relative flex flex-col justify-between rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] p-5 sm:p-6 transition-colors duration-200 hover:border-[#4D74FF]/55 hover:bg-[#191C23] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none"
          >
            <div>
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9] transition-colors duration-200 group-hover:border-[#4D74FF]/55 group-hover:bg-[#4D74FF]/14 group-hover:text-[#9CB3FF] motion-reduce:transition-none">
                  <Video size={20} aria-hidden="true" />
                </span>
                <span className="rounded-full border border-[#F2EFE9]/10 bg-[#1D2028] px-2.5 py-1 text-xs font-medium text-[#F2EFE9]/75">
                  Camera footage
                </span>
              </div>

              <h3 className="mt-5 text-lg font-semibold tracking-tight text-[#F2EFE9]">
                Talking Head Edits
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#F2EFE9]/[0.62]">
                Upload a speaker recording. Get an instant pause-trimmed base cut, three creative directions (TH1 / TH2 / TH3), and a publish-ready vertical reel.
              </p>

              <ul className="mt-5 space-y-2.5 border-t border-[#F2EFE9]/[0.08] pt-4 text-xs text-[#F2EFE9]/80">
                <li className="flex items-center gap-2.5">
                  <Scissors size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
                  <span>Instant pause cleanup &amp; tight base cut</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Sparkles size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
                  <span>Three creative directions (TH1 / TH2 / TH3)</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Mic size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
                  <span>Captions, speaker pacing &amp; clean MP4 export</span>
                </li>
              </ul>
            </div>

            <div className="mt-6 flex items-center justify-between rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-3.5 py-2.5 text-sm font-semibold text-[#F2EFE9] transition-colors duration-200 group-hover:border-[#4D74FF] group-hover:bg-[#4D74FF] group-hover:text-white motion-reduce:transition-none">
              <span>Open Talking Head Edits</span>
              <ArrowRight
                size={16}
                aria-hidden="true"
                className="transition-transform duration-200 group-hover:translate-x-1 motion-reduce:transform-none motion-reduce:transition-none"
              />
            </div>
          </Link>

          {/* RIGHT CARD — Faceless Videos */}
          <Link
            href="/edit/faceless"
            onClick={onClose}
            className="group relative flex flex-col justify-between rounded-xl border border-[#F2EFE9]/[0.08] bg-[#15171C] p-5 sm:p-6 transition-colors duration-200 hover:border-[#E8A849]/45 hover:bg-[#191C23] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none"
          >
            <div>
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#F2EFE9]/10 bg-[#1D2028] text-[#F2EFE9] transition-colors duration-200 group-hover:border-[#E8A849]/50 group-hover:bg-[#E8A849]/14 group-hover:text-[#E8A849] motion-reduce:transition-none">
                  <Clapperboard size={20} aria-hidden="true" />
                </span>
                <span className="rounded-full border border-[#F2EFE9]/10 bg-[#1D2028] px-2.5 py-1 text-xs font-medium text-[#F2EFE9]/75">
                  2D story engine
                </span>
              </div>

              <h3 className="mt-5 text-lg font-semibold tracking-tight text-[#F2EFE9]">
                Faceless Videos
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#F2EFE9]/[0.62]">
                Start from a one-line idea or script. Build a high-retention 2D story reel with consistent frames, voiceover, sound design, and captions.
              </p>

              <ul className="mt-5 space-y-2.5 border-t border-[#F2EFE9]/[0.08] pt-4 text-xs text-[#F2EFE9]/80">
                <li className="flex items-center gap-2.5">
                  <Sparkles size={14} className="shrink-0 text-[#E8A849]" aria-hidden="true" />
                  <span>Retention hooks &amp; structured story beats</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Layers size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
                  <span>Consistent 2D frames, overlays &amp; camera motion</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Mic size={14} className="shrink-0 text-[#4D74FF]" aria-hidden="true" />
                  <span>Voiceover, ambient score, SFX &amp; MP4 export</span>
                </li>
              </ul>
            </div>

            <div className="mt-6 flex items-center justify-between rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-3.5 py-2.5 text-sm font-semibold text-[#F2EFE9] transition-colors duration-200 group-hover:border-[#4D74FF] group-hover:bg-[#4D74FF] group-hover:text-white motion-reduce:transition-none">
              <span>Open Faceless Videos</span>
              <ArrowRight
                size={16}
                aria-hidden="true"
                className="transition-transform duration-200 group-hover:translate-x-1 motion-reduce:transform-none motion-reduce:transition-none"
              />
            </div>
          </Link>
        </div>

        {/* Footer bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#F2EFE9]/[0.08] bg-[#15171C]/65 px-5 py-3.5 text-xs sm:px-7">
          <Link
            href="/edit"
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded font-medium text-[#F2EFE9]/75 transition-colors hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF] motion-reduce:transition-none"
          >
            <span>Open standalone Edit hub</span>
            <ArrowRight size={13} aria-hidden="true" />
          </Link>
          <span className="inline-flex items-center gap-1.5 text-[#F2EFE9]/48">
            <kbd className="rounded border border-[#F2EFE9]/14 bg-[#1D2028] px-1.5 py-0.5 font-mono text-[10px] text-[#F2EFE9]/75">
              Esc
            </kbd>
            <span>to close</span>
          </span>
        </div>
      </div>
    </div>,
    document.body
  );
}
