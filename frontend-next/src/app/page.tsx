import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { Metadata } from "next";
import { PRODUCT_DESCRIPTION } from "@/lib/product-facts";

const HOME_DESCRIPTION =
  "RelatiV turns long videos and podcasts into ready-to-post vertical clips with captions, taste-aware moment selection, and one-click exports.";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  description: HOME_DESCRIPTION,
  openGraph: {
    url: "/",
    title: "RelatiV — AI Clips Shaped by Your Taste",
    description: HOME_DESCRIPTION,
  },
  twitter: {
    card: "summary_large_image",
    title: "RelatiV — AI Clips Shaped by Your Taste",
    description: HOME_DESCRIPTION,
  },
};

import HeroStudio from "@/components/HeroStudio";
import { CreativeNote } from "@/components/Handwriting";
import StudioShowcase from "@/components/StudioShowcase";
import HowItHelps from "@/components/HowItHelps";
import WhoCanUse from "@/components/WhoCanUse";
import HomeComparison from "@/components/HomeComparison";
import HomeFaq from "@/components/HomeFaq";
import HomeYoutubeNote from "@/components/HomeYoutubeNote";
import FeatureSection from "@/components/FeatureSection";
import RelatiVInAction from "@/components/RelatiVInAction";
import StickyInputBar from "@/components/StickyInputBar";
// import StudioTower from "@/components/StudioTower";
import styles from "./homepage.module.css";

export default function HomePage() {
  return (
    <div className={`${styles.page} relative min-h-screen w-full overflow-x-clip text-[#141519] selection:bg-[#2546D8] selection:text-white`}>
      {/* ── Unobtrusive Floating Bottom Conversion Dock ── */}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({
        "@context": "https://schema.org", "@type": "SoftwareApplication",
        "@id": `${PUBLIC_ORIGIN}/#software`, name: "RelatiV", alternateName: "RelatiVClips",
        url: PUBLIC_ORIGIN, applicationCategory: "MultimediaApplication", operatingSystem: "Web",
        description: PRODUCT_DESCRIPTION, publisher: { "@id": `${PUBLIC_ORIGIN}/#organization` },
        featureList: ["Creator taste preferences", "Target-audience preferences", "AI clip selection", "Automated captions", "Vertical framing"],
      }).replace(/</g, "\\u003c") }} />
      <StickyInputBar />

      {/* ── HERO: Kinetic Long-Form In -> Short-Form Out (Client Spec) ── */}
      <HeroStudio />

      <StudioShowcase />

      <CreativeNote />

      <RelatiVInAction />

      <FeatureSection />

      <HowItHelps />

      <WhoCanUse />

      <HomeComparison />

      <HomeYoutubeNote />

      <HomeFaq />

      {/* <StudioTower /> */}

    </div>
  );
}
