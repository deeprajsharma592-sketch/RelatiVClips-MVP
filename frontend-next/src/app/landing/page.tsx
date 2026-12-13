import type { Metadata } from "next";

import HeroSection from "@/components/landing/HeroSection";
import SourceWall from "@/components/landing/SourceWall";
import ClipShowcase from "@/components/landing/ClipShowcase";
import LearningLoop from "@/components/landing/LearningLoop";
import ComparisonTable from "@/components/landing/ComparisonTable";
import VlmSection from "@/components/landing/VlmSection";
import FaqSection from "@/components/landing/FaqSection";
import FinalCta from "@/components/landing/FinalCta";

export const metadata: Metadata = {
  title: "RelatiV — Clips that feel like you",
  description:
    "Turn any footage into short-form clips shaped by your taste, your audience, and a vision-language model that watches the whole story.",
  alternates: { canonical: "/landing" },
  robots: { index: false, follow: false },
};

export default function LandingPreviewPage() {
  return (
    <div className="w-full overflow-x-clip bg-[#F3EFE4] text-[#141519] selection:bg-[#2546D8] selection:text-[#F3EFE4]">
      <HeroSection />
      <SourceWall />
      <ClipShowcase />
      <LearningLoop />
      <ComparisonTable />
      <VlmSection />
      <FaqSection />
      <FinalCta />
    </div>
  );
}
