import type { Metadata } from "next";
import { PLAN_FAQS } from "@/lib/product-facts";

export const metadata: Metadata = {
  title: "RelatiV Pricing — 100, 300 or 1,000 Clips per Month",
  description: "Compare RelatiV Go, Pro Studio and Max. Choose up to 100, 300 or 1,000 base clips per month, with clear explanations of optional polish and remakes.",
  alternates: { canonical: "/plans" },
  openGraph: { title: "RelatiV clip plans", description: "100, 300 or 1,000 base clips per month. See allowances and optional charges.", url: "/plans" },
};

/**
 * /plans — RelatiV Clips Creator Pricing
 *
 * Streamlined creator-only pricing architecture:
 * - 3 Creator Plans powered by Polar: Go, Pro Studio, and Max
 * - Zero audience selector / tabs: Clean, immediate display of creator plans
 * - Enterprise scale callout for 150+ clips / team accounts
 * - Creator-focused FAQ accordion
 * - Final 20-minute consultation CTA
 */

import Link from "next/link";
import {
  ChevronDown,
  ArrowRight,
  MessageSquare,
  HelpCircle,
} from "lucide-react";
import { getAppDashboardUrl } from "@/lib/domain";
import InteractiveTierCards from "@/components/pricing/InteractiveTierCards";

