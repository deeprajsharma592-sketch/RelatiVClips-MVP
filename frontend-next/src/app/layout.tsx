import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { Metadata } from "next";
import { PRODUCT_DESCRIPTION } from "@/lib/product-facts";
import { Geist, Geist_Mono, Inter, Fraunces } from "next/font/google";
import Header from "@/components/Header";
import Footer from "@/components/Footer";
import SmoothScroll from "@/components/SmoothScroll";
import ScrollReveal from "@/components/ScrollReveal";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthProvider } from "@/lib/AuthContext";
import "./globals.css";
import "./appearance.css";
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
  title: "RelatiV — AI Clips Shaped by Your Taste",
  description: PRODUCT_DESCRIPTION,
  metadataBase: new URL(PUBLIC_ORIGIN),
  openGraph: {
    locale: "en_US",
    siteName: "RelatiV",
    title: "RelatiV — AI Clips Shaped by Your Taste",
    description: PRODUCT_DESCRIPTION,
    images: [{ url: "/og-image.png", width: 1200, height: 630, alt: "RelatiV — personalized AI video clipping" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "RelatiV — AI Clips Shaped by Your Taste",
    description: PRODUCT_DESCRIPTION,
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
  manifest: "/site.webmanifest",
  icons: {
    icon: [
      { url: "/relativ-mark-192.png", sizes: "192x192", type: "image/png" },
      { url: "/relativ-favicon.svg", type: "image/svg+xml", sizes: "any" },
      { url: "/favicon-32.png", sizes: "32x32", type: "image/png" },
    ],
    shortcut: [{ url: "/favicon.ico" }],
    apple: [
      { url: "/apple-icon.png", sizes: "180x180", type: "image/png" },
    ],
  },
};

// Shared organization identity; page-specific schema belongs on its page.
// Injected into every page via the root layout. Helps Google / Bing
// build a knowledge graph entry for RelatiV.
const ORG_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "Organization",
  "@id": `${PUBLIC_ORIGIN}/#organization`,
  name: "RelatiV",
  alternateName: "RelatiVClips",
  legalName: "80 Galaxy Media",
  url: PUBLIC_ORIGIN,
  logo: {
    "@type": "ImageObject",
    url: `${PUBLIC_ORIGIN}/relativ-mark-192.png`,
    width: 192,
    height: 192,
  },
  image: `${PUBLIC_ORIGIN}/relativ-mark-192.png`,
  description: PRODUCT_DESCRIPTION,
  foundingDate: "2026",
  sameAs: [
    "https://x.com/relativclips",
    "https://github.com/deeprajsharma592-sketch/RelatiVClips-MVP",
  ],
  contactPoint: {
    "@type": "ContactPoint",
    contactType: "customer support",
    url: `${PUBLIC_ORIGIN}/contact`,
    availableLanguage: ["en"],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      data-appearance="glass-smoke"
      suppressHydrationWarning
      className={`${geist.variable} ${inter.variable} ${geistMono.variable} ${fraunces.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <script
          dangerouslySetInnerHTML={{ __html: `try{var r=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;if(!r&&'IntersectionObserver' in window){document.documentElement.classList.add('reveal-ready');}setTimeout(function(){if(!document.querySelector('[data-revealed=\"true\"]')){document.documentElement.classList.add('reveal-fallback');}},2800);}catch(e){}` }}
        />
        <ScrollReveal />
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:px-4 focus:py-2 focus:bg-fuchsia-500 focus:text-white focus:text-sm focus:rounded-md"
        >
          Skip to main content
        </a>
        <AuthProvider>
          <SmoothScroll>
            <ThemeProvider>
              <Header />
              <main id="main-content" className={`flex-1 relative z-[1] ${glass.palette}`}>{children}</main>
              <Footer />
              <script
                id="org-ld-json"
                type="application/ld+json"
                dangerouslySetInnerHTML={{ __html: JSON.stringify(ORG_JSON_LD) }}
              />
            </ThemeProvider>
          </SmoothScroll>
        </AuthProvider>
      </body>
    </html>
  );
}
