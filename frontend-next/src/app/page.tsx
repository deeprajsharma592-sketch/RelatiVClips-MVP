import type { Metadata } from "next";
import { PRODUCT_DESCRIPTION } from "@/lib/product-facts";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: { url: "/", title: "RelatiV — AI Clips Shaped by Your Taste", description: PRODUCT_DESCRIPTION },
};

import HomeChristmasReward from "@/components/pricing/ChristmasReward";
import HeroStudio from "@/components/HeroStudio";
import { CreativeNote } from "@/components/Handwriting";
import StudioShowcase from "@/components/StudioShowcase";
import HowItHelps from "@/components/HowItHelps";
import WhoCanUse from "@/components/WhoCanUse";
import HomeComparison from "@/components/HomeComparison";
import HomeFaq from "@/components/HomeFaq";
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
        "@id": "https://relativclips.com/#software", name: "RelatiV", alternateName: "RelatiVClips",
        url: "https://relativclips.com", applicationCategory: "MultimediaApplication", operatingSystem: "Web",
        description: PRODUCT_DESCRIPTION, publisher: { "@id": "https://relativclips.com/#organization" },
        featureList: ["Creator taste preferences", "Target-audience preferences", "AI clip selection", "Automated captions", "Vertical framing"],
      }).replace(/</g, "\\u003c") }} />
      <StickyInputBar />

      {/* ── HERO: Kinetic Long-Form In -> Short-Form Out (Client Spec) ── */}
      <HeroStudio />

      <HomeChristmasReward />

      <StudioShowcase />

      <CreativeNote />

      <RelatiVInAction />

      <FeatureSection />

      <HowItHelps />

      <WhoCanUse />

      <HomeComparison />

      <HomeFaq />

      {/* <StudioTower /> */}

    </div>
  );
}
