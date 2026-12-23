import Link from "next/link";
import { clipVideoUrl, getDemoSource } from "@/lib/demo-clips";

const examples = [
  ["Founders", "Show what happened when the company changed its price. Keep the old and new prices in the cut.", "2_639s"],
  ["Engineers", "Find a technical decision driven by operating costs. Include the bill that triggered the change.", "1_328s"],
  ["Finance teams", "Keep the cost reduction target and how the team plans to reach it. Make clear which savings are projected.", "4_430s"],
];

export function BriefExamples() {
  const source = getDemoSource("tjfaAsbaayc");
  if (!source) return null;
  return (
    <section className="mt-12" aria-labelledby="brief-examples">
      <h2 id="brief-examples" className="text-2xl font-semibold">One interview, three audiences</h2>
      <p className="mt-3 leading-relaxed">
        Open a brief to watch a matching clip. These sample briefs illustrate existing cuts from
        {" "}<Link className="underline" href={`/demos/${source.id}`}>{source.shortTitle}</Link>.
        The clips were made before we wrote these examples.
      </p>
      <div className="mt-6 divide-y divide-zinc-500/25 border-y border-zinc-500/25">
        {examples.map(([audience, brief, suffix]) => {
          const clip = source.clips.find(item => item.id === `${source.id}_${suffix}`);
          if (!clip) return null;
          return (
            <details key={audience} className="py-5">
              <summary className="cursor-pointer font-semibold">
                {audience} <span className="ml-2 text-sm font-normal tabular-nums">{clip.startLabel} · {clip.title}</span>
              </summary>
              <div className="mt-5 grid items-center gap-6 sm:grid-cols-[12rem_1fr]">
                <video controls playsInline preload="none" poster={clip.thumb} src={clipVideoUrl(clip)}
                  aria-label={clip.title} className="mx-auto aspect-[9/16] w-full max-w-60 rounded-xl bg-black" />
                <div>
                  <p className="mb-2 text-sm font-semibold">Sample brief for {audience.toLowerCase()}</p>
                  <blockquote className="text-lg leading-relaxed">“{brief}”</blockquote>
                  <a className="mt-5 inline-block underline" href={`${source.url}?t=${Math.floor(clip.startS)}`}>Watch the original at {clip.startLabel}</a>
                </div>
              </div>
            </details>
          );
        })}
      </div>
    </section>
  );
}
