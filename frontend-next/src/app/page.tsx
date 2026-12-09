import type { Metadata } from "next";
import { PRODUCT_DESCRIPTION } from "@/lib/product-facts";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: { url: "/", title: "RelatiV — AI Clips Shaped by Your Taste", description: PRODUCT_DESCRIPTION },
};

import HeroStudio from "@/components/HeroStudio";
import TasteVideo from "@/components/TasteVideo";
import StickyInputBar from "@/components/StickyInputBar";
import SolutionsSection from "@/components/SolutionsSection";
import StudioTower from "@/components/StudioTower";
import styles from "./homepage.module.css";

export default function HomePage() {
  return (
    <div className={`${styles.page} relative min-h-screen w-full overflow-x-clip text-white selection:bg-amber-400 selection:text-black`}>
      <div className={styles.backdrop} aria-hidden="true">
        <div className={styles.backdropFrame}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={styles.backdropImage} src="/homepage-night-sky.png" alt="" fetchPriority="high" />
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={styles.starDetail} src="/homepage-night-sky-stars.svg" alt="" />
        </div>
      </div>

      {/* ── Unobtrusive Floating Bottom Conversion Dock ── */}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({
        "@context": "https://schema.org", "@type": "SoftwareApplication",
        "@id": "https://relativclips.com/#software", name: "RelatiV", alternateName: "RelatiVClips",
        url: "https://relativclips.com", applicationCategory: "MultimediaApplication", operatingSystem: "Web",
        description: PRODUCT_DESCRIPTION, publisher: { "@id": "https://relativclips.com/#organization" },
        featureList: ["Creator taste preferences", "Target-audience preferences", "AI clip selection", "Automated captions", "Vertical framing"],
      }).replace(/</g, "\\u003c") }} />
      <StickyInputBar />

      {/* ── HERO: Kinetic Long-Form In -> Short-Form Out (Client Spec) ── */}
      <HeroStudio />

      <TasteVideo />

      {/* ── SECTION: SOLUTIONS FOR EVERY CREATOR & TEAM ── */}
      <SolutionsSection />

      <StudioTower />

    </div>
  );
}
