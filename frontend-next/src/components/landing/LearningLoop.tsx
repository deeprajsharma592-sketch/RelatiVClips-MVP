import Image from "next/image";
import { Play } from "lucide-react";
import SectionMarker from "./SectionMarker";
import { LOOP_STEPS, MEDIA, SIGNALS } from "./content";

/**
 * 00:37 — The loop.
 * A dark editing bay: a restrained orbit around a per-creator taste model,
 * a hairline signal ledger, and a small monitor loop. No canvas — the orbit
 * is one SVG and four station cards. Motion is a slow orbit + one pulse,
 * both behind motion-safe so prefers-reduced-motion turns them off.
 */

const ORBIT_TICKS = Array.from({ length: 24 }, (_, i) => {
  const angle = (i * 15 * Math.PI) / 180;
  const isMajor = i % 6 === 0;
  const inner = isMajor ? 216 : 221;
  const outer = 226;
  return {
    x1: 280 + inner * Math.cos(angle),
    y1: 280 + inner * Math.sin(angle),
    x2: 280 + outer * Math.cos(angle),
    y2: 280 + outer * Math.sin(angle),
    isMajor,
  };
});

const ORBIT_STATIONS = [
  { position: "left-[23%] top-[23%]" },
  { position: "left-[77%] top-[23%]" },
  { position: "left-[77%] top-[77%]" },
  { position: "left-[23%] top-[77%]" },
] as const;

const topSignal = Math.max(...SIGNALS.map((signal) => signal.value));

