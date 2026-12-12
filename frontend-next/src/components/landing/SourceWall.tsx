import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Play } from "lucide-react";
import SectionMarker from "./SectionMarker";
import { SOURCES, type SourceCard } from "./content";

const focusRing =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2546D8] focus-visible:ring-offset-2 focus-visible:ring-offset-[#F3EFE4]";

function SourceEntry({ source, index }: { source: SourceCard; index: number }) {
  const isWide = index === 0;
  const duration = source.meta.split(" · ")[0] ?? source.meta;
  const imageSizes = isWide
    ? "(min-width: 1280px) 660px, (min-width: 1024px) 54vw, 100vw"
    : "(min-width: 1280px) 470px, (min-width: 1024px) 38vw, 100vw";

  return (
    <article className={isWide ? "lg:col-span-7" : "lg:col-span-5 lg:mt-28"}>
      <div className="relative">
        <div
          className={`relative overflow-hidden border border-[#141519]/12 bg-[#E9E3D5] ${
            isWide
              ? "aspect-[16/10] rounded-[24px] sm:aspect-[16/9]"
              : "aspect-[4/3] rounded-[22px]"
          }`}
        >
          <Image
            src={source.image}
            alt={`${source.title}, source frame`}
            fill
            sizes={imageSizes}
            className="object-cover"
          />
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#101114]/25 via-transparent to-transparent"
          />
          <span className="absolute right-3.5 top-3.5 rounded-full bg-[#F3EFE4]/90 px-2.5 py-1 font-mono text-[11px] tabular-nums text-[#141519] backdrop-blur-sm sm:right-4 sm:top-4">
            {duration}
          </span>
        </div>

        {/* The clips that came out of this source */}
        <div className="relative z-10 -mt-9 flex items-end gap-2 px-4 sm:-mt-11 sm:px-6">
          {source.clips.map((clip) => (
            <div
              key={clip}
              className="relative aspect-[9/16] w-[62px] shrink-0 overflow-hidden rounded-[10px] border-[3px] border-[#F3EFE4] bg-[#101114] shadow-[0_14px_30px_-12px_rgba(20,21,25,0.55)] sm:w-[76px] lg:w-[80px]"
            >
              <Image
                src={clip}
                alt=""
                fill
                sizes="(min-width: 1024px) 80px, (min-width: 640px) 76px, 62px"
                className="object-cover"
              />
              <span
                aria-hidden="true"
                className="absolute inset-0 bg-gradient-to-t from-[#101114]/65 via-transparent to-transparent"
              />
              <span
                aria-hidden="true"
                className="absolute bottom-1.5 left-1.5 grid h-4 w-4 place-items-center rounded-full bg-[#F3EFE4]/90 text-[#141519]"
              >
                <Play className="h-2 w-2 translate-x-px fill-current" />
              </span>
            </div>
          ))}
        </div>
      </div>

      <div className="mt-6 border-t border-[#141519]/14 pt-4">
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-[11px] tabular-nums text-[#2546D8]">
            {String(index + 1).padStart(2, "0")}
          </span>
          <span aria-hidden="true" className="h-px w-5 bg-[#141519]/20" />
          <span className="text-[12px] font-medium text-[#4B5260]">
            {source.kind}
          </span>
        </div>
        <h3 className="mt-2.5 font-display text-[1.5rem] font-semibold leading-none tracking-[-0.03em] text-[#141519] sm:text-[1.75rem]">
          {source.title}
        </h3>
        <p className="mt-2 font-mono text-[11px] leading-relaxed text-[#4B5260]">
          {source.meta} · {source.clips.length} clips
        </p>
      </div>
    </article>
  );
}

export default function SourceWall() {
  const totalClips = SOURCES.reduce(
    (total, source) => total + source.clips.length,
    0,
  );

  return (
    <section
      aria-labelledby="source-wall-title"
      className="bg-[#F3EFE4] text-[#141519]"
    >
      <div className="mx-auto w-full max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32">
        <div className="flex items-center justify-between gap-6">
          <SectionMarker timecode="00:08" label="The source" />
          <span className="hidden font-mono text-[11px] tabular-nums text-[#4B5260] sm:inline">
            {String(SOURCES.length).padStart(2, "0")} sources ·{" "}
            {String(totalClips).padStart(2, "0")} cuts
          </span>
        </div>

        <div className="mt-10 grid gap-8 lg:grid-cols-12 lg:items-end lg:gap-10">
          <h2
            id="source-wall-title"
            className="font-display text-[2.25rem] font-semibold leading-[1.01] tracking-[-0.04em] sm:text-[3.1rem] lg:col-span-7 lg:text-[3.7rem] xl:text-[4.15rem]"
          >
            <span className="block">One upload.</span>{" "}
            <span className="block">A month of moments.</span>
          </h2>

          <div className="lg:col-span-5 lg:border-l lg:border-[#141519]/14 lg:pl-8 xl:pl-10">
            <p className="max-w-[28rem] text-[15px] leading-7 text-[#4B5260]">
              Podcasts, interviews, streams. RelatiV reads the whole source and
              returns the moments that carry — framed for the feed, captioned,
              and ready to post.
            </p>
            <Link
              href="/process"
              className={`group mt-5 inline-flex items-center gap-1.5 border-b border-[#141519]/25 pb-1 text-[13px] font-medium text-[#141519] transition-colors duration-200 hover:border-[#2546D8] hover:text-[#2546D8] motion-reduce:transition-none ${focusRing}`}
            >
              See the full cut
              <ArrowUpRight
                aria-hidden="true"
                className="h-3.5 w-3.5 transition-transform duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transition-none"
              />
            </Link>
          </div>
        </div>

        <div className="mt-14 grid items-start gap-x-8 gap-y-16 lg:mt-20 lg:grid-cols-12 lg:gap-x-10">
          {SOURCES.map((source, index) => (
            <SourceEntry key={source.id} source={source} index={index} />
          ))}
        </div>
      </div>
    </section>
  );
}
