import Link from "next/link";
import { ArrowRight, BarChart3, Check, CircleDollarSign, Layers } from "lucide-react";
import type { UseCase } from "@/lib/useCases";

interface UseCaseArticleProps {
  useCase: UseCase;
}

export default function UseCaseArticle({ useCase }: UseCaseArticleProps) {
  const { article } = useCase;
  const fitLabel = useCase.slug === "church" ? "churches" : useCase.navTitle.toLowerCase();

  return (
    <section
      id="why"
      aria-labelledby="use-case-why-title"
      className="scroll-mt-24 border-y border-[#141519]/10 bg-[#FAF8F3]"
    >
      <div className="mx-auto grid w-full max-w-[1180px] gap-10 px-5 py-16 sm:px-8 sm:py-20 lg:grid-cols-[minmax(0,0.72fr)_minmax(0,1.28fr)] lg:gap-16">
        <aside className="lg:sticky lg:top-24 lg:self-start">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
            {article.kicker}
          </p>
          <h2
            id="use-case-why-title"
            className="mt-3 font-display text-[clamp(2.1rem,3.6vw,3.4rem)] font-semibold leading-[1.01] tracking-[-0.045em] text-[#141519] text-balance"
          >
            Why RelatiV fits{" "}
            <span className="text-[#2546D8]">{fitLabel}</span>.
          </h2>
          <p className="mt-5 text-sm leading-relaxed text-[#4B5260]">
            {article.intro}
          </p>

          <div className="mt-7 rounded-2xl border border-[#141519]/10 bg-white p-5 shadow-[0_1px_2px_rgba(20,21,25,0.04)]">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#141519]">
              <CircleDollarSign size={15} className="text-[#B45309]" aria-hidden="true" />
              Pricing fit
            </div>
            <p className="mt-2 text-sm font-medium leading-snug text-[#141519]">
              {article.plan}
            </p>
            <p className="mt-2 text-xs leading-relaxed text-[#666E7D]">
              {article.planCopy}
            </p>
            <Link
              href="/plans"
              className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-[#2546D8] transition hover:text-[#1D3AC7]"
            >
              See plans
              <ArrowRight size={12} aria-hidden="true" />
            </Link>
          </div>
        </aside>

        <article className="min-w-0">
          <div className="space-y-7">
            {article.sections.map((section) => (
              <section key={section.heading}>
                <h3 className="font-display text-[clamp(1.35rem,2.1vw,1.8rem)] font-semibold tracking-[-0.035em] text-[#141519]">
                  {section.heading}
                </h3>
                <div className="mt-3 space-y-4 text-[15px] leading-[1.75] text-[#4B5260] sm:text-[16px]">
                  {section.paragraphs.map((paragraph) => (
                    <p key={paragraph}>{paragraph}</p>
                  ))}
                </div>
                {section.bullets && (
                  <ul className="mt-4 space-y-2.5">
                    {section.bullets.map((bullet) => (
                      <li key={bullet} className="flex items-start gap-2.5 text-sm text-[#323741]">
                        <span className="mt-0.5 grid size-4 shrink-0 place-items-center rounded-full bg-[#2546D8]/10 text-[#2546D8]">
                          <Check size={10} aria-hidden="true" />
                        </span>
                        {bullet}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>

          <div className="mt-9 grid grid-cols-1 gap-3 sm:grid-cols-3">
            {article.math.map((item) => (
              <div
                key={item.label}
                className="rounded-xl border border-[#141519]/10 bg-white px-4 py-4"
              >
                <div className="font-mono text-2xl font-semibold tracking-[-0.04em] text-[#2546D8]">
                  {item.value}
                </div>
                <div className="mt-1.5 text-[11px] leading-snug text-[#666E7D]">
                  {item.label}
                </div>
              </div>
            ))}
          </div>

          <div className="mt-8 flex flex-col gap-4 rounded-2xl bg-[#141519] p-5 text-[#FAF8F3] sm:flex-row sm:items-center sm:justify-between sm:p-6">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-lg bg-white/10 text-[#FFCC00]">
                <BarChart3 size={16} aria-hidden="true" />
              </span>
              <div>
                <p className="text-sm font-semibold">Want the volume math for your workflow?</p>
                <p className="mt-1 text-xs leading-relaxed text-[#FAF8F3]/65">
                  Start with two free clips, or compare the monthly allowances on the plans page.
                </p>
              </div>
            </div>
            <Link
              href="/signup"
              className="inline-flex min-h-10 shrink-0 items-center justify-center gap-1.5 rounded-full bg-[#FAF8F3] px-4 text-xs font-semibold text-[#141519] transition hover:bg-white"
            >
              Start free
              <ArrowRight size={12} aria-hidden="true" />
            </Link>
          </div>

          <div className="mt-6 flex items-center gap-2 text-[11px] text-[#8A919E]">
            <Layers size={12} aria-hidden="true" />
            Built for repeatable output, not one-off viral guesses.
          </div>
        </article>
      </div>
    </section>
  );
}
