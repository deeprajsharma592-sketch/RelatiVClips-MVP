"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ArrowRight, Link2, Upload } from "lucide-react";
import { shortsDraftHref } from "@/lib/shorts-draft";
import { useAuth } from "@/lib/AuthContext";

interface UseCaseHeroProps {
  eyebrow: string;
  titleLead: string;
  titleAccent: string;
  description: string;
  inputPlaceholder: string;
  sourceNote: string;
  openDraft?: boolean;
}

export default function UseCaseHero({
  eyebrow,
  titleLead,
  titleAccent,
  description,
  inputPlaceholder,
  sourceNote,
  openDraft = false,
}: UseCaseHeroProps) {
  const router = useRouter();
  const { user } = useAuth();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const raw = url.trim();
    if (!raw) {
      setError("Paste a YouTube link to get started.");
      return;
    }
    const source = /^https?:\/\//i.test(raw) ? raw : `https://${raw}`;
    if (!/(?:youtube\.com|youtu\.be)/i.test(source)) {
      setError("Use a YouTube link, for example https://youtube.com/watch?v=...");
      return;
    }
    const processHref = openDraft ? shortsDraftHref(source) : `/process?${new URLSearchParams({ url: source })}`;
    if (!processHref) {
      setError("Paste a link to a specific YouTube video.");
      return;
    }
    setError(null);
    if (!user) {
      router.push(`/signup?next=${encodeURIComponent(processHref)}`);
      return;
    }
    router.push(processHref);
  };

  const uploadHref = user ? "/dashboard" : "/signup?next=%2Fdashboard";

  return (
    <section className="relative overflow-hidden px-5 pb-16 pt-28 sm:px-8 sm:pb-20 sm:pt-32">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[620px] bg-[radial-gradient(ellipse_70%_60%_at_50%_0%,rgba(37,70,216,0.08),transparent_70%)]"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-24 -z-10 size-[520px] -translate-x-1/2 rounded-full border border-[#141519]/[0.045]"
      />

      <div className="mx-auto flex w-full max-w-[1080px] flex-col items-center text-center">
        <p className="flex items-center gap-3 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
          <span aria-hidden="true" className="h-px w-8 bg-current" />
          {eyebrow}
        </p>

        <h1 className="mt-5 max-w-[1000px] text-[clamp(3rem,7.2vw,6.4rem)] font-semibold leading-[0.93] tracking-[-0.055em] text-[#141519] text-balance">
          {titleLead}{" "}
          <span className="text-[#2546D8]">{titleAccent}</span>
        </h1>

        <p className="mt-6 max-w-[620px] text-[clamp(15px,1.35vw,18px)] leading-relaxed text-[#4B5260]">
          {description}
        </p>

        <form
          onSubmit={handleSubmit}
          className="mt-9 flex w-full max-w-[760px] flex-col items-center gap-3 sm:mt-10"
        >
          <div className="flex min-h-14 w-full items-center gap-2.5 rounded-full bg-white py-1.5 pl-4 pr-1.5 text-left ring-1 ring-inset ring-black/12 shadow-[0_12px_32px_rgba(20,21,25,0.08)] transition focus-within:ring-2 focus-within:ring-[#2546D8] sm:gap-3 sm:pl-5">
            <Link2 className="size-5 shrink-0 text-[#525A69]" aria-hidden="true" />
            <input
              type="text"
              inputMode="url"
              aria-label="YouTube link"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder={inputPlaceholder}
              className="min-w-0 flex-1 border-0 bg-transparent py-2 text-sm text-[#141519] placeholder:text-[#666E7D] focus:outline-none sm:text-base"
            />
            <button
              type="submit"
              className="hidden min-h-11 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-[#141519] px-4 text-sm font-semibold text-[#FAF8F3] transition hover:bg-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] sm:inline-flex sm:px-6"
            >
              {openDraft ? "Open in Studio" : "Get clips"}
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </div>
          <button
            type="submit"
            className="inline-flex min-h-12 w-full items-center justify-center gap-1.5 rounded-full bg-[#141519] px-5 text-sm font-semibold text-[#FAF8F3] transition hover:bg-[#2546D8] sm:hidden"
          >
            {openDraft ? "Open in Studio" : "Get clips"}
            <ArrowRight size={14} aria-hidden="true" />
          </button>

          <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-2 text-xs text-[#666E7D]">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
              2 free clips
            </span>
            <span aria-hidden="true" className="hidden size-1 rounded-full bg-[#C9C2B4] sm:block" />
            <span>No card required</span>
            <span aria-hidden="true" className="hidden size-1 rounded-full bg-[#C9C2B4] sm:block" />
            <Link
              href={uploadHref}
              className="inline-flex items-center gap-1 font-medium text-[#141519] underline decoration-[#141519]/25 underline-offset-4 transition hover:text-[#2546D8] hover:decoration-[#2546D8]"
            >
              <Upload size={12} aria-hidden="true" />
              Upload instead
            </Link>
          </div>
          {error && (
            <p role="alert" className="text-xs font-medium text-rose-700">
              {error}
            </p>
          )}
          <p className="max-w-[620px] text-[11px] leading-relaxed text-[#8A919E]">
            {sourceNote}
          </p>
        </form>
      </div>
    </section>
  );
}
