import Link from "next/link";
import { ArrowLeftRight, ArrowRight, ArrowUpRight, Check, Minus } from "lucide-react";
import type { UseCase } from "@/lib/useCases";

function CellValue({ value, primary = false }: { value: string; primary?: boolean }) {
  const isYes = value === "Yes";
  const isCheckCurrent = value.toLowerCase().startsWith("check current");
  const isLimited = value === "Limited";

  return (
    <span
      className={`flex items-start gap-2 text-[12.5px] leading-[1.45] sm:text-[13px] ${
        primary ? "font-medium text-[#F6F3EC]" : "font-normal text-[#D5D1C7]"
      }`}
    >
      {isYes && (
        <Check
          size={13}
          strokeWidth={2.5}
          className={`mt-0.5 shrink-0 ${primary ? "text-[#FFCC00]" : "text-[#8A919E]"}`}
          aria-hidden="true"
        />
      )}
      {isLimited && (
        <Minus
          size={13}
          strokeWidth={2}
          className="mt-0.5 shrink-0 text-[#8A919E]"
          aria-hidden="true"
        />
      )}
      {isCheckCurrent && (
        <ArrowUpRight
          size={12}
          strokeWidth={2}
          className="mt-0.5 shrink-0 text-[#8A919E]"
          aria-hidden="true"
        />
      )}
      <span>{value}</span>
    </span>
  );
}

export default function UseCaseComparison({ useCase }: { useCase: UseCase }) {
  return (
    <section
      id="compare"
      aria-labelledby="use-case-compare-title"
      className="mx-auto w-full max-w-[1180px] scroll-mt-24 px-5 pb-16 pt-14 sm:px-8 sm:pb-20 sm:pt-20"
    >
      <div className="max-w-[780px]">
        <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[#2546D8]">
          Comparison
        </p>
        <h2
          id="use-case-compare-title"
          className="mt-3 font-display text-[clamp(2.1rem,4vw,3.7rem)] font-semibold leading-[0.98] tracking-[-0.045em] text-[#141519] text-balance"
        >
          {useCase.comparison.title}
        </h2>
        <p className="mt-4 max-w-[680px] text-sm leading-relaxed text-[#4B5260] sm:text-[15px]">
          {useCase.comparison.intro}
        </p>
      </div>

      <div className="mt-8 overflow-hidden rounded-[22px] border border-[#141519] bg-[#101114] text-[#F6F3EC] shadow-[0_28px_70px_-42px_rgba(20,21,25,0.55)] sm:mt-10">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-5 py-3.5 sm:px-7">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#F6F3EC]/55">
            Use-case comparison · public product surface
          </span>
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#F6F3EC]/55">
            December 2026
          </span>
        </div>

        <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5 text-[11px] text-[#B8C6FF] sm:hidden">
          <ArrowLeftRight size={14} aria-hidden="true" />
          Swipe sideways to compare tools
        </div>
        <div className="overflow-x-auto overscroll-x-contain">
          <table className="w-full min-w-[720px] table-fixed border-collapse text-left">
            <caption className="sr-only">
              Feature comparison between RelatiV, Opus Clip and Vizard for{" "}
              {useCase.navTitle.toLowerCase()}.
            </caption>
            <colgroup>
              <col className="w-[28%]" />
              <col className="w-[24%]" />
              <col className="w-[24%]" />
              <col className="w-[24%]" />
            </colgroup>
            <thead>
              <tr>
                <th
                  scope="col"
                  className="border-b border-white/10 px-5 py-4 align-bottom font-sans text-[10px] font-medium uppercase tracking-[0.16em] text-[#F6F3EC]/45 max-lg:sticky max-lg:left-0 max-lg:z-10 max-lg:bg-[#101114] sm:px-7"
                >
                  Feature
                </th>
                <th
                  scope="col"
                  className="relative border-x border-b border-x-[#3D55B4] border-b-white/10 bg-[#1B2C66] px-5 py-4 align-bottom"
                >
                  <span aria-hidden="true" className="absolute inset-x-0 top-0 h-[3px] bg-[#FFCC00]" />
                  <span className="flex items-center gap-2 font-display text-[17px] font-semibold tracking-[-0.02em] text-[#F6F3EC]">
                    <span aria-hidden="true" className="size-1.5 shrink-0 rounded-[1px] bg-[#FFCC00]" />
                    RelatiV
                  </span>
                  <span className="mt-1 block font-sans text-[9px] uppercase tracking-[0.13em] text-[#B8C6FF]">
                    Taste-led
                  </span>
                </th>
                <th
                  scope="col"
                  className="border-b border-white/10 px-5 py-4 align-bottom font-display text-[16px] font-medium tracking-[-0.02em] text-[#F6F3EC]/85"
                >
                  Opus Clip
                </th>
                <th
                  scope="col"
                  className="border-b border-white/10 px-5 py-4 align-bottom font-display text-[16px] font-medium tracking-[-0.02em] text-[#F6F3EC]/85"
                >
                  Vizard
                </th>
              </tr>
            </thead>
            <tbody>
              {useCase.comparison.rows.map((row) => (
                <tr key={row.feature} className="group">
                  <th
                    scope="row"
                    className="border-b border-white/10 px-5 py-4 align-middle transition-colors group-hover:bg-white/[0.025] max-lg:sticky max-lg:left-0 max-lg:z-10 max-lg:bg-[#101114] max-lg:shadow-[1px_0_0_rgba(255,255,255,0.08)] sm:px-7"
                  >
                    <span className="font-sans text-[12.5px] font-medium leading-snug text-[#F6F3EC]/90 sm:text-[13.5px]">
                      {row.feature}
                    </span>
                  </th>
                  <td className="border-x border-b border-x-[#3D55B4] border-b-white/10 bg-[#1B2C66] px-5 py-4 align-middle transition-colors group-hover:bg-[#203273]">
                    <CellValue value={row.relat} primary />
                  </td>
                  <td className="border-b border-white/10 px-5 py-4 align-middle transition-colors group-hover:bg-white/[0.025]">
                    <CellValue value={row.opus} />
                  </td>
                  <td className="border-b border-white/10 px-5 py-4 align-middle transition-colors group-hover:bg-white/[0.025]">
                    <CellValue value={row.vizard} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="mt-5 flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <p className="max-w-[760px] text-[12px] leading-relaxed text-[#4B5260]">
          Based on public product information and pricing observed in December 2026.
          Competitor features and pricing change; verify current details on their sites.
        </p>
        <Link
          href="/signup"
          className="group inline-flex shrink-0 items-center justify-center gap-2 self-start rounded-full bg-[#2546D8] px-5 py-2.5 text-[12px] font-semibold text-white transition-colors hover:bg-[#1D3AC7]"
        >
          Start with 2 free clips
          <ArrowRight
            size={13}
            aria-hidden="true"
            className="transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
          />
        </Link>
      </div>
    </section>
  );
}
