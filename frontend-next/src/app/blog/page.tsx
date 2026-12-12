import type { Metadata } from "next";
import Link from "next/link";
import BlogListClient from "./BlogListClient";

export const metadata: Metadata = {
  title: "Blog — RelatiV",
  description:
    "Notes on the creator economy, taste-based AI, and what we're building at RelatiV.",
  alternates: { canonical: "/blog" },
  openGraph: {
    title: "RelatiV Blog",
    description:
      "Notes on the creator economy, taste-based AI, and what we're building at RelatiV.",
    url: "https://relativclips.com/blog",
  },
};

export default function BlogIndex() {
  return (
    <section className="relative pt-24 pb-24 px-4 md:px-6 bg-[#F6F3EC] min-h-screen text-[#141519]">
      <div className="max-w-4xl mx-auto space-y-12">
        {/* Header */}
        <div className="space-y-3">
          <span className="text-xs font-mono text-[#666E7D] uppercase tracking-widest">
            Editorial & Insights
          </span>
          <h1 className="font-display text-4xl sm:text-5xl font-bold tracking-tight text-[#141519]">
            RelatiV Blog
          </h1>
          <p className="text-sm sm:text-base text-[#4B5260] max-w-2xl leading-relaxed">
            Practical ideas on creative taste, audience understanding, and making AI-assisted content feel like your own.
          </p>
        </div>

        <Link href="/personalization" className="inline-block font-medium text-[#2546D8] hover:text-[#1D3AC7] underline underline-offset-4">Why personalization matters in AI content</Link>

        {/* Dynamic Blog List with Writer */}
        <BlogListClient />
      </div>
    </section>
  );
}
