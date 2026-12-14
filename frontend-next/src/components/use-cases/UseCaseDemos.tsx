import Link from "next/link";
import { ArrowUpRight, Clapperboard, Play, Sparkles } from "lucide-react";
import type { UseCase } from "@/lib/useCases";
import { resolveUseCaseDemos, type UseCaseDemoView } from "@/lib/use-case-demos";
import UseCaseDemoGallery from "./UseCaseDemoGallery";

interface UseCaseDemosProps {
  useCase: UseCase;
}

function PlaceholderGrid({ demos }: { demos: UseCaseDemoView[] }) {
  return (
    <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-3">
      {demos.map((demo) => (
        <article
          key={demo.key}
          className="group overflow-hidden rounded-2xl border border-[#141519]/10 bg-white shadow-[0_1px_2px_rgba(20,21,25,0.04)] transition hover:-translate-y-0.5 hover:border-[#141519]/20 hover:shadow-[0_16px_36px_rgba(20,21,25,0.09)]"
        >
          <div
            className="relative aspect-video overflow-hidden"
            style={{ background: demo.gradient }}
          >
            <div
              aria-hidden="true"
              className="absolute inset-0 opacity-25 [background-image:linear-gradient(rgba(255,255,255,.16)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.12)_1px,transparent_1px)] [background-size:28px_28px]"
            />
            <div
              aria-hidden="true"
              className="absolute -right-10 -top-12 size-40 rounded-full border border-white/20 bg-white/10 blur-[1px]"
            />
            <span className="absolute left-3 top-3 rounded-full border border-white/25 bg-black/25 px-2.5 py-1 font-mono text-[9px] font-semibold uppercase tracking-[0.14em] text-white backdrop-blur-sm">
              {demo.tag}
            </span>
            <span className="absolute bottom-3 right-3 rounded bg-black/45 px-2 py-1 font-mono text-[9px] text-white/85 backdrop-blur-sm">
              Placeholder
            </span>
            <span
              aria-hidden="true"
              className="absolute inset-0 grid place-items-center opacity-80"
            >
              <span className="grid size-12 place-items-center rounded-full border border-white/30 bg-white/15 text-white backdrop-blur-md transition group-hover:scale-105">
                <Play size={16} className="ml-0.5 fill-current" />
              </span>
            </span>
          </div>

          <div className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="truncate text-sm font-semibold text-[#141519]">
                  {demo.title}
                </h3>
                <p className="mt-1 text-[11px] text-[#666E7D]">{demo.sourceTitle}</p>
              </div>
              <span className="shrink-0 rounded-full bg-[#F6F3EC] px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-[#666E7D]">
                Demo slot
              </span>
            </div>
            <div className="mt-4 flex items-center gap-1.5" aria-hidden="true">
              {[0, 1, 2].map((slot) => (
                <span
                  key={slot}
                  className="h-9 flex-1 rounded-md border border-[#141519]/[0.09]"
                  style={{
                    background: `linear-gradient(135deg, rgba(37,70,216,${0.12 + slot * 0.05}), rgba(109,40,217,${0.08 + slot * 0.04}))`,
                  }}
                />
              ))}
            </div>
            <div className="mt-3 flex items-center justify-between text-[11px]">
              <span className="inline-flex items-center gap-1 text-[#2546D8]">
                <Sparkles size={11} aria-hidden="true" />
                Demo layout
              </span>
              <span className="text-[#8A919E]">Video coming soon</span>
            </div>
          </div>
        </article>
      ))}
    </div>
  );
}

export default function UseCaseDemos({ useCase }: UseCaseDemosProps) {
  const demos = resolveUseCaseDemos(useCase.demos);
  const hasRealDemos = demos.some((demo) => !demo.isPlaceholder);

  return (
    <section
      id="demos"
      aria-labelledby="use-case-demos-title"
      className="mx-auto w-full max-w-[1180px] scroll-mt-24 px-5 pb-16 sm:px-8 sm:pb-20"
    >
      <div className="flex flex-col gap-4 border-t border-[#141519]/10 pt-10 sm:flex-row sm:items-end sm:justify-between">
        <div className="max-w-[680px]">
          <p className="flex items-center gap-2 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
            <Clapperboard size={13} aria-hidden="true" />
            Demo clips
          </p>
          <h2
            id="use-case-demos-title"
            className="mt-3 font-display text-[clamp(2rem,3.4vw,3.1rem)] font-semibold leading-[1.02] tracking-[-0.045em] text-[#141519]"
          >
            {useCase.demoTitle}
          </h2>
          <p className="mt-3 max-w-[580px] text-sm leading-relaxed text-[#4B5260]">
            {useCase.demoCopy}
          </p>
        </div>
        <Link
          href="/demos"
          className="inline-flex min-h-10 shrink-0 items-center gap-1.5 self-start rounded-full border border-[#141519]/15 bg-white px-4 text-xs font-semibold text-[#141519] transition hover:border-[#2546D8]/40 hover:text-[#2546D8] sm:self-auto"
        >
          Explore existing demos
          <ArrowUpRight size={13} aria-hidden="true" />
        </Link>
      </div>

      {hasRealDemos ? (
        <UseCaseDemoGallery demos={demos} />
      ) : (
        <PlaceholderGrid demos={demos} />
      )}
    </section>
  );
}
