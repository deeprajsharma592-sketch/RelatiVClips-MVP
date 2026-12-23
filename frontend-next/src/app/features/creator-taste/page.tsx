import { BriefExamples } from "./BriefExamples";
import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "How RelatiV Personalizes Clips to Your Taste",
  description: "How creative preferences and intended-audience information guide RelatiV clip selection, and how they differ from measured post analytics.",
  alternates: { canonical: "/features/creator-taste" },
  openGraph: { title: "How RelatiV Personalizes Clips to Your Taste", description: "Creative preferences and audience context for personalized clip selection.", url: "/features/creator-taste" },
};

const sections = [
  { title: "What does a taste profile do?", text: "Your profile captures the creative preferences and target-audience information you provide. RelatiV can use this context when choosing moments from your footage. For example, an audience of beginners gives the selector different context from an audience familiar with your subject. Updating your preferences gives the selector a clearer brief." },
  { title: "Target audience and measured audience are different", text: "The target audience in your taste profile describes who you want to reach. It is information you supply, not a measurement of who watched your posts. Connected social analytics depend on the platform, account permissions and available data. An analytics dashboard alone does not mean every metric automatically changes future selections." },
  { title: "How does learning work?", text: "Your preferences give personalized selection context about what fits your channel. A new profile has less context than one with preferences filled in. This is not the same as training a new AI model for each creator. Automatic performance-based learning and measured demographic personalization are not promised here as generally available features." },
  { title: "Can personalization help me get more views?", text: "The goal is to find moments that fit your creative direction and resonate with your audience. Views also depend on the footage, topic, platform, timing and distribution. RelatiV does not guarantee more views or a particular retention rate." },
  { title: "Plan your output in clips", text: "Go includes up to 100 base clips per month, Pro Studio up to 300, and Max up to 1,000. Base clips include automated captions and vertical framing. Optional polish and remakes consume additional allowance; per-video source-length limits apply." },
];

export default function CreatorTastePage() {
  return (
    <article className="mx-auto w-full max-w-4xl px-6 py-16 sm:py-24 text-zinc-900 dark:text-zinc-100">
      <nav aria-label="Breadcrumb" className="mb-8 text-sm text-zinc-500"><Link href="/" className="underline">RelatiV</Link> / Creator taste</nav>
      <h1 className="text-4xl font-semibold tracking-tight sm:text-6xl">Clip selection shaped by your taste.</h1>
      <p className="mt-6 text-lg leading-relaxed text-zinc-600 dark:text-zinc-300">RelatiV is an AI video clipper that uses your creative preferences and intended audience to guide clip selection. Your taste profile gives the selector context about what fits your channel, with captions and vertical framing to prepare your clips for posting.</p>
      <BriefExamples />
      {sections.map(({ title, text }) => <section key={title} className="mt-12 space-y-4"><h2 className="text-2xl font-semibold">{title}</h2><p className="leading-relaxed">{text}</p></section>)}
      <p className="mt-8 leading-relaxed">Explore <Link href="/personalization" className="underline underline-offset-4">why personalization matters in AI content</Link>, with practical guides to defining your taste and learning from your audience.</p>
      <Link href="/plans" className="mt-8 inline-block font-medium underline underline-offset-4">See plans and how clip allowances work</Link>
      <p className="mt-12 border-t border-zinc-500/20 pt-6 text-sm text-zinc-500">By the RelatiV team · Updated December 23, 2026</p>
    </article>
  );
}
