import { ArrowRight, Check, Minus } from "lucide-react";

import SectionMarker from "./SectionMarker";
import { COMPARISON_NOTE, COMPARISON_ROWS } from "./content";

/**
 * 00:52 — The scorecard.
 *
 * A bordered comparison table with a single soft-blue column, not a card per
 * column. Below lg the rows become compact labelled blocks so nothing scrolls
 * sideways on a phone.
 */

type MarkKind = "check" | "dash" | "arrow";

function markFor(value: string): MarkKind {
  if (value.startsWith("Limited") || value.startsWith("Per their")) {
    return "dash";
  }
  if (value.endsWith("-led")) {
    return "arrow";
  }
  return "check";
}

function ValueMark({
  value,
  emphasis = false,
}: {
  value: string;
  emphasis?: boolean;
}) {
  const kind = markFor(value);
  const className = `mt-[2px] h-3.5 w-3.5 shrink-0 ${
    emphasis ? "text-[#2546D8]" : "text-[#6B6F78]"
  }`;

  if (kind === "dash") {
    return <Minus aria-hidden="true" className={className} strokeWidth={2} />;
  }
  if (kind === "arrow") {
    return <ArrowRight aria-hidden="true" className={className} strokeWidth={2} />;
  }
  return <Check aria-hidden="true" className={className} strokeWidth={2.25} />;
}

