import Link from "next/link";
import { ArrowUpRight, Plus } from "lucide-react";

import SectionMarker from "./SectionMarker";
import { FAQ_ITEMS } from "./content";

/**
 * 01:18 — End notes.
 *
 * Native <details> rows, numbered like a slate. No JS, no card stack: just
 * hairlines and one line of type per question.
 */

export default function FaqSection() {
  return (
    <section
      id="landing-faq"
      aria-labelledby="landing-faq-title"
      className="mx-auto w-full max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32"
    >
      <div className="grid gap-10 lg:grid-cols-[minmax(0,0.72fr)_minmax(0,1.28fr)] lg:gap-16 xl:gap-24">
        <div className="lg:sticky lg:top-28 lg:self-start">
          <SectionMarker timecode="01:18" label="End notes" />
          <h2
            id="landing-faq-title"
            className="mt-6 font-display text-[clamp(2.4rem,4.2vw,3.9rem)] font-semibold leading-[0.98] tracking-[-0.04em] text-[#141519]"
          >
            Common questions.
          </h2>
          <p className="mt-5 max-w-[320px] text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
            Everything else, in five answers. If you need a person, we’re one
            message away.
          </p>

          <Link
            href="/contact"
            className="group mt-6 inline-flex items-center gap-2 border-b border-[#141519]/30 pb-1 text-[13px] font-semibold text-[#141519] transition-colors hover:border-[#2546D8] hover:text-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#2546D8]"
          >
            Talk to us
            <ArrowUpRight
              aria-hidden="true"
              className="h-3.5 w-3.5 transition-transform duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transition-none"
            />
          </Link>
        </div>

        <div className="border-t border-[#141519]/[0.14]">
          {FAQ_ITEMS.map((item, index) => (
            <details
              key={item.question}
              className="group border-b border-[#141519]/[0.14]"
            >
              <summary className="flex cursor-pointer list-none items-start gap-4 rounded-[2px] py-5 transition-colors hover:text-[#2546D8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8] sm:gap-5 sm:py-6 [&::-webkit-details-marker]:hidden">
                <span className="mt-[2px] w-[50px] shrink-0 font-mono text-[10px] tabular-nums leading-none text-[#4B5260] sm:mt-[3px] sm:w-[58px] sm:text-[11px]">
                  {`01:18:0${index + 1}`}
                </span>
                <span className="min-w-0 flex-1 font-display text-[16px] font-medium leading-snug tracking-[-0.02em] sm:text-[18px]">
                  {item.question}
                </span>
                <Plus
                  aria-hidden="true"
                  className="mt-0.5 h-4 w-4 shrink-0 text-[#6B6F78] transition-transform duration-200 group-hover:text-[#2546D8] group-open:rotate-45 motion-reduce:transition-none"
                  strokeWidth={1.75}
                />
              </summary>
              <div className="pb-6 sm:pb-7">
                <p className="max-w-[640px] pr-1 text-[15px] leading-relaxed text-[#4B5260] sm:pl-[78px] sm:text-base">
                  {item.answer}
                </p>
              </div>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