export default function PlansPage() {
  return (
    <div className="relative w-full bg-[#F7F8FA] dark:bg-[#05060A] text-[#111318] dark:text-[#F4F6FA] selection:bg-amber-400 selection:text-black overflow-hidden transition-colors">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({
        "@context": "https://schema.org", "@type": "FAQPage",
        mainEntity: PLAN_FAQS.map(({ q, a }) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })),
      }).replace(/</g, "\\u003c") }} />
      {/* ── Subtle Background Grid & Atmospheric Illumination ── */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(#D1D5DB_1px,transparent_1px)] dark:bg-[radial-gradient(#1A1F2C_1px,transparent_1px)] [background-size:24px_24px] opacity-30" />
      <div className="pointer-events-none absolute top-10 left-1/2 -translate-x-1/2 w-[900px] h-[450px] bg-gradient-to-b from-indigo-500/10 via-purple-500/05 to-transparent blur-[140px]" />

      {/* ── Main Content Grid (1160px Max Width) ── */}
      <div className="relative z-10 max-w-6xl mx-auto px-6 py-14 sm:py-20">
        {/* ══════════════════════════════════════════════════════════
            SECTION 01: PRICING INTRODUCTION (Center-aligned Hero)
            ══════════════════════════════════════════════════════════ */}
        <section className="text-center max-w-3xl mx-auto space-y-4 mb-12 sm:mb-14">
          {/* Understated Monospace Telemetry Badge & Launch Special */}
          <div className="flex flex-wrap items-center justify-center gap-2">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-black/[0.04] dark:bg-white/[0.04] border border-black/10 dark:border-white/[0.08] text-xs font-mono text-zinc-600 dark:text-zinc-400 uppercase tracking-wider">
              <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 dark:bg-cyan-400 animate-pulse" />
              <span>[Φ-PRICING] · CREATOR PLANS</span>
            </div>
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 text-xs font-mono font-bold uppercase tracking-wider">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              <span>Monthly creator plans</span>
            </div>
          </div>

          {/* Editorial Headline */}
          <h1 className="text-4xl sm:text-6xl lg:text-[64px] font-bold font-display tracking-tight text-zinc-900 dark:text-white leading-[1.08]">
            Choose your clips. <br />
            <span className="text-zinc-900 dark:text-white drop-shadow-sm dark:drop-shadow-[0_0_35px_rgba(255,255,255,0.35)]">
              100, 300 or 1,000.
            </span>
          </h1>

          {/* Supporting Copy — Creator-Focused */}
          <p className="text-base sm:text-lg text-zinc-600 dark:text-zinc-400 max-w-xl mx-auto font-sans leading-relaxed pt-1">
            Plan your output in clips per month. Each allowance covers base clip generation; optional polish and remakes use additional allowance.
          </p>

        </section>

        {/* ══════════════════════════════════════════════════════════
            SECTION 02: 3 INTERACTIVE CREATOR PRICING CARDS
            ══════════════════════════════════════════════════════════ */}
        <section className="mb-14">
          <InteractiveTierCards defaultBillingCycle="monthly" showBillingToggle={false} />
          <p className="mt-6 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">Allowances are up to the stated number of base clips each month. Optional polish uses an additional quarter of a base clip allowance per clip. A remake uses two base clip allowances plus the clips generated. Source-length limits also apply. <a href="#pricing-faq" className="underline">See how clip allowances work.</a></p>
        </section>

          {/* ══════════════════════════════════════════════════════════
              SECTION 03: ENTERPRISE CALLOUT FOR HIGH-VOLUME CREATORS
              ══════════════════════════════════════════════════════════ */}
          <div className="mt-8 sm:mt-10 rounded-2xl border border-black/10 dark:border-white/10 bg-white dark:bg-[#0B0D12] p-6 sm:p-7 flex flex-col sm:flex-row items-center justify-between gap-4 text-center sm:text-left shadow-sm dark:shadow-lg">
            <div className="space-y-1">
              <h3 className="font-display font-semibold text-lg text-zinc-900 dark:text-white">
                Need more with API endpoint or custom volume?
              </h3>
              <p className="text-xs sm:text-sm text-zinc-600 dark:text-zinc-400 font-sans max-w-2xl">
                High-volume processing pipelines, dedicated GPU compute instances, webhook callbacks, and developer REST API access.
              </p>
            </div>
            <Link
              href="/contact?intent=api"
              className="inline-flex items-center gap-2 px-6 py-2.5 rounded-full text-xs sm:text-sm font-semibold bg-black/[0.04] hover:bg-black/[0.08] text-zinc-900 dark:bg-white/[0.06] dark:hover:bg-white/15 dark:text-white border border-black/10 dark:border-white/10 transition-all shrink-0"
            >
              <span>Contact us</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

        {/* ══════════════════════════════════════════════════════════
            SECTION 04: FREQUENTLY ASKED QUESTIONS (Creator-Focused)
            ══════════════════════════════════════════════════════════ */}
        <section id="pricing-faq" className="mt-20 sm:mt-24 pt-12 border-t border-black/[0.08] dark:border-white/[0.08]">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-start">
            {/* Left Column (35%) — Sticky Header & Context */}
            <div className="lg:col-span-4 space-y-4 lg:sticky lg:top-28 self-start">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-black/[0.04] dark:bg-white/[0.04] border border-black/10 dark:border-white/[0.08] text-xs font-mono text-zinc-600 dark:text-zinc-400 uppercase tracking-wider">
                <HelpCircle className="w-3.5 h-3.5 text-cyan-500 dark:text-cyan-400" />
                <span>FREQUENTLY ASKED</span>
              </div>
              <h2 className="font-display font-bold text-3xl sm:text-4xl text-zinc-900 dark:text-white tracking-tight leading-tight">
                Things creators ask first.
              </h2>
              <p className="text-sm text-zinc-600 dark:text-zinc-400 font-sans leading-relaxed">
                Everything you need to know about creator plans, clip limits, billing, and cancellations.
              </p>
              <div className="pt-2">
                <Link
                  href="/contact"
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-600 dark:text-cyan-400 hover:text-cyan-700 dark:hover:text-cyan-300 transition-colors"
                >
                  <span>Have a specific question? Ask our team</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>

            {/* Right Column (65%) — Clean Accordion Rows */}
            <div className="lg:col-span-8 space-y-3">
              {PLAN_FAQS.map((item) => (
                <details key={item.q} className="group rounded-2xl border border-black/10 dark:border-white/[0.08] bg-white dark:bg-[#0B0D12]">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 p-5 font-medium text-zinc-900 dark:text-white">
                    {item.q}<ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" />
                  </summary>
                  <p className="px-5 pb-5 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">{item.a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ══════════════════════════════════════════════════════════
            SECTION 05: FINAL CONSULTATION CTA (Unified Width Banner)
            ══════════════════════════════════════════════════════════ */}
        <section className="mt-20 sm:mt-24 rounded-3xl border border-black/10 dark:border-white/10 bg-white dark:bg-gradient-to-b dark:from-[#0B0D12] dark:to-black p-10 sm:p-14 text-center space-y-6 shadow-lg dark:shadow-2xl relative overflow-hidden">
          {/* Subtle top illuminated gradient edge */}
          <div
            className="absolute inset-x-0 -top-px h-px pointer-events-none"
            style={{
              background:
                "linear-gradient(90deg, transparent 0%, rgba(56, 189, 248, 0.4) 30%, rgba(245, 158, 11, 0.4) 70%, transparent 100%)",
            }}
          />

          <div className="max-w-xl mx-auto space-y-3">
            <span className="text-xs font-mono font-semibold text-zinc-500 dark:text-zinc-400 uppercase tracking-wider block">
              NOT SURE WHICH PLAN FITS?
            </span>
            <h2 className="font-display font-bold text-3xl sm:text-4xl lg:text-5xl text-zinc-900 dark:text-white tracking-tight">
              Talk to us. 20 minutes.
            </h2>
            <p className="text-sm sm:text-base text-zinc-600 dark:text-zinc-400 font-sans leading-relaxed">
              We&apos;ll look at your channel or creator workflow together, review volume estimates, and find the right setup. No aggressive sales pitch.
            </p>
          </div>

          <div className="pt-2 flex flex-col sm:flex-row items-center justify-center gap-3">
            <Link
              href="/contact"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-8 py-3.5 rounded-full bg-[#111318] text-white hover:bg-black dark:bg-white dark:text-black dark:hover:bg-zinc-100 font-semibold text-sm shadow-md transition-all active:scale-[0.98]"
            >
              <MessageSquare className="w-4 h-4 text-white dark:text-black" />
              <span>Book a 20-min call</span>
            </Link>

            <Link
              href={getAppDashboardUrl()}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-full bg-black/[0.04] hover:bg-black/[0.08] text-zinc-800 dark:bg-white/[0.05] dark:hover:bg-white/[0.1] dark:text-zinc-300 dark:hover:text-white font-medium text-sm border border-black/10 dark:border-white/10 transition-all"
            >
              <span>Try studio free first</span>
              <ArrowRight className="w-4 h-4 text-zinc-500 dark:text-zinc-400" />
            </Link>
          </div>
        </section>
      </div>
    </div>
  );
}
