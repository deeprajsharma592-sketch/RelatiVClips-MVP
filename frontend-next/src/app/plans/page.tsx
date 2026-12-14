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
    <div className="relative w-full bg-[#F6F3EC] text-[#141519] selection:bg-[#2546D8] selection:text-white overflow-hidden transition-colors">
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
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-600/10 border border-emerald-700/20 text-emerald-800 text-xs font-mono font-bold uppercase tracking-wider">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" />
              <span>Monthly creator plans</span>
            </div>
          </div>

          {/* Editorial Headline */}
          <h1 className="text-4xl sm:text-6xl lg:text-[64px] font-bold font-display tracking-tight text-[#141519] leading-[1.08]">
            Choose your clips. <br />
            <span className="text-[#141519]">
              100, 300 or 1,000.
            </span>
          </h1>

          {/* Supporting Copy — Creator-Focused */}
          <p className="text-base sm:text-lg text-[#4B5260] max-w-xl mx-auto font-sans leading-relaxed pt-1">
            Plan your output in clips per month. Each allowance covers base clip generation; optional polish and remakes use additional allowance.
          </p>

        </section>

        {/* ── Free tier: try before paying ── */}
        <section className="mb-6" aria-label="Free trial">
          <div className="flex flex-col gap-5 rounded-[22px] border border-emerald-700/25 bg-emerald-50/70 p-6 sm:flex-row sm:items-center sm:justify-between sm:p-7">
            <div className="flex items-start gap-4">
              <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-emerald-600/15 font-mono text-[13px] font-bold text-emerald-800">
                $0
              </span>
              <div>
                <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-[#141519]">
                  Try it free first — 2 clips, no card.
                </h2>
                <p className="mt-1 max-w-xl text-sm leading-relaxed text-[#4B5260]">
                  Sign up and generate your first two clips at no cost, including captions and vertical framing. Keep the exports. Upgrade only when you want more volume.
                </p>
              </div>
            </div>
            <Link
              href={getAppDashboardUrl()}
              className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-full bg-[#141519] px-6 text-sm font-semibold text-[#FAF8F3] transition-colors hover:bg-[#2546D8]"
            >
              Start free — 2 clips
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>

        {/* ══════════════════════════════════════════════════════════
            SECTION 02: 3 INTERACTIVE CREATOR PRICING CARDS
            ══════════════════════════════════════════════════════════ */}
        <section className="mb-14">
          <InteractiveTierCards defaultBillingCycle="monthly" showBillingToggle={false} />
          <p className="mt-6 text-sm leading-relaxed text-[#4B5260]">Allowances are up to the stated number of base clips each month. Optional polish uses an additional quarter of a base clip allowance per clip. A remake uses two base clip allowances plus the clips generated. Source-length limits also apply. <a href="#pricing-faq" className="font-medium text-[#2546D8] underline">See how clip allowances work.</a></p>
        </section>

          {/* ══════════════════════════════════════════════════════════
              SECTION 03: ENTERPRISE CALLOUT FOR HIGH-VOLUME CREATORS
              ══════════════════════════════════════════════════════════ */}
          <div className="mt-8 sm:mt-10 rounded-2xl border border-[#141519]/10 bg-white p-6 sm:p-7 flex flex-col sm:flex-row items-center justify-between gap-4 text-center sm:text-left shadow-sm">
            <div className="space-y-1">
              <h3 className="font-display font-semibold text-lg text-[#141519]">
                Need more with API endpoint or custom volume?
              </h3>
              <p className="text-xs sm:text-sm text-[#4B5260] font-sans max-w-2xl">
                High-volume processing pipelines, dedicated GPU compute instances, webhook callbacks, and developer REST API access.
              </p>
            </div>
            <Link
              href="/contact?intent=api"
              className="inline-flex items-center gap-2 px-6 py-2.5 rounded-full text-xs sm:text-sm font-semibold bg-[#EDE8DD] hover:bg-[#E2DCCE] text-[#141519] border border-[#141519]/12 transition-all shrink-0"
            >
              <span>Contact us</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

        {/* ══════════════════════════════════════════════════════════
            SECTION 04: FREQUENTLY ASKED QUESTIONS (Creator-Focused)
            ══════════════════════════════════════════════════════════ */}
        <section id="pricing-faq" className="mt-20 sm:mt-24 pt-12 border-t border-[#141519]/10">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-start">
            {/* Left Column (35%) — Sticky Header & Context */}
            <div className="lg:col-span-4 space-y-4 lg:sticky lg:top-28 self-start">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white border border-[#141519]/10 text-xs font-mono text-[#4B5260] uppercase tracking-wider">
                <HelpCircle className="w-3.5 h-3.5 text-cyan-500 dark:text-cyan-400" />
                <span>FREQUENTLY ASKED</span>
              </div>
              <h2 className="font-display font-bold text-3xl sm:text-4xl text-[#141519] tracking-tight leading-tight">
                Things creators ask first.
              </h2>
              <p className="text-sm text-[#4B5260] font-sans leading-relaxed">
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
                <details key={item.q} className="group rounded-2xl border border-[#141519]/10 bg-white">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 p-5 font-medium text-[#141519]">
                    {item.q}<ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" />
                  </summary>
                  <p className="px-5 pb-5 text-sm leading-relaxed text-[#4B5260]">{item.a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ══════════════════════════════════════════════════════════
            SECTION 05: FINAL CONSULTATION CTA (Unified Width Banner)
            ══════════════════════════════════════════════════════════ */}
        <section className="mt-20 sm:mt-24 rounded-3xl border border-[#141519]/10 bg-white p-10 sm:p-14 text-center space-y-6 shadow-md relative overflow-hidden">
          {/* Subtle top illuminated gradient edge */}
          <div
            className="absolute inset-x-0 -top-px h-px pointer-events-none"
            style={{
              background:
                "linear-gradient(90deg, transparent 0%, rgba(56, 189, 248, 0.4) 30%, rgba(245, 158, 11, 0.4) 70%, transparent 100%)",
            }}
          />

          <div className="max-w-xl mx-auto space-y-3">
            <span className="text-xs font-mono font-semibold text-[#666E7D] uppercase tracking-wider block">
              NOT SURE WHICH PLAN FITS?
            </span>
            <h2 className="font-display font-bold text-3xl sm:text-4xl lg:text-5xl text-[#141519] tracking-tight">
              Talk to us. 20 minutes.
            </h2>
            <p className="text-sm sm:text-base text-[#4B5260] font-sans leading-relaxed">
              We&apos;ll look at your channel or creator workflow together, review volume estimates, and find the right setup. No aggressive sales pitch.
            </p>
          </div>

          <div className="pt-2 flex flex-col sm:flex-row items-center justify-center gap-3">
            <Link
              href="/contact"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-8 py-3.5 rounded-full bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] font-semibold text-sm shadow-md transition-all active:scale-[0.98]"
            >
              <MessageSquare className="w-4 h-4 text-current" />
              <span>Book a 20-min call</span>
            </Link>

            <Link
              href={getAppDashboardUrl()}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-full bg-[#EDE8DD] hover:bg-[#E2DCCE] text-[#141519] font-medium text-sm border border-[#141519]/12 transition-all"
            >
              <span>Try studio free first</span>
              <ArrowRight className="w-4 h-4 text-[#4B5260]" />
            </Link>
          </div>
        </section>
      </div>
    </div>
  );
}