export default function ComparisonTable() {
  return (
    <section
      id="landing-scorecard"
      aria-labelledby="landing-scorecard-title"
      className="mx-auto w-full max-w-[1280px] px-5 py-20 sm:px-8 lg:px-10 lg:py-32"
    >
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,0.4fr)] lg:items-end lg:gap-12">
        <div>
          <SectionMarker timecode="00:52" label="The scorecard" />
          <h2
            id="landing-scorecard-title"
            className="mt-6 font-display text-[clamp(2.4rem,5vw,4.35rem)] font-semibold leading-[0.97] tracking-[-0.04em] text-[#141519]"
          >
            <span className="block">Generic clippers cut.</span>
            <span className="block">RelatiV learns.</span>
          </h2>
        </div>

        <p className="max-w-[330px] text-[15px] leading-relaxed text-[#4B5260] sm:text-base lg:justify-self-end lg:pb-2">
          An honest read of the category, not a victory lap. Where a
          competitor’s detail isn’t public, the table says so.
        </p>
      </div>

      {/* Desktop table */}
      <div className="mt-10 hidden overflow-hidden rounded-[22px] border border-[#141519]/[0.14] lg:block">
        <table className="w-full table-fixed border-collapse">
          <caption className="sr-only">
            Feature comparison between RelatiV, Opus Clip, and Klap. Based on
            publicly available product information from December 2026.
          </caption>
          <colgroup>
            <col className="w-[30%]" />
            <col className="w-[24%] bg-[#DCE3FF]" />
            <col className="w-[23%]" />
            <col className="w-[23%]" />
          </colgroup>
          <thead>
            <tr>
              <th
                scope="col"
                className="border-b border-[#141519]/[0.14] px-5 py-4 text-left align-bottom font-sans text-[11px] font-medium text-[#4B5260] xl:px-6"
              >
                What changes
              </th>
              <th
                scope="col"
                className="border-x border-b border-x-[#2546D8]/15 border-b-[#141519]/[0.14] bg-[#DCE3FF] px-5 py-4 text-left align-bottom xl:px-6"
              >
                <span className="flex items-center gap-2 font-display text-[17px] font-semibold tracking-[-0.02em] text-[#2546D8]">
                  <span
                    aria-hidden="true"
                    className="h-1.5 w-1.5 shrink-0 rounded-[1px] bg-[#FFCC00]"
                  />
                  RelatiV
                </span>
              </th>
              <th
                scope="col"
                className="border-b border-[#141519]/[0.14] px-5 py-4 text-left align-bottom font-display text-[16px] font-medium tracking-[-0.02em] text-[#4B5260] xl:px-6"
              >
                Opus Clip
              </th>
              <th
                scope="col"
                className="border-b border-[#141519]/[0.14] px-5 py-4 text-left align-bottom font-display text-[16px] font-medium tracking-[-0.02em] text-[#4B5260] xl:px-6"
              >
                Klap
              </th>
            </tr>
          </thead>
          <tbody className="[&>tr:last-child>th]:border-b-0 [&>tr:last-child>td]:border-b-0">
            {COMPARISON_ROWS.map((row, index) => (
              <tr key={row.feature}>
                <th
                  scope="row"
                  className="border-b border-[#141519]/[0.14] px-5 py-5 text-left align-top xl:px-6"
                >
                  <span className="flex gap-3">
                    <span
                      aria-hidden="true"
                      className="mt-[3px] font-mono text-[10px] tabular-nums leading-none text-[#6B6F78]"
                    >
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className="font-sans text-[14px] font-medium leading-snug text-[#141519]">
                      {row.feature}
                    </span>
                  </span>
                </th>
                <td className="border-x border-b border-x-[#2546D8]/15 border-b-[#141519]/[0.14] bg-[#DCE3FF] px-5 py-5 align-top xl:px-6">
                  <span className="flex items-start gap-2 text-[13px] font-medium leading-snug text-[#141519] xl:text-[14px]">
                    <ValueMark value={row.relat} emphasis />
                    <span>{row.relat}</span>
                  </span>
                </td>
                <td className="border-b border-[#141519]/[0.14] px-5 py-5 align-top xl:px-6">
                  <span className="flex items-start gap-2 text-[13px] leading-snug text-[#4B5260] xl:text-[14px]">
                    <ValueMark value={row.opus} />
                    <span>{row.opus}</span>
                  </span>
                </td>
                <td className="border-b border-[#141519]/[0.14] px-5 py-5 align-top xl:px-6">
                  <span className="flex items-start gap-2 text-[13px] leading-snug text-[#4B5260] xl:text-[14px]">
                    <ValueMark value={row.klap} />
                    <span>{row.klap}</span>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Mobile stacked blocks */}
      <div className="mt-9 divide-y divide-[#141519]/[0.14] border-y border-[#141519]/[0.14] lg:hidden">
        {COMPARISON_ROWS.map((row, index) => (
          <div key={row.feature} className="py-5">
            <h3 className="flex items-baseline gap-3 text-[14px] font-medium leading-snug text-[#141519]">
              <span
                aria-hidden="true"
                className="font-mono text-[10px] tabular-nums leading-none text-[#6B6F78]"
              >
                {String(index + 1).padStart(2, "0")}
              </span>
              <span>{row.feature}</span>
            </h3>

            <dl className="mt-3 space-y-1.5">
              <div className="flex items-start gap-3 rounded-[6px] bg-[#DCE3FF] px-3 py-2">
                <dt className="w-[62px] shrink-0 font-mono text-[10px] leading-5 text-[#1D3AC7]">
                  RelatiV
                </dt>
                <dd className="flex min-w-0 items-start gap-1.5 text-[13px] font-medium leading-5 text-[#141519]">
                  <ValueMark value={row.relat} emphasis />
                  <span>{row.relat}</span>
                </dd>
              </div>
              <div className="flex items-start gap-3 px-3 py-1.5">
                <dt className="w-[62px] shrink-0 font-mono text-[10px] leading-5 text-[#4B5260]">
                  Opus Clip
                </dt>
                <dd className="flex min-w-0 items-start gap-1.5 text-[13px] leading-5 text-[#4B5260]">
                  <ValueMark value={row.opus} />
                  <span>{row.opus}</span>
                </dd>
              </div>
              <div className="flex items-start gap-3 px-3 py-1.5">
                <dt className="w-[62px] shrink-0 font-mono text-[10px] leading-5 text-[#4B5260]">
                  Klap
                </dt>
                <dd className="flex min-w-0 items-start gap-1.5 text-[13px] leading-5 text-[#4B5260]">
                  <ValueMark value={row.klap} />
                  <span>{row.klap}</span>
                </dd>
              </div>
            </dl>
          </div>
        ))}
      </div>

      <div className="mt-5 flex max-w-[760px] items-start gap-3">
        <span
          aria-hidden="true"
          className="mt-[1px] shrink-0 font-mono text-[10px] leading-[1.7] text-[#2546D8]"
        >
          n.01
        </span>
        <p className="text-[12px] leading-relaxed text-[#4B5260]">
          {COMPARISON_NOTE}
        </p>
      </div>
    </section>
  );
}