export default function LearningLoop() {
  return (
    <section
      aria-labelledby="loop-heading"
      className="relative overflow-hidden bg-[#101114] text-[#F3EFE4]"
    >
      <div className="mx-auto max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32">
        {/* ── Header ─────────────────────────────────────────────── */}
        <header className="grid gap-8 border-b border-[#F3EFE4]/12 pb-10 lg:grid-cols-12 lg:items-end lg:gap-10 lg:pb-12">
          <div className="lg:col-span-8">
            <SectionMarker timecode="00:37" label="The loop" tone="dark" />
            <h2
              id="loop-heading"
              className="mt-6 max-w-[11ch] font-display text-[clamp(2.4rem,5vw,4.2rem)] font-semibold leading-[0.98] tracking-[-0.04em]"
            >
              RelatiV gets more like you with every cut.
            </h2>
          </div>

          <div className="lg:col-span-4">
            <p className="max-w-[40ch] text-[14.5px] leading-relaxed text-[#F3EFE4]/60">
              Every keep, skip, re-cut, and caption change becomes a signal. The
              next batch starts closer to your voice.
            </p>
            <p className="mt-4 font-mono text-[10.5px] text-[#F3EFE4]/55">
              see → cut → ship → learn
            </p>
          </div>
        </header>

        {/* ── Orbit + signal ledger ─────────────────────────────── */}
        <div className="mt-12 grid gap-12 lg:mt-16 lg:grid-cols-12 lg:gap-8 xl:gap-10">
          <div className="min-w-0 lg:col-span-7">
            <div
              role="img"
              aria-label="Diagram: See, Cut, Ship, and Learn orbit a per-creator taste model."
              className="relative mx-auto aspect-square w-full max-w-[560px]"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 560 560"
                className="absolute inset-0 h-full w-full"
                fill="none"
              >
                {/* Orbit rings */}
                <circle
                  cx="280"
                  cy="280"
                  r="214"
                  stroke="#F3EFE4"
                  strokeOpacity="0.18"
                  strokeDasharray="1 9"
                />
                <circle
                  cx="280"
                  cy="280"
                  r="160"
                  stroke="#F3EFE4"
                  strokeOpacity="0.1"
                  strokeDasharray="2 8"
                />
                <circle
                  cx="280"
                  cy="280"
                  r="118"
                  stroke="#F3EFE4"
                  strokeOpacity="0.06"
                />

                {/* Radial spokes to each station */}
                <g stroke="#F3EFE4" strokeOpacity="0.3" strokeDasharray="1 6">
                  <line x1="365" y1="195" x2="431" y2="129" />
                  <line x1="195" y1="195" x2="129" y2="129" />
                  <line x1="195" y1="365" x2="129" y2="431" />
                  <line x1="365" y1="365" x2="431" y2="431" />
                </g>

                {/* Axis ticks */}
                {ORBIT_TICKS.map((tick, i) => (
                  <line
                    key={i}
                    x1={tick.x1}
                    y1={tick.y1}
                    x2={tick.x2}
                    y2={tick.y2}
                    stroke="#F3EFE4"
                    strokeOpacity={tick.isMajor ? 0.28 : 0.14}
                  />
                ))}

                {/* Station marks where the spokes meet the orbit */}
                <g fill="#F3EFE4" fillOpacity="0.55">
                  <circle cx="129" cy="129" r="2" />
                  <circle cx="431" cy="129" r="2" />
                  <circle cx="431" cy="431" r="2" />
                  <circle cx="129" cy="431" r="2" />
                </g>
              </svg>

              {/* Slow orbit dots */}
              <div
                aria-hidden="true"
                style={{ animationDuration: "64s" }}
                className="pointer-events-none absolute inset-0 motion-safe:animate-spin"
              >
                <span className="absolute left-1/2 top-[11.8%] h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#FFCC00]" />
              </div>
              <div
                aria-hidden="true"
                style={{ animationDuration: "46s", animationDirection: "reverse" }}
                className="pointer-events-none absolute inset-0 motion-safe:animate-spin"
              >
                <span className="absolute left-1/2 top-[21.4%] h-1 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#DCE3FF]/70" />
              </div>

              {/* Station labels */}
              {ORBIT_STATIONS.map((station, i) => {
                const step = LOOP_STEPS[i];
                return (
                  <div
                    key={step.id}
                    className={`absolute z-10 w-[88px] -translate-x-1/2 -translate-y-1/2 border border-[#F3EFE4]/15 bg-[#101114] px-3 py-2 shadow-[0_0_0_7px_#101114] sm:w-[104px] lg:w-[112px] ${station.position}`}
                  >
                    <span className="font-mono text-[10px] tabular-nums text-[#FFCC00]/80">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <p className="mt-0.5 font-display text-[14px] leading-tight tracking-[-0.01em] text-[#F3EFE4] sm:text-[15px]">
                      {step.label}
                    </p>
                  </div>
                );
              })}

              {/* Taste model core */}
              <div className="absolute left-1/2 top-1/2 z-20 flex h-[128px] w-[128px] -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center rounded-full border border-[#F3EFE4]/20 bg-[#0C0D0F] text-center shadow-[0_0_0_9px_#101114,0_0_0_10px_rgba(243,239,228,0.08)] sm:h-[164px] sm:w-[164px] lg:h-[192px] lg:w-[192px]">
                <span className="font-mono text-[9.5px] text-[#F3EFE4]/55 sm:text-[10px]">
                  session 042
                </span>
                <p className="mt-1.5 font-display text-[15px] font-medium leading-none tracking-[-0.02em] sm:text-[17px]">
                  Taste model
                </p>
                <span
                  aria-hidden="true"
                  className="mt-2.5 h-px w-7 bg-[#FFCC00]/70"
                />
                <span className="mt-2 inline-flex items-center gap-1.5 font-mono text-[9px] text-[#F3EFE4]/55 sm:text-[9.5px]">
                  <span className="relative flex h-1 w-1">
                    <span
                      style={{ animationDuration: "3.2s" }}
                      className="absolute inset-0 rounded-full bg-[#FFCC00]/60 motion-safe:animate-ping"
                    />
                    <span className="relative h-1 w-1 rounded-full bg-[#FFCC00]" />
                  </span>
                  learning · v.2412
                </span>
              </div>
            </div>

            <div className="mx-auto mt-4 flex max-w-[560px] items-center justify-between gap-4 border-t border-[#F3EFE4]/12 pt-3 font-mono text-[10.5px] text-[#F3EFE4]/55">
              <span>one lap ≈ one batch</span>
              <span>4 signals in · 1 profile out</span>
            </div>
          </div>

          {/* Signal ledger + inset monitor */}
          <aside className="min-w-0 border-t border-[#F3EFE4]/12 pt-8 lg:col-span-5 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0 xl:pl-10">
            <div>
              <div className="flex items-baseline justify-between gap-4">
                <h3 className="font-sans text-[13px] font-medium text-[#F3EFE4]">
                  Example signal ledger
                </h3>
                <span className="font-mono text-[10.5px] text-[#F3EFE4]/55">
                  per cut
                </span>
              </div>

              <dl className="mt-6 space-y-5">
                {SIGNALS.map((signal) => (
                  <div key={signal.label}>
                    <div className="flex items-baseline justify-between gap-4">
                      <dt className="text-[13px] text-[#F3EFE4]/75">
                        {signal.label}
                      </dt>
                      <dd className="font-mono text-[12px] tabular-nums text-[#F3EFE4]">
                        {signal.value}
                      </dd>
                    </div>
                    <div
                      aria-hidden="true"
                      className="mt-2 h-[2px] w-full bg-[#F3EFE4]/10"
                    >
                      <div
                        style={{ width: `${signal.value}%` }}
                        className={`h-full ${
                          signal.value === topSignal
                            ? "bg-[#FFCC00]"
                            : "bg-[#F3EFE4]/70"
                        }`}
                      />
                    </div>
                    <p className="mt-1.5 font-mono text-[10.5px] text-[#F3EFE4]/55">
                      {signal.note}
                    </p>
                  </div>
                ))}
              </dl>

              <p className="mt-6 max-w-[36ch] font-mono text-[10.5px] leading-relaxed text-[#F3EFE4]/55">
                Illustrative scores. Yours starts empty and fills with every
                keep, skip, and re-cut.
              </p>
            </div>

            <figure className="mt-8">
              <div className="flex items-center justify-between gap-4 border-y border-[#F3EFE4]/12 py-2 font-mono text-[10.5px] text-[#F3EFE4]/55">
                <span className="inline-flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="h-1.5 w-1.5 rounded-full bg-[#FFCC00]"
                  />
                  learns.mp4
                </span>
                <span className="tabular-nums">00:05 · loop</span>
              </div>

              <div className="relative mt-3 aspect-[16/10] overflow-hidden rounded-[18px] border border-[#F3EFE4]/12 bg-[#0B0C0E]">
                <Image
                  src={MEDIA.learns.poster}
                  alt=""
                  fill
                  sizes="(min-width: 1024px) 34vw, 100vw"
                  className="hidden object-cover motion-reduce:block"
                />
                <video
                  src={MEDIA.learns.video}
                  poster={MEDIA.learns.poster}
                  autoPlay
                  muted
                  loop
                  playsInline
                  preload="auto"
                  aria-label="Short sample of the RelatiV taste model reviewing a cut"
                  className="h-full w-full object-cover motion-reduce:hidden"
                />
                <span className="pointer-events-none absolute inset-0 ring-1 ring-inset ring-[#F3EFE4]/10" />
                <span className="absolute bottom-2 left-2 inline-flex items-center gap-1.5 rounded-full bg-[#101114]/70 px-2 py-0.5 font-mono text-[10px] text-[#F3EFE4]/80 backdrop-blur-[2px]">
                  <Play
                    aria-hidden="true"
                    className="h-2.5 w-2.5"
                    fill="currentColor"
                    strokeWidth={0}
                  />
                  sample pass
                </span>
              </div>

              <figcaption className="mt-2.5 font-mono text-[10.5px] text-[#F3EFE4]/55">
                The model watching its own cut. Silent, five seconds.
              </figcaption>
            </figure>
          </aside>
        </div>

        {/* ── The four movements, annotated ─────────────────────── */}
        <ol className="mt-14 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:mt-20 lg:grid-cols-4">
          {LOOP_STEPS.map((step, i) => (
            <li key={step.id} className="border-t border-[#F3EFE4]/12 pt-4">
              <div className="flex items-baseline justify-between gap-4 font-mono text-[10.5px]">
                <span className="tabular-nums text-[#FFCC00]/70">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span className="text-[#F3EFE4]/55">{step.id}</span>
              </div>
              <h3 className="mt-2 font-display text-[15px] leading-snug tracking-[-0.01em] text-[#F3EFE4]">
                {step.title}
              </h3>
              <p className="mt-2 max-w-[30ch] text-[12px] leading-relaxed text-[#F3EFE4]/60">
                {step.body}
              </p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
