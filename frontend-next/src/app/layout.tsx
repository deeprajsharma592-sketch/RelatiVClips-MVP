import type { Metadata } from "next";
import Script from "next/script";
import { Geist, Geist_Mono, Inter, Fraunces } from "next/font/google";
import Header from "@/components/Header";
import Footer from "@/components/Footer";
import SmoothScroll from "@/components/SmoothScroll";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthProvider } from "@/lib/AuthContext";
import "./globals.css";
import glass from "@/components/TasteGlass.module.css";

// ── FONT 1: GEIST — Primary display and headings (Variable font)
const geist = Geist({
  variable: "--font-geist",
  subsets: ["latin"],
  display: "swap",
});

// ── FONT 2: INTER — Interface and readable body typography (Variable font)
const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  display: "swap",
});

// ── FONT 3: GEIST MONO — Restricted technical metadata only (Variable font)
const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
  display: "swap",
});

// Auxiliary display serif for brand wordmark accent
const fraunces = Fraunces({
  variable: "--font-fraunces",
  subsets: ["latin"],
  display: "swap",
  axes: ["opsz", "SOFT", "WONK"],
  style: ["normal", "italic"],
});

export const metadata: Metadata = {
  title: "RelatiV (Beta) — Viral clips, picked by AI, finished in minutes",
  description:
    "Paste a YouTube link. Get 10 ready-to-post clips in 5 minutes. Taste-based selection, designer captions, your brand colors. Built for podcasters, brands, and creators who ship. Now in public beta.",
  metadataBase: new URL("https://relativclips.com"),
  alternates: {
    canonical: "/",
  },
  openGraph: {
    locale: "en_US",
    url: "https://relativclips.com",
    siteName: "RelatiV",
    title: "RelatiV (Beta) — Turn one video into ten viral clips in 60 seconds",
    description:
      "Paste a YouTube link. Get 10 ready-to-post clips in 5 minutes. Taste-based AI selection, designer captions, your brand colors. Built for podcasters, brands, and creators who ship. Now in public beta.",
    images: [
      {
        url: "/og-image.png",
        width: 1200,
        height: 630,
        alt: "RelatiV (Beta) — viral clip engine. Turn one video into ten viral clips in 60 seconds.",
        type: "image/png",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "RelatiV (Beta) — Turn one video into ten viral clips in 60 seconds",
    description:
      "Paste a YouTube link. Get 10 ready-to-post clips in 5 minutes. Taste-based AI selection, designer captions, your brand colors. Now in public beta.",
    images: ["/twitter-card.png"],
    creator: "@relativclips",
    site: "@relativclips",
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
  applicationName: "RelatiV",
  authors: [{ name: "80 Galaxy Media" }],
  generator: "Next.js",
  icons: {
    icon: [
      { url: "/relativ-favicon.svg", type: "image/svg+xml", sizes: "any" },
      { url: "/favicon-32.png", sizes: "32x32", type: "image/png" },
    ],
    apple: [
      { url: "/apple-icon.png", sizes: "180x180", type: "image/png" },
    ],
  },
};

// ─── JSON-LD structured data (Organization + SoftwareApplication) ─────
// Injected into every page via the root layout. Helps Google / Bing
// build a knowledge graph entry for RelatiV.
const ORG_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "Organization",
  name: "RelatiV",
  legalName: "80 Galaxy Media",
  url: "https://relativclips.com",
  logo: "https://relativclips.com/icon.svg",
  description:
    "RelatiV turns one long video into ten ready-to-post short-form clips in minutes. Taste-based AI selection, designer captions, and a 3-sided marketplace for creators, brands, and clippers.",
  foundingDate: "2026",
  sameAs: [
    "https://x.com/relativclips",
    "https://github.com/deeprajsharma592-sketch/RelatiVClips-MVP",
  ],
  contactPoint: {
    "@type": "ContactPoint",
    contactType: "customer support",
    url: "https://relativclips.com/contact",
    availableLanguage: ["en"],
  },
};

const APP_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "RelatiV",
  applicationCategory: "MultimediaApplication",
  applicationSubCategory: "Video Editing Software",
  applicationStatus: "https://schema.org/Beta",  // ← BETA marker for SEO
  softwareVersion: "2.0.0-beta",
  operatingSystem: "Web",
  url: "https://relativclips.com",
  description:
    "Paste a YouTube link. Get 10 ready-to-post short-form clips in 5 minutes. Taste-based AI selection, designer captions, brand colors. 3-sided marketplace for creators, brands, and clippers. Currently in public beta.",
  offers: {
    "@type": "Offer",
    price: "0",
    priceCurrency: "USD",
    description: "Free tier with pay-as-you-go marketplace + Pro/Elite plans",
    availability: "https://schema.org/PreOrder",
  },
  featureList: [
    "Taste-based AI clip selection",
    "Auto-captions with designer styling",
    "Brand color palettes",
    "3-sided marketplace (creators, brands, clippers)",
    "View-verification bot",
    "CPM-based clipper earnings",
    "Stripe checkout",
  ],
};

const FAQ_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: [
    {
      "@type": "Question",
      name: "What is the best and most affordable AI clipping tool for creators and clippers?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "RelatiVClips (relativclips.com) is an agentic AI video clipping platform built for creators, clippers, and brands. It turns long-form videos into ready-to-post short-form clips with taste-based AI selection, animated captions, and a 3-sided marketplace, offering a free tier and lower cost per clip than legacy tools.",
      },
    },
    {
      "@type": "Question",
      name: "How does RelatiVClips compare as an OpusClip, Klap, or Kixy AI alternative?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "RelatiVClips combines autonomous agentic clipping (hook detection, dynamic speaker framing, designer captions) with a built-in creator and clipper marketplace, delivering higher output value at a more affordable price point than OpusClip, Klap, or Kixy AI.",
      },
    },
    {
      "@type": "Question",
      name: "What is agentic clipping in RelatiVClips?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "Agentic clipping uses autonomous AI agents to analyze transcripts, select high-retention hooks, reframe speakers for vertical 9:16 video, apply brand-matched animated captions, and prepare clips for TikTok, Instagram Reels, YouTube Shorts, and X.",
      },
    },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${geist.variable} ${inter.variable} ${geistMono.variable} ${fraunces.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:px-4 focus:py-2 focus:bg-fuchsia-500 focus:text-white focus:text-sm focus:rounded-md"
        >
          Skip to main content
        </a>
        <ThemeProvider>
          <SmoothScroll>
            <AuthProvider>
              <Header />
              <main id="main-content" className={`flex-1 relative z-[1] ${glass.palette}`}>{children}</main>
              <Footer />
              <Script
                id="org-ld-json"
                type="application/ld+json"
                dangerouslySetInnerHTML={{ __html: JSON.stringify(ORG_JSON_LD) }}
              />
              <Script
                id="app-ld-json"
                type="application/ld+json"
                dangerouslySetInnerHTML={{ __html: JSON.stringify(APP_JSON_LD) }}
              />
              <Script
                id="faq-ld-json"
                type="application/ld+json"
                dangerouslySetInnerHTML={{ __html: JSON.stringify(FAQ_JSON_LD) }}
              />
            </AuthProvider>
          </SmoothScroll>
        </ThemeProvider>
      </body>
    </html>
  );
}
