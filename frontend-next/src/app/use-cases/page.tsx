import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { USE_CASES } from "@/lib/useCases";

export const metadata: Metadata = {
  title: "Use cases — RelatiV",
  description:
    "See how creators, podcasters, streamers, agencies and brands turn long-form video into short clips with RelatiV.",
  alternates: { canonical: "/use-cases" },
  openGraph: {
    title: "Use cases — RelatiV",
    description:
      "One clipper for creators, podcasters, streamers, agencies and brands.",
    url: "/use-cases",
    images: [{ url: "/og-image.png", width: 1200, height: 630, alt: "RelatiV use cases" }],
  },
};

export default function UseCasesPage() {
  return (
    <main className="min-h-screen bg-[#F6F3EC] text-[#141519] selection:bg-[#2546D8] selection:text-white">
      <section className="relative overflow-hidden px-5 pb-14 pt-28 sm:px-8 sm:pb-16 sm:pt-32">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[560px] bg-[radial-gradient(ellipse_70%_60%_at_50%_0%,rgba(37,70,216,0.08),transparent_70%)]"
        />
        <div className="mx-auto max-w-[1080px] text-center">
          <p className="flex items-center justify-center gap-3 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
            <span aria-hidden="true" className="h-px w-8 bg-current" />
            Use cases
          </p>
          <h1 className="mt-5 text-[clamp(2.8rem,6.6vw,5.7rem)] font-semibold leading-[0.94] tracking-[-0.055em] text-[#141519] text-balance">
            One clipper.{" "}
            <span className="text-[#2546D8]">Every use case.</span>
          </h1>
          <p className="mx-auto mt-6 max-w-[650px] text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
            The same taste-led workflow, shaped for the way your team already
            makes video. Pick a use case to see the clips, the math and the
            comparison.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/signup"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-[#141519] px-5 text-sm font-semibold text-[#FAF8F3] transition hover:bg-[#2546D8]"
            >
              Start with 2 free clips
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
            <Link
              href="/plans"
              className="inline-flex min-h-11 items-center justify-center rounded-full border border-[#141519]/15 bg-white px-5 text-sm font-semibold text-[#141519] transition hover:border-[#2546D8]/40 hover:text-[#2546D8]"
            >
              Compare plans
            </Link>
          </div>
        </div>
      </section>

      <section className="mx-auto w-full max-w-[1180px] px-5 pb-20 sm:px-8 sm:pb-24">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {USE_CASES.map((useCase) => (
            <Link
              key={useCase.slug}
              href={`/use-cases/${useCase.slug}`}
              className="group flex flex-col justify-between rounded-2xl border border-[#141519]/10 bg-white p-5 transition hover:-translate-y-0.5 hover:border-[#2546D8]/30 hover:shadow-[0_14px_34px_rgba(20,21,25,0.08)]"
            >
              <div>
                <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-[#8A919E]">
                  {useCase.eyebrow}
                </p>
                <h2 className="mt-2 font-display text-xl font-semibold tracking-[-0.035em] text-[#141519] group-hover:text-[#2546D8]">
                  {useCase.titleLead} {useCase.titleAccent}
                </h2>
                <p className="mt-2 text-[12.5px] leading-relaxed text-[#666E7D]">
                  {useCase.description}
                </p>
              </div>
              <span className="mt-5 inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#2546D8]">
                View use case
                <ArrowUpRight size={11} aria-hidden="true" />
              </span>
            </Link>
          ))}
        </div>
      </section>
    </main>
  );
}
