import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { USE_CASES, type UseCase } from "@/lib/useCases";

export default function RelatedUseCases({ current }: { current: UseCase }) {
  const related = USE_CASES.filter((item) => item.slug !== current.slug).slice(0, 3);

  return (
    <section
      aria-labelledby="related-use-cases-title"
      className="border-t border-[#141519]/10 bg-[#FAF8F3]"
    >
      <div className="mx-auto w-full max-w-[1180px] px-5 py-14 sm:px-8 sm:py-16">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
              More ways to clip
            </p>
            <h2
              id="related-use-cases-title"
              className="mt-3 font-display text-[clamp(1.7rem,2.8vw,2.4rem)] font-semibold tracking-[-0.04em] text-[#141519]"
            >
              One clipper. Every format.
            </h2>
          </div>
          <Link
            href="/use-cases"
            className="hidden shrink-0 items-center gap-1.5 text-xs font-semibold text-[#2546D8] hover:text-[#1D3AC7] sm:inline-flex"
          >
            All use cases
            <ArrowUpRight size={13} aria-hidden="true" />
          </Link>
        </div>

        <div className="mt-7 grid grid-cols-1 gap-4 sm:grid-cols-3">
          {related.map((item) => (
            <Link
              key={item.slug}
              href={`/use-cases/${item.slug}`}
              className="group rounded-2xl border border-[#141519]/10 bg-white p-5 transition hover:-translate-y-0.5 hover:border-[#2546D8]/30 hover:shadow-[0_12px_28px_rgba(20,21,25,0.07)]"
            >
              <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-[#8A919E]">
                {item.eyebrow}
              </p>
              <h3 className="mt-2 font-display text-lg font-semibold tracking-[-0.03em] text-[#141519] group-hover:text-[#2546D8]">
                {item.titleLead} {item.titleAccent}
              </h3>
              <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-[#666E7D]">
                {item.description}
              </p>
              <span className="mt-4 inline-flex items-center gap-1 text-[11px] font-semibold text-[#2546D8]">
                View use case
                <ArrowUpRight size={11} aria-hidden="true" />
              </span>
            </Link>
          ))}
        </div>

        <Link
          href="/use-cases"
          className="mt-6 inline-flex items-center gap-1.5 text-xs font-semibold text-[#2546D8] hover:text-[#1D3AC7] sm:hidden"
        >
          All use cases
          <ArrowUpRight size={13} aria-hidden="true" />
        </Link>
      </div>
    </section>
  );
}
