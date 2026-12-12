import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  BrainCircuit,
  Captions,
  Check,
  CircleDollarSign,
  Crop,
  Eye,
  Flame,
  Gift,
  Link2,
  Lock,
  Minus,
  Route,
  ScanSearch,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import { MONTHLY_USD_PRICES } from "@/lib/product-facts";

type ComparisonRow = {
  feature: string;
  icon: LucideIcon;
  relat: string;
  opus: string;
  vizard: string;
};

const RELATIV_STARTING_PRICE = `From ${MONTHLY_USD_PRICES.creator_go}/mo`;

const ROWS: ComparisonRow[] = [
  {
    feature: "Free to start",
    icon: Gift,
    relat: "2 starter clips",
    opus: "60 min/mo, watermarked",
    vizard: "60 credits/mo",
  },
  {
    feature: "YouTube link input",
    icon: Link2,
    relat: "Yes",
    opus: "Yes",
    vizard: "Yes",
  },
  {
    feature: "AI clip detection",
    icon: ScanSearch,
    relat: "Yes",
    opus: "Yes",
    vizard: "Yes",
  },
  {
    feature: "Auto captions",
    icon: Captions,
    relat: "Yes",
    opus: "Yes",
    vizard: "Yes",
  },
  {
    feature: "Subject-safe vertical framing",
    icon: Crop,
    relat: "Yes",
    opus: "Yes",
    vizard: "Yes",
  },
  {
    feature: "Viral / hook score",
    icon: Flame,
    relat: "Taste + hook score",
    opus: "Viral score",
    vizard: "Not public",
  },
  {
    feature: "Learns your taste over time",
    icon: BrainCircuit,
    relat: "Per creator + audience",
    opus: "Limited",
    vizard: "Limited",
  },
  {
    feature: "Vision-language shot understanding",
    icon: Eye,
    relat: "Yes",
    opus: "Transcript-led",
    vizard: "Transcript-led",
  },
  {
    feature: "Story-arc selection",
    icon: Route,
    relat: "Hook -> turn -> payoff",
    opus: "Hook-led",
    vizard: "Hook-led",
  },
  {
    feature: "Watermark-free on paid",
    icon: BadgeCheck,
    relat: "Yes",
    opus: "Yes",
    vizard: "Yes",
  },
  {
    feature: "Starting price (annual)",
    icon: CircleDollarSign,
    relat: RELATIV_STARTING_PRICE,
    opus: "Check current pricing",
    vizard: "Check current pricing",
  },
  {
    feature: "Where your data lives",
    icon: Lock,
    relat: "Your workspace",
    opus: "Per their policy",
    vizard: "Per their policy",
  },
];

const FOOTNOTE =
  "Based on public product information and pricing observed in December 2026. Competitor features and pricing change; verify current details on their sites.";

function ValueIcon({ value, primary }: { value: string; primary: boolean }) {
  const className = `mt-[1px] shrink-0 ${
    primary ? "text-[#FFCC00]" : "text-[#858C9A]"
  }`;

  if (value === "Yes")
    return <Check aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value === "Limited" || value === "Not public")
    return <Minus aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.endsWith("-led"))
    return <ArrowRight aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.startsWith("Check current"))
    return <ArrowUpRight aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.startsWith("From $"))
    return <CircleDollarSign aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.includes("Taste") || value.includes("creator"))
    return <Sparkles aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.includes("Viral"))
    return <Flame aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.includes("->"))
    return <Route aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.includes("workspace") || value.includes("policy"))
    return <Lock aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  if (value.includes("starter clips") || value.includes("credits"))
    return <Gift aria-hidden="true" size={14} strokeWidth={2} className={className} />;
  return null;
}

function CellValue({
  value,
  primary = false,
}: {
  value: string;
  primary?: boolean;
}) {
  return (
    <span
      className={`flex items-start gap-2 text-[13px] leading-[1.4] sm:text-[13.5px] ${
        primary
          ? "font-medium text-[#F6F3EC]"
          : "font-normal text-[#D5D1C7]"
      }`}
    >
      <ValueIcon value={value} primary={primary} />
      <span>{value}</span>
    </span>
  );
}

