import type { Metadata } from "next";
import Link from "next/link";
import { personalizationPosts } from "../blog/personalization-posts";

const title = "Why Personalization Matters in AI Content — RelatiV";
const description = "Your taste, voice and audience give AI-assisted content direction. Learn how personalized clip selection helps creators make work that fits their channel.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/personalization" },
  openGraph: { title, description, url: "/personalization" },
  twitter: { card: "summary_large_image", title, description },
};

const faqs = [
  { q: "What is personalization in AI video clipping?", a: "Personalization means using a creator’s preferences and audience context to guide editorial choices, such as which moments to select and how much context to preserve. It goes beyond applying the same visual template to every video." },
  { q: "How does RelatiV use personalization?", a: "RelatiV uses creative preferences and intended-audience information to guide personalized clip selection. Its taste profile provides context about the creator’s direction; automated captions and vertical framing help prepare the selected clips." },
  { q: "Does personalized content guarantee more views?", a: "No. Personalization aims to make content more relevant to a creator and audience. Views also depend on the source material, topic, platform, timing and distribution. Evaluate both editorial fit and observed performance." },
];

export default function PersonalizationPage() {
  return (
    <article className="mx-auto max-w-5xl px-6 pb-24 pt-28 sm:px-10 sm:pt-36 text-zinc-900 dark:text-zinc-100">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({
        "@context": "https://schema.org", "@type": "FAQPage",
        mainEntity: faqs.map(({ q, a }) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })),
      }).replace(/</g, "\\u003c") }} />
      <header className="max-w-3xl">
        <h1 className="font-display text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">AI can help make the clip. Your taste gives it a point of view.</h1>
        <p className="mt-7 max-w-2xl text-lg leading-relaxed text-zinc-600 dark:text-zinc-300">Personalization matters because the right clip depends on who you are, what you want to say, and who is watching. Your creative preferences give AI-assisted editing a direction, helping you choose moments that belong on your channel.</p>
      </header>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">The edit begins with a choice</h2>
        <p className="leading-8">Readable captions and a clean crop help a video travel. The choice of moment gives it meaning. A quiet admission, a useful demonstration, and an unexpected disagreement each ask something different of the viewer. Your audience and editorial judgment help decide which one deserves the opening.</p>
        <p className="leading-8">Our view at RelatiV is that a creator’s taste should shape that decision. Personalization gives the selection process context about the kind of work you want to publish, alongside the production tools that help you finish it.</p>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">The same footage can tell different stories</h2>
        <p className="mt-4 max-w-2xl leading-8 text-zinc-600 dark:text-zinc-300">Imagine a founder describing a failed launch. These illustrative editing briefs show how audience and taste can change the choice of clip.</p>
        <dl className="mt-8 space-y-7">
          {[
            ["For the beginner educator", "Choose the practical lesson", "Keep the explanation of how to test demand and the example that makes it usable. The viewer needs a first step."],
            ["For the expert interviewer", "Choose the difficult tradeoff", "Keep the disagreement about which evidence counts as validation. The viewer has the basics and wants the reasoning."],
            ["For the story-led creator", "Choose the turning point", "Keep the moment the founder realizes the launch has failed, with enough setup for the admission to land."],
          ].map(([audience, choice, detail]) => (
            <div key={audience} className="grid gap-3 border-l-2 border-zinc-300 pl-5 dark:border-zinc-700 sm:grid-cols-[13rem_1fr] sm:gap-8">
              <dt className="text-sm font-medium text-zinc-600 dark:text-zinc-400">{audience}</dt>
              <dd className="max-w-xl"><p className="text-xl font-medium">{choice}</p><p className="mt-2 leading-7 text-zinc-600 dark:text-zinc-300">{detail}</p></dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Give your creative direction somewhere to live</h2>
        <p className="leading-8">RelatiV’s taste profile captures creative preferences and your intended audience to guide personalized clip selection. Start with the information you can provide: who your content is for, the context they need, and the preferences supported in your profile.</p>
        <p className="leading-8">Your intended audience describes who you want to reach. Connected analytics, where available, describe observed performance. Reviewing those results can help you refine your creative brief; the presence of analytics alone does not mean every metric automatically changes future selections.</p>
        <Link href="/features/creator-taste" className="inline-block font-medium underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-4">Explore how creator taste works</Link>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Put personalization into practice</h2>
        <div className="mt-7 divide-y divide-zinc-200 dark:divide-zinc-800">
          {personalizationPosts.map((post) => <div key={post.slug} className="max-w-3xl py-6 first:pt-0"><h3 className="text-xl font-medium"><Link href={`/blog/${post.slug}`} className="underline decoration-zinc-400 underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-4">{post.title}</Link></h3><p className="mt-3 leading-7 text-zinc-600 dark:text-zinc-300">{post.dek}</p></div>)}
        </div>
      </section>

      <section className="mt-16 max-w-2xl">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Questions about personalization</h2>
        {faqs.map(({ q, a }) => <section key={q} className="mt-7"><h3 className="text-lg font-medium">{q}</h3><p className="mt-3 leading-8 text-zinc-600 dark:text-zinc-300">{a}</p></section>)}
      </section>
      <footer className="mt-16 max-w-2xl border-t border-zinc-200 pt-8 dark:border-zinc-800">
        <h2 className="text-2xl font-semibold">Build a publishing rhythm that fits you.</h2>
        <p className="mt-4 leading-8">Choose up to 100, 300 or 1,000 base clips per month. Optional polish and remakes use additional allowance, and source-length limits apply.</p>
        <Link href="/plans" className="mt-5 inline-block font-medium underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-4">Explore clip plans</Link>
      </footer>
    </article>
  );
}
