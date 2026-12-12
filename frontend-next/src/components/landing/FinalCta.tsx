import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

import SectionMarker from "./SectionMarker";
import { CLIPS } from "./content";

export default function FinalCta() {
  return (
    <section
      aria-labelledby="landing-final-cta"
      className="mx-auto w-full max-w-[1280px] px-4 pb-16 pt-8 sm:px-6 lg:pb-24 lg:pt-12"
    >
      <div className="relative overflow-hidden rounded-[28px] bg-[#2546D8] px-6 py-12 text-[#F3EFE4] sm:px-10 sm:py-16 lg:px-16 lg:py-20">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-24 -top-24 h-[360px] w-[360px] rounded-full border border-white/15"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-32 left-1/3 h-[420px] w-[420px] rounded-full border border-white/10"
        />

        <div className="relative z-[1] max-w-[820px]">
          <SectionMarker timecode="01:30" label="Your turn" tone="dark" />
          <h2
            id="landing-final-cta"
            className="mt-6 max-w-[760px] font-display text-[clamp(2.5rem,5.6vw,5rem)] font-medium leading-[0.98] tracking-[-0.05em]"
          >
            Your next thirty clips are already in the footage.
          </h2>
          <p className="mt-6 max-w-[560px] text-[16px] leading-relaxed text-[#F3EFE4]/75">
            Bring one source. RelatiV finds the moments, shapes the cut, and keeps
            learning what feels like you.
          </p>

          <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
            <Link
              href="/signup"
              className="inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-[#F3EFE4] px-6 text-[14px] font-bold text-[#141519] transition-colors hover:bg-[#FFCC00] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F3EFE4]"
            >
              Start creating free
              <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              href="/plans"
              className="inline-flex min-h-12 items-center justify-center rounded-full border border-white/30 px-6 text-[14px] font-semibold text-[#F3EFE4] transition-colors hover:border-white/60 hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F3EFE4]"
            >
              Compare plans
            </Link>
            <span className="text-[12px] text-[#F3EFE4]/60">
              2 starter clips included
            </span>
          </div>
        </div>

        <div
          aria-hidden="true"
          className="pointer-events-none absolute bottom-[-46px] right-6 hidden items-end gap-3 lg:flex"
        >
          {CLIPS.slice(0, 3).map((clip, index) => (
            <div
              key={clip.id}
              className="relative h-[184px] w-[108px] overflow-hidden rounded-[14px] border border-white/20 shadow-[0_18px_40px_rgba(0,0,0,0.22)]"
              style={{ transform: `rotate(${index === 1 ? 0 : index === 0 ? -7 : 7}deg)` }}
            >
              <Image
                src={clip.image}
                alt=""
                fill
                sizes="108px"
                className="object-cover"
              />
              <span className="absolute bottom-2 left-2 rounded-full bg-[#141519]/75 px-2 py-0.5 font-mono text-[9px] text-[#F3EFE4]">
                {clip.duration}
              </span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
