import { STARTING_PRICE } from "@/lib/product-facts";
import Link from "next/link";
import { ArrowUpRight, ChevronDown } from "lucide-react";

type FaqItem = {
  q: string;
  a: string;
};

const FAQ_ITEMS: FaqItem[] = [
  {
    q: "What is RelatiV?",
    a: "RelatiV is an AI clip studio that turns long videos into short vertical clips shaped by your taste, your audience, and the way you edit. It learns from every keep, skip, re-cut, and caption change.",
  },
  {
    q: "Is there a free plan?",
    a: "Yes. New creators get 2 starter clips to test the full pipeline before choosing a plan.",
  },
  {
    q: "How much does RelatiV cost?",
    a: `Regular pricing starts at ${STARTING_PRICE}/month. See /plans for current offers and clip allowances.`,
  },
  {
    q: "How is RelatiV different from Opus Clip or Vizard?",
    a: "Opus Clip and Vizard are strong at transcript-led hook detection. RelatiV adds a per-creator taste model and a vision-language pass, so it can choose whole story arcs, keep the subject in frame, and improve with your feedback. The table above is the public-surface comparison.",
  },
  {
    q: "Does it really learn my taste?",
    a: "Yes. Every keep, skip, re-cut, caption change, and reorder is a signal. Your taste profile is per creator and is used on the next source.",
  },
  {
    q: "What can I feed it?",
    a: "YouTube links, podcasts, interviews, streams, and local video files. A 20-minute source is comfortably inside the starter limits; long sources and premium edits take longer.",
  },
  {
    q: "What do I get back?",
    a: "1080x1920 MP4 clips with captions, subject-safe framing, thumbnails, and optional motion-graphics edits. Review them in Studio or download them for Reels, Shorts, and TikTok.",
  },
  {
    q: "Do I own the clips?",
    a: "You own the output you create from footage you have the rights to use. RelatiV does not claim ownership of your source or your cuts.",
  },
  {
    q: "Does RelatiV post to my social accounts automatically?",
    a: "Not on YouTube. A YouTube upload happens only after you preview the clip, check the title, description and visibility, and press a confirm button that names the channel. That confirmation covers one clip, expires in ten minutes, and can be used once. For scheduled releases, YouTube makes your private upload public at the time you confirm. RelatiV does not comment or reply for you and offers no API, MCP server, or agent connector that gives another app access to your YouTube data. Instagram, TikTok, LinkedIn and Facebook posts follow the schedule you set.",
  },
  {
    q: "What YouTube data does RelatiV store, and how do I revoke access?",
    a: "We store the channel ID, handle, name and avatar, recent video metadata, the analytics you request, approved upload records, and encrypted OAuth tokens. You can disconnect the channel in RelatiV or revoke access at myaccount.google.com/permissions at any time. Our YouTube API Services page lists exactly what we keep and how to delete it.",
  },
];

const FAQ_SCHEMA = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: FAQ_ITEMS.map(({ q, a }) => ({
    "@type": "Question",
    name: q,
    acceptedAnswer: {
      "@type": "Answer",
      text: a,
    },
  })),
};

export default function HomeFaq() {
  return (
    <section
      id="faq"
      aria-labelledby="faq-title"
      className="relative w-full scroll-mt-24 bg-[#F3EFE4]"
    >
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(FAQ_SCHEMA).replace(/</g, "\\u003c"),
        }}
      />

      <div className="mx-auto w-full max-w-[1180px] px-5 pb-20 pt-16 sm:px-8 sm:pb-24 sm:pt-20 lg:pb-28 lg:pt-24">
        <div className="grid gap-10 border-t border-[#141519]/[0.12] pt-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:gap-20 lg:pt-14">
          <div className="lg:sticky lg:top-28 lg:self-start" data-reveal>
            <h2
              id="faq-title"
              className="max-w-[420px] font-display text-[clamp(2.4rem,4.6vw,4rem)] font-semibold leading-[0.98] tracking-[-0.045em] text-[#141519] text-balance"
            >
              Questions, answered plainly.
            </h2>
            <p className="mt-6 max-w-[360px] font-sans text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
              The short answer:{" "}
              <span className="font-medium text-[#141519]">
                RelatiV is the clipper that learns you.
              </span>
            </p>

            <div className="mt-8 border-t border-[#141519]/[0.12] pt-5">
              <p className="font-sans text-[13px] leading-relaxed text-[#4B5260]">
                Still have questions?{" "}
                <Link
                  href="/contact"
                  className="group inline-flex items-center gap-1 border-b border-[#141519]/30 pb-0.5 font-semibold text-[#141519] transition-colors hover:border-[#2546D8] hover:text-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#2546D8]"
                >
                  Talk to us.
                  <ArrowUpRight
                    aria-hidden="true"
                    size={12}
                    strokeWidth={2}
                    className="transition-transform duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transition-none"
                  />
                </Link>
              </p>
            </div>
          </div>

          <div className="border-t border-[#141519]/[0.15]" data-reveal-group>
            {FAQ_ITEMS.map(({ q, a }, index) => (
              <details
                key={q}
                data-reveal
                className="group border-b border-[#141519]/[0.15]"
              >
                <summary className="flex cursor-pointer list-none items-start gap-4 rounded-[2px] py-5 transition-colors hover:text-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] sm:py-6 [&::-webkit-details-marker]:hidden">
                  <span
                    aria-hidden="true"
                    className="mt-[6px] w-6 shrink-0 font-mono text-[10px] tabular-nums leading-none text-[#8A919E]"
                  >
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="min-w-0 flex-1 font-display text-[16px] font-medium leading-snug tracking-[-0.02em] sm:text-[18px]">
                    {q}
                  </span>
                  <span
                    aria-hidden="true"
                    className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full border border-[#141519]/15 text-[#666E7D] transition-transform duration-200 group-open:rotate-180 group-hover:border-[#2546D8] group-hover:text-[#2546D8] motion-reduce:transition-none"
                  >
                    <ChevronDown size={14} strokeWidth={1.75} />
                  </span>
                </summary>
                <div className="pb-6 sm:pb-7">
                  <p className="max-w-[640px] pr-1 font-sans text-[14.5px] leading-relaxed text-[#4B5260] sm:pl-10 sm:pr-8 sm:text-[15px]">
                    {a}
                  </p>
                </div>
              </details>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
