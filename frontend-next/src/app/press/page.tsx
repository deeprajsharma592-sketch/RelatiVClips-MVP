import { PUBLIC_ORIGIN } from "@/lib/public-origin";
/**
 * /press — Brand kit and downloadable assets.
 *
 * Shows: logo at different sizes, color palette, typography, downloadable files.
 * Public page (no auth) so journalists / partners can grab what they need.
 */

import Image from "next/image";
import Link from "next/link";
import { ArrowRight, Download } from "lucide-react";
import { Metadata } from "next";
import PressCopyButton from "./PressCopyButton";

export const metadata: Metadata = {
  title: "Press kit — RelatiV",
  description: "Download the RelatiV logo, brand colors, typography, and social cards. For press, partners, and creators who want to feature us.",
  alternates: { canonical: "/press" },
  openGraph: {
    title: "Press kit — RelatiV",
    description: "Logo, colors, type, and social cards. For press and partners.",
    url: `${PUBLIC_ORIGIN}/press`,
    images: ["/og-image.png"],
  },
};

const COLORS = [
  { name: "Cream", hex: "#FAF8F3", role: "Background" },
  { name: "Ink", hex: "#141519", role: "Text" },
  { name: "Blue", hex: "#2546D8", role: "Studio controls" },
  { name: "Periwinkle", hex: "#90B4FF", role: "Left pane" },
  { name: "Cobalt", hex: "#446EFF", role: "Right pane outline" },
  { name: "Navy", hex: "#1B2A52", role: "Right pane" },
  { name: "Emerald", hex: "#49BE96", role: "Play triangle" },
];

const FONTS = [
  { name: "Geist", family: "var(--font-geist)", role: "Headings", url: "https://fonts.google.com/specimen/Geist" },
  { name: "Inter", family: "var(--font-inter)", role: "Body and interface", url: "https://fonts.google.com/specimen/Inter" },
  { name: "Geist Mono", family: "var(--font-geist-mono)", role: "Technical details", url: "https://fonts.google.com/specimen/Geist+Mono" },
];

const ASSETS = [
  { name: "RelatiV mark", desc: "Scalable SVG", file: "/brand/relativ-mark.svg", type: "image/svg+xml" },
  { name: "RelatiV mark · 4K", desc: "WebP, 4096×4096", file: "/relativ-logo.webp", type: "image/webp" },
  { name: "Favicon", desc: "Scalable SVG", file: "/icon.svg", type: "image/svg+xml" },
  { name: "Apple touch icon", desc: "PNG, 180×180", file: "/apple-icon.png", type: "image/png" },
  { name: "Open Graph (Facebook / LinkedIn)", desc: "PNG, 1200×630", file: "/og-image.png", type: "image/png" },
  { name: "Twitter card", desc: "PNG, 1200×675", file: "/twitter-card.png", type: "image/png" },
];