export default function HomeComparison() {
  return (
    <section
      id="compare"
      aria-labelledby="compare-title"
      className="relative mx-auto w-full max-w-[1180px] scroll-mt-24 px-5 pb-16 pt-14 sm:px-8 sm:pt-20 lg:pb-24 lg:pt-24"
    >
      <div className="flex flex-col gap-8 lg:flex-row lg:items-end lg:justify-between lg:gap-12">
        <div className="max-w-[830px]">
          <p className="flex items-center gap-3 font-mono text-[10px] font-medium uppercase tracking-[0.18em] text-[#2546D8]">
            <span aria-hidden="true" className="h-px w-8 bg-[#2546D8]" />
            Comparison / 01
          </p>
          <h2
            id="compare-title"
            className="mt-5 font-display text-[clamp(2.45rem,5vw,4.35rem)] font-semibold leading-[0.98] tracking-[-0.045em] text-[#141519] text-balance"
          >
            A taste model,{" "}
            <span className="text-[#2546D8]">not a highlight reel.</span>
          </h2>
          <p className="mt-6 max-w-[700px] font-sans text-[15px] leading-relaxed text-[#4B5260] sm:text-[17px]">
            The honest read: RelatiV is the clipper that learns your taste. The
            others are built to find a hook.
          </p>
        </div>

        <div className="hidden shrink-0 flex-col items-end gap-1.5 pb-1 font-mono text-[10px] uppercase tracking-[0.14em] text-[#8A919E] lg:flex">
          <span>12 rows · 3 tools</span>
          <span aria-hidden="true" className="h-px w-14 bg-[#141519]/15" />
          <span>December 2026</span>
        </div>
      </div>

      <div className="mt-10 overflow-hidden rounded-[22px] border border-[#141519] bg-[#101114] text-[#F6F3EC] shadow-[0_36px_90px_-42px_rgba(20,21,25,0.62)] sm:mt-12">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-5 py-4 sm:px-7">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#F6F3EC]/55">
            Feature comparison · 12 rows
          </span>
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#F6F3EC]/60">
            <span className="hidden lg:inline">Public product surface · </span>December 2026
          </span>
        </div>

        <div className="divide-y divide-white/15 lg:hidden" aria-describedby="compare-note">
          {ROWS.map(({ feature, icon: Icon, relat, opus, vizard }) => (
            <div key={feature} className="px-4 py-4 sm:px-7">
              <h3 className="mb-3 flex items-center gap-2 text-[15px] font-semibold leading-snug">
                <Icon aria-hidden="true" size={17} className="shrink-0 text-[#FFCC00]" />
                {feature}
              </h3>
              <dl className="text-[13px] leading-snug [overflow-wrap:anywhere]">
                {[["RelatiV", relat], ["Opus Clip", opus], ["Vizard", vizard]].map(([tool, value]) => (
                  <div
                    key={tool}
                    className="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)] items-center gap-2 rounded-lg px-3 py-2 text-[#D5D1C7] first:bg-[#1B2C66] first:font-medium first:text-white"
                  >
                    <dt>{tool}</dt>
                    <dd className="text-right">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>

        <div className="hidden lg:block">
          <table
            aria-describedby="compare-note"
            className="w-full table-fixed border-collapse text-left"
          >
            <caption className="sr-only">
              Feature comparison between RelatiV, Opus Clip and Vizard, based
              on public product information and pricing observed in December
              2026.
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
                  className="border-b border-white/10 px-5 py-5 align-bottom font-sans text-[10px] font-medium uppercase tracking-[0.16em] text-[#F6F3EC]/45 sm:px-7"
                >
                  Feature
                </th>
                <th
                  scope="col"
                  className="relative border-x border-b border-x-[#3D55B4] border-b-white/10 bg-[#1B2C66] px-5 py-5 align-bottom"
                >
                  <span
                    aria-hidden="true"
                    className="absolute inset-x-0 top-0 h-[3px] bg-[#FFCC00]"
                  />
                  <span className="flex items-center gap-2 font-display text-[18px] font-semibold tracking-[-0.02em] text-[#F6F3EC]">
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-[1px] bg-[#FFCC00]"
                    />
                    RelatiV
                  </span>
                  <span className="mt-1 block font-sans text-[10px] uppercase tracking-[0.14em] text-[#B8C6FF]">
                    Per-creator model
                  </span>
                </th>
                <th
                  scope="col"
                  className="border-b border-white/10 px-5 py-5 align-bottom font-display text-[17px] font-medium tracking-[-0.02em] text-[#F6F3EC]/85"
                >
                  Opus Clip
                </th>
                <th
                  scope="col"
                  className="border-b border-white/10 px-5 py-5 align-bottom font-display text-[17px] font-medium tracking-[-0.02em] text-[#F6F3EC]/85"
                >
                  Vizard
                </th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map(({ feature, icon: Icon, relat, opus, vizard }) => (
                <tr key={feature} className="group">
                  <th
                    scope="row"
                    className="border-b border-white/10 px-5 py-[18px] align-middle transition-colors group-hover:bg-white/[0.025] sm:px-7 sm:py-5"
                  >
                    <span className="flex items-center gap-3">
                      <span
                        aria-hidden="true"
                        className="grid h-7 w-7 shrink-0 place-items-center rounded-[6px] border border-white/10 bg-white/[0.04] text-[#FFCC00]"
                      >
                        <Icon size={14} strokeWidth={1.75} />
                      </span>
                      <span className="font-sans text-[13px] font-medium leading-snug text-[#F6F3EC]/90 sm:text-[14px]">
                        {feature}
                      </span>
                    </span>
                  </th>
                  <td className="border-x border-b border-x-[#3D55B4] border-b-white/10 bg-[#1B2C66] px-5 py-[18px] align-middle transition-colors group-hover:bg-[#203273] sm:py-5">
                    <CellValue value={relat} primary />
                  </td>
                  <td className="border-b border-white/10 px-5 py-[18px] align-middle transition-colors group-hover:bg-white/[0.025] sm:py-5">
                    <CellValue value={opus} />
                  </td>
                  <td className="border-b border-white/10 px-5 py-[18px] align-middle transition-colors group-hover:bg-white/[0.025] sm:py-5">
                    <CellValue value={vizard} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="mt-5 flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between sm:gap-10">
        <div className="flex max-w-[760px] items-start gap-3">
          <span
            aria-hidden="true"
            className="mt-[1px] shrink-0 font-mono text-[10px] leading-[1.7] text-[#2546D8]"
          >
            n.01
          </span>
          <p
            id="compare-note"
            className="font-sans text-[12px] leading-relaxed text-[#4B5260]"
          >
            {FOOTNOTE}
          </p>
        </div>
        <Link
          href="/signup"
          className="group inline-flex shrink-0 items-center justify-center gap-2 self-start rounded-full bg-[#2546D8] px-5 py-3 font-sans text-[13px] font-semibold text-white transition-colors hover:bg-[#1D3AC7] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#2546D8] sm:self-auto"
        >
          Start with 2 free clips
          <ArrowRight
            aria-hidden="true"
            size={14}
            strokeWidth={2}
            className="transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transition-none"
          />
        </Link>
      </div>
    </section>
  );
}
