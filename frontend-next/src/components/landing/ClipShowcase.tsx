import Image from "next/image";
import { Play } from "lucide-react";
import SectionMarker from "./SectionMarker";
import { CLIPS, CLIP_QUEUE, SOURCES } from "./content";

/**
 * 00:21 — The cut.
 * A source monitor on the left, a contact sheet of real cuts on the right.
 * Every card is a still, not a rounded SaaS tile: hairline frames, mono
 * timecodes, and a lift + play glyph on hover.
 */

// Deterministic waveform bars so server and client render the same heights.
const WAVEFORM = Array.from({ length: 64 }, (_, i) =>
  Math.round(5 + Math.abs(Math.sin(i * 0.83) * Math.sin(i * 0.29 + 1.1)) * 31),
);

const SELECTION_START = 24;
const SELECTION_END = 46;

export default function ClipShowcase() {
  const source = SOURCES[0];
  const featuredCount = CLIPS.filter((clip) => clip.featured).length;

  return (
    <section aria-labelledby="cut-heading" className="bg-[#F3EFE4] text-[#141519]">
      <div className="mx-auto max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32">
        {/* ── Header ─────────────────────────────────────────────── */}
        <header className="grid gap-8 lg:grid-cols-12 lg:items-end lg:gap-10">
          <div className="lg:col-span-7">
            <SectionMarker timecode="00:21" label="The cut" />
            <h2
              id="cut-heading"
              className="mt-6 font-display text-[clamp(2.5rem,5.2vw,4.4rem)] font-semibold leading-[0.96] tracking-[-0.04em]"
            >
              <span className="block">The feed</span>{" "}
              <span className="block">writes itself.</span>
            </h2>
          </div>

          <div className="lg:col-span-5 lg:pb-1">
            <p className="max-w-[42ch] text-[15px] leading-relaxed text-[#4B5260] sm:text-base">
              One long source goes in, a contact sheet comes out. Every moment is
              scored, trimmed, and framed before you ever open the editor.
            </p>
            <p className="mt-4 flex items-center gap-2 font-mono text-[11px] text-[#6B6F78]">
              <span
                aria-hidden="true"
                className="h-1 w-1 shrink-0 rounded-full bg-[#141519]/40"
              />
              {CLIPS.length} cuts from one upload · no timeline scrubbing
            </p>
          </div>
        </header>

        {/* ── Source monitor + clip contact sheet ───────────────── */}
        <div className="mt-12 grid grid-cols-1 gap-10 lg:mt-16 lg:grid-cols-12 lg:gap-8 xl:gap-10">
          <div className="flex min-w-0 flex-col lg:col-span-6">
            <figure>
              <div className="relative aspect-[16/11] overflow-hidden rounded-[24px] bg-[#E9E3D5] ring-1 ring-[#141519]/12 sm:aspect-[4/3]">
              <Image
                src={source.image}
                alt={`${source.title} — long-form source footage`}
                fill
                sizes="(min-width: 1024px) 40vw, 100vw"
                className="object-cover"
              />

              {/* Slate */}
              <div className="absolute inset-x-0 top-0 flex items-start justify-between gap-3 p-3 sm:p-4">
                <span className="inline-flex items-center gap-2 rounded-full bg-[#101114]/75 px-2.5 py-1 font-mono text-[10.5px] lowercase text-[#F3EFE4]/85 backdrop-blur-[2px]">
                  <span
                    aria-hidden="true"
                    className="h-1.5 w-1.5 rounded-full bg-[#FFCC00]"
                  />
                  source
                </span>
                <span className="rounded-full bg-[#101114]/60 px-2.5 py-1 font-mono text-[10.5px] tabular-nums text-[#F3EFE4]/75 backdrop-blur-[2px]">
                  01:24:00
                </span>
              </div>

              {/* Frame marks — reads like a monitor, not a hero image */}
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-3 rounded-[16px] ring-1 ring-inset ring-[#F3EFE4]/15 sm:inset-4"
              />
            </div>

            <figcaption className="mt-4">
              <p className="font-mono text-[11px] text-[#6B6F78]">
                source · {source.kind.toLowerCase()}
              </p>
              <div className="mt-1 flex items-baseline justify-between gap-4">
                <h3 className="font-display text-[19px] leading-tight tracking-[-0.02em]">
                  {source.title}
                </h3>
                <span className="shrink-0 font-mono text-[10.5px] text-[#6B6F78]">
                  16:9
                </span>
              </div>
              <p className="mt-1 text-[12.5px] text-[#4B5260]">{source.meta}</p>
            </figcaption>
            </figure>

            {/* Source waveform with the selection window */}
            <div className="mt-5 border-t border-[#141519]/12 pt-3">
              <div className="relative">
                <span
                  aria-hidden="true"
                  className="absolute inset-y-0 left-[37.5%] w-[34%] rounded-[3px] bg-[#2546D8]/8 ring-1 ring-inset ring-[#2546D8]/15"
                />
                <div
                  aria-hidden="true"
                  className="relative flex h-12 items-end gap-[2px]"
                >
                  {WAVEFORM.map((height, i) => {
                    const active = i >= SELECTION_START && i < SELECTION_END;
                    return (
                      <span
                        key={i}
                        style={{ height: `${height}px` }}
                        className={`min-w-0 flex-1 rounded-[1px] ${
                          active ? "bg-[#2546D8]" : "bg-[#141519]/20"
                        }`}
                      />
                    );
                  })}
                </div>
              </div>

              <div className="mt-2 flex items-center justify-between gap-3 font-mono text-[10.5px] text-[#6B6F78]">
                <span className="tabular-nums">00:00</span>
                <span className="inline-flex items-center gap-1.5 text-[#2546D8]">
                  <span
                    aria-hidden="true"
                    className="h-1 w-1 rounded-full bg-[#2546D8]"
                  />
                  8 moments kept
                </span>
                <span className="tabular-nums">01:24</span>
              </div>
            </div>

            <dl className="mt-5 border-t border-[#141519]/12 font-mono text-[10.5px]">
              <div className="flex items-baseline justify-between gap-4 py-2">
                <dt className="text-[#6B6F78]">format</dt>
                <dd className="text-[#4B5260]">long-form · 16:9</dd>
              </div>
              <div className="flex items-baseline justify-between gap-4 border-t border-[#141519]/8 py-2">
                <dt className="text-[#6B6F78]">output</dt>
                <dd className="text-[#4B5260]">
                  {CLIPS.length} vertical cuts · 00:41
                </dd>
              </div>
            </dl>

            {/* What the cut is listening for */}
            <div className="mt-6 border-t border-[#141519]/12 pt-4">
              <div className="flex items-baseline justify-between gap-4">
                <p className="font-mono text-[11px] text-[#6B6F78]">
                  the cut, in three beats
                </p>
                <span className="font-mono text-[10.5px] text-[#6B6F78]">
                  whole moments
                </span>
              </div>
              <ol className="mt-3 space-y-2.5">
                {[
                  ["Hook", "opens on the line"],
                  ["Turn", "changes the direction"],
                  ["Payoff", "lands the quote"],
                ].map(([beat, note], i) => (
                  <li
                    key={beat}
                    className="flex items-baseline gap-3 border-b border-[#141519]/8 pb-2.5 last:border-b-0 last:pb-0"
                  >
                    <span className="w-5 shrink-0 font-mono text-[10px] tabular-nums text-[#2546D8]">
                      0{i + 1}
                    </span>
                    <span className="text-[12.5px] font-medium text-[#141519]">
                      {beat}
                    </span>
                    <span className="ml-auto text-right text-[12px] text-[#4B5260]">
                      {note}
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          </div>

          <div className="min-w-0 lg:col-span-6">
            <div className="mb-3 flex items-center justify-between border-b border-[#141519]/12 pb-2.5">
              <span className="font-mono text-[11px] text-[#6B6F78]">
                contact sheet
              </span>
              <span className="font-mono text-[11px] tabular-nums text-[#6B6F78]">
                {String(CLIPS.length).padStart(2, "0")} frames ·{" "}
                {featuredCount} featured
              </span>
            </div>

            <div className="grid grid-cols-2 gap-x-3 gap-y-6 sm:gap-x-4 md:grid-cols-6 md:gap-x-4 md:gap-y-7">
              {CLIPS.map((clip) => (
                <article
                  key={clip.id}
                  className={`group min-w-0 ${
                    clip.featured
                      ? "col-span-2 md:col-span-3"
                      : "col-span-1 md:col-span-2"
                  }`}
                >
                  <div
                    className={`relative overflow-hidden rounded-[18px] bg-[#E9E3D5] ring-1 ring-[#141519]/12 transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] group-hover:-translate-y-1 group-hover:ring-[#141519]/25 group-hover:shadow-[0_18px_34px_-24px_rgba(20,21,25,0.6)] motion-reduce:transition-none ${
                      clip.featured ? "aspect-[4/5]" : "aspect-[3/4]"
                    }`}
                  >
                    <Image
                      src={clip.image}
                      alt={`${clip.title} — ${clip.platform} clip`}
                      fill
                      sizes={
                        clip.featured
                          ? "(min-width: 1024px) 28vw, 100vw"
                          : "(min-width: 1024px) 15vw, 50vw"
                      }
                      className="object-cover transition-transform duration-500 ease-[cubic-bezier(0.16,1,0.3,1)] group-hover:scale-[1.035] motion-reduce:transition-none"
                    />

                    <span className="absolute right-2 top-2 rounded-full bg-[#101114]/80 px-2 py-0.5 font-mono text-[10px] tabular-nums text-[#F3EFE4] backdrop-blur-[2px]">
                      {clip.duration}
                    </span>

                    <span
                      aria-hidden="true"
                      className="absolute bottom-2 left-2 inline-flex h-7 w-7 translate-y-0 items-center justify-center rounded-full bg-[#F3EFE4]/90 text-[#141519] opacity-100 shadow-sm transition-all duration-300 motion-reduce:transition-none md:translate-y-1 md:opacity-0 md:group-hover:translate-y-0 md:group-hover:opacity-100"
                    >
                      <Play className="h-3 w-3" fill="currentColor" strokeWidth={0} />
                    </span>
                  </div>

                  <div className="mt-2.5 flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3
                        className={`truncate font-sans font-medium leading-snug text-[#141519] ${
                          clip.featured ? "text-[14px]" : "text-[12.5px]"
                        }`}
                      >
                        {clip.title}
                      </h3>
                      <p className="mt-1 font-mono text-[10.5px] text-[#6B6F78]">
                        {clip.source} · {clip.platform}
                      </p>
                    </div>
                    {clip.featured ? (
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#FFCC00] ring-1 ring-[#141519]/25">
                        <span className="sr-only">Featured clip</span>
                      </span>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          </div>
        </div>

        {/* ── Render queue line ─────────────────────────────────── */}
        <div className="mt-10 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-y border-[#141519]/12 py-3 lg:mt-12">
          <p className="flex items-center gap-2.5 font-mono text-[11px] text-[#4B5260]">
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-600 ring-4 ring-emerald-600/10"
            />
            {CLIP_QUEUE}
          </p>
          <p className="font-mono text-[11px] text-[#6B6F78]">
            render queue · <span className="text-[#4B5260]">2 rendering</span>
          </p>
        </div>
      </div>
    </section>
  );
}