export default function PressPage() {
  return (
    <>
      {/* Hero */}
      <section className="relative min-h-[60vh] flex items-center overflow-hidden pt-32 pb-16">
        <div className="pointer-events-none absolute inset-0 -z-10">
          <div
            className="absolute top-0 right-1/4 h-[500px] w-[500px] rounded-full blur-3xl"
            style={{ background: "radial-gradient(circle, rgba(217, 70, 239, 0.18) 0%, transparent 70%)" }}
          />
          <div
            className="absolute bottom-0 left-1/4 h-[400px] w-[400px] rounded-full blur-3xl"
            style={{ background: "radial-gradient(circle, rgba(6, 182, 212, 0.14) 0%, transparent 70%)" }}
          />
        </div>

        <div className="relative z-10 w-full max-w-5xl mx-auto px-6 text-center">
          <div className="flex items-center justify-center gap-3 mb-6">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>01</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Press kit</span>
          </div>

          <h1
            className="font-display font-semibold tracking-tight"
            style={{ fontSize: "clamp(2.5rem, 5.5vw, 4.5rem)", lineHeight: 0.98 }}
          >
            <span style={{ color: "var(--color-text-primary)" }}>Brand assets. </span>
            <span className="hero-text text-gradient-sunset">For press, partners, creators.</span>
          </h1>
          <p className="mt-6 text-lg max-w-2xl mx-auto" style={{ color: "var(--color-text-secondary)" }}>
            Logo, colors, type, social cards. Use the mark and palette consistently — the brand depends on it.
          </p>
        </div>
      </section>

      {/* Logo */}
      <section className="relative py-20 overflow-hidden" style={{ borderTop: "1px solid rgba(60, 50, 30, 0.08)" }}>
        <div className="max-w-7xl mx-auto px-6">
          <div className="flex items-center gap-3 mb-8">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>02</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Logo</span>
          </div>

          <div className="grid md:grid-cols-3 gap-5">
            {(["light", "dark"] as const).map(mode => (
              <div key={mode} className={`flex min-h-[220px] flex-col items-center justify-center rounded-[var(--radius-xl)] p-8 ${mode === "dark" ? "bg-[#1A1814] text-white" : "bg-white text-[#141519]"}`}>
                <Image src={`/brand/relativ-logo-${mode}.svg`} width={270} height={78} className="h-auto max-w-full" alt="RelatiV" unoptimized />
                <a href={`/brand/relativ-logo-${mode}.svg`} download className="mt-5 text-xs underline underline-offset-4">
                  Horizontal SVG for {mode} backgrounds
                </a>
                <a href={`/brand/relativ-stacked-${mode}.svg`} download className="mt-2 text-xs underline underline-offset-4">Stacked SVG for {mode} backgrounds</a>
              </div>
            ))}
            <div className="glass-card p-10 flex flex-col items-center justify-center min-h-[220px]">
              <div className="flex items-end gap-3">
                {[64, 32, 16].map(size => (
                  <Image key={size} src="/icon.svg" width={size} height={size} alt="" unoptimized />
                ))}
              </div>
              <p className="mt-5 text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>16, 32 and 64 px</p>
            </div>
          </div>
        </div>
      </section>

      {/* Color palette */}
      <section className="relative py-20 overflow-hidden">
        <div className="max-w-7xl mx-auto px-6">
          <div className="flex items-center gap-3 mb-8">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>03</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Palette</span>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {COLORS.map((c) => (
              <div key={c.hex} className="glass-card p-5">
                <div
                  className="w-full h-24 rounded-2xl mb-3"
                  style={{ background: c.hex, border: "1px solid rgba(60,50,30,0.10)" }}
                />
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-[14px] font-semibold" style={{ color: "var(--color-text-primary)" }}>{c.name}</p>
                    <p className="text-[10px] font-mono" style={{ color: "var(--color-text-muted)" }}>{c.role}</p>
                  </div>
                  <PressCopyButton text={c.hex} />
                </div>
                <code className="block mt-2 text-[11px] font-mono" style={{ color: "var(--color-text-secondary)" }}>{c.hex}</code>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Typography */}
      <section className="relative py-20 overflow-hidden" style={{ borderTop: "1px solid rgba(60, 50, 30, 0.08)" }}>
        <div className="max-w-7xl mx-auto px-6">
          <div className="flex items-center gap-3 mb-8">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>04</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Type</span>
          </div>

          <div className="grid md:grid-cols-3 gap-5">
            {FONTS.map((f) => (
              <div key={f.name} className="glass-card p-6">
                <p className="text-[10px] font-mono uppercase tracking-wider mb-3" style={{ color: "var(--color-text-muted)" }}>{f.role}</p>
                <p
                  className="mb-4"
                  style={{
                    fontFamily: f.family,
                    fontSize: "1.75rem",
                    fontWeight: 600,
                    color: "var(--color-text-primary)",
                    lineHeight: 1.1,
                  }}
                >
                  RelatiV Studio
                </p>
                <p className="text-[13px] mb-3" style={{ color: "var(--color-text-secondary)" }}>{f.name}</p>
                <div className="flex items-center justify-between text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>
                  <a href={f.url} target="_blank" rel="noopener" className="font-semibold" style={{ color: "var(--color-accent)" }}>
                    Get font ↗
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Downloadable assets */}
      <section className="relative py-20 overflow-hidden">
        <div className="max-w-7xl mx-auto px-6">
          <div className="flex items-center gap-3 mb-8">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>05</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Downloads</span>
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            {ASSETS.map((a) => (
              <a
                key={a.file}
                href={a.file}
                download
                className="glass-card hover-glow p-5 flex items-center justify-between group"
              >
                <div className="flex items-center gap-4">
                  <div
                    className="w-12 h-12 rounded-2xl flex items-center justify-center shrink-0"
                    style={{ background: "var(--gradient-sunset)", boxShadow: "0 4px 12px rgba(217, 70, 239, 0.20)" }}
                  >
                    <Download className="h-5 w-5 text-text-primary" />
                  </div>
                  <div>
                    <p className="text-[14px] font-semibold" style={{ color: "var(--color-text-primary)" }}>{a.name}</p>
                    <p className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>{a.desc}</p>
                  </div>
                </div>
                <span className="text-[12px] font-mono" style={{ color: "var(--color-accent)" }}>↓ {a.file.split("/").pop()}</span>
              </a>
            ))}
          </div>
        </div>
      </section>

      {/* Research */}
      <section className="relative py-20 overflow-hidden" style={{ borderTop: "1px solid rgba(60, 50, 30, 0.08)" }}>
        <div className="max-w-7xl mx-auto px-6">
          <div className="flex items-center gap-3 mb-8">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>06</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Research</span>
          </div>

          <div className="grid md:grid-cols-2 gap-5">
            <div className="glass-card p-6">
              <p className="text-[10px] font-mono uppercase tracking-wider mb-3" style={{ color: "var(--color-text-muted)" }}>Benchmark</p>
              <h2 className="font-display text-2xl font-semibold tracking-tight" style={{ color: "var(--color-text-primary)" }}>
                How we test AI video clippers
              </h2>
              <p className="mt-3 text-[14px] leading-7" style={{ color: "var(--color-text-secondary)" }}>
                Ten permissioned recordings, five tools, two independent reviewers and a fixed
                definition of usable. The method is public now; results are not published until
                every slot is resolved.
              </p>
              <Link href="/benchmark" className="mt-5 inline-flex items-center gap-2 text-[13px] font-semibold" style={{ color: "var(--color-accent)" }}>
                Read the protocol <ArrowRight className="h-4 w-4" />
              </Link>
            </div>

            <div className="glass-card p-6">
              <p className="text-[10px] font-mono uppercase tracking-wider mb-3" style={{ color: "var(--color-text-muted)" }}>Review requests</p>
              <h2 className="font-display text-2xl font-semibold tracking-tight" style={{ color: "var(--color-text-primary)" }}>
                Test the tools yourself
              </h2>
              <p className="mt-3 text-[14px] leading-7" style={{ color: "var(--color-text-secondary)" }}>
                Reviewers and newsletter editors can request the scoring sheet and a walkthrough
                of the review process. We will disclose RelatiV&apos;s participation and publish
                findings whether RelatiV wins or loses.
              </p>
              <Link href="/contact" className="mt-5 inline-flex items-center gap-2 text-[13px] font-semibold" style={{ color: "var(--color-accent)" }}>
                Contact the team <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Final CTA */}
      <section className="relative py-32 overflow-hidden">
        <div className="max-w-3xl mx-auto px-6 text-center">
          <div className="flex items-center justify-center gap-3 mb-6">
            <span className="text-[11px] font-mono" style={{ color: "var(--color-text-muted)" }}>07</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
            <span className="text-[11px] font-mono uppercase tracking-wider" style={{ color: "var(--color-text-muted)" }}>Need more?</span>
            <span className="h-px w-12" style={{ background: "var(--color-border-strong)" }} />
          </div>
          <h2
            className="font-display font-semibold tracking-tight"
            style={{ fontSize: "clamp(2.25rem, 4.5vw, 3.5rem)", lineHeight: 1.05 }}
          >
            <span style={{ color: "var(--color-text-primary)" }}>Need the source files, </span>
            <span className="hero-text text-gradient-ocean">or a custom variant?</span>
          </h2>
          <p className="mt-5 text-lg" style={{ color: "var(--color-text-secondary)" }}>
            Tell us where you plan to use the logo and which format you need.
          </p>
          <div className="mt-8 flex flex-col sm:flex-row items-center justify-center gap-3">
            <Link href="/" className="btn-primary btn-shine inline-flex items-center gap-2">
              Back to homepage
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link href="/contact" className="btn-ghost inline-flex items-center gap-2">
              Contact the team
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}
