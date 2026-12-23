import type { Metadata } from "next";
import Link from "next/link";
import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import {
  BENCHMARK_CHECKS,
  BENCHMARK_METRICS,
  BENCHMARK_SOURCES,
  BENCHMARK_STATUS,
  BENCHMARK_TOOLS,
  BENCHMARK_UPDATED,
} from "@/lib/benchmark";

const title = "How we test AI video clippers — RelatiV benchmark";
const description =
  "The RelatiV AI video clipping benchmark compares the same ten recordings across five tools. Read the method, acceptance rule and publication rules before results are released.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/benchmark" },
  robots:
    BENCHMARK_STATUS === "published"
      ? undefined
      : { index: false, follow: true },
  openGraph: { title, description, url: `${PUBLIC_ORIGIN}/benchmark`, type: "article" },
  twitter: { card: "summary_large_image", title, description },
};

const statusLabel =
  BENCHMARK_STATUS === "published" ? "Results published" : "Pilot in progress · results not published";

export default function BenchmarkPage() {
  return (
    <article className="mx-auto max-w-5xl px-6 pb-24 pt-28 sm:px-10 sm:pt-36 text-zinc-900 dark:text-zinc-100">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            "@context": "https://schema.org",
            "@type": "TechArticle",
            headline: "How we test AI video clippers",
            description,
            datePublished: BENCHMARK_UPDATED,
            dateModified: BENCHMARK_UPDATED,
            author: { "@type": "Organization", name: "RelatiV", "@id": `${PUBLIC_ORIGIN}/#organization` },
            publisher: { "@id": `${PUBLIC_ORIGIN}/#organization` },
            mainEntityOfPage: `${PUBLIC_ORIGIN}/benchmark`,
            about: BENCHMARK_TOOLS.map((tool) => tool.name),
          }).replace(/</g, "\\u003c"),
        }}
      />

      <header className="max-w-3xl">
        <p className="font-mono text-xs uppercase tracking-[0.18em] text-zinc-500">
          Research protocol · updated {BENCHMARK_UPDATED}
        </p>
        <h1 className="mt-5 font-display text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">
          How we test AI video clippers
        </h1>
        <p className="mt-7 max-w-2xl text-lg leading-relaxed text-zinc-600 dark:text-zinc-300">
          This is the method for the RelatiV AI video clipping benchmark. It uses the same
          ten permissioned recordings across five tools and reports what a stranger can
          actually watch, not what a highlight reel suggests.
        </p>
        <p className="mt-4 inline-flex rounded-full border border-amber-300/70 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200">
          {statusLabel}
        </p>
      </header>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Why publish the method first?</h2>
        <p className="leading-8">
          A claim that one clipper produces better clips is hard to check. A published
          method, a fixed sample and a rule for what counts as usable give reviewers
          something specific to inspect. It also stops us from choosing a favourable
          definition after seeing the results.
        </p>
        <p className="leading-8">
          The pilot is not finished. We have not assigned all ten recordings or completed
          the paired reviews, so this page contains no comparative scores. Any results
          table published today would be invented. When the work is complete, the counts
          and limitations will appear here, including the tools that beat RelatiV.
        </p>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">What we compare</h2>
        <div className="mt-7 overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-zinc-300 dark:border-zinc-700">
                <th className="py-3 pr-4 font-medium">Tool</th>
                <th className="py-3 pr-4 font-medium">Plan tested</th>
                <th className="py-3 font-medium">Documented approach</th>
              </tr>
            </thead>
            <tbody>
              {BENCHMARK_TOOLS.map((tool) => (
                <tr key={tool.name} className="border-b border-zinc-200 align-top dark:border-zinc-800">
                  <td className="py-4 pr-4 font-medium">
                    {tool.url.startsWith("/") ? (
                      <Link className="underline underline-offset-4" href={tool.url}>
                        {tool.name}
                      </Link>
                    ) : (
                      <a className="underline underline-offset-4" href={tool.url} rel="noopener">
                        {tool.name}
                      </a>
                    )}
                  </td>
                  <td className="py-4 pr-4 text-zinc-600 dark:text-zinc-300">{tool.plan}</td>
                  <td className="py-4 text-zinc-600 dark:text-zinc-300">{tool.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-4 max-w-2xl text-sm leading-7 text-zinc-500">
          Plan terms change. The report will record the plan, price and version used on the
          test date, and link to each provider&apos;s primary pricing page.
        </p>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">The sample</h2>
        <p className="mt-4 max-w-2xl leading-8 text-zinc-600 dark:text-zinc-300">
          Ten permissioned recordings, chosen before testing: {BENCHMARK_SOURCES.solo} solo,
          {" "}{BENCHMARK_SOURCES.twoPerson} two-person and {BENCHMARK_SOURCES.panel} panel
          discussions. One common source duration is used across every tool, with the
          full-hour case reported separately.
        </p>
        <div className="mt-7 grid gap-4 sm:grid-cols-3">
          {[
            ["Solo", BENCHMARK_SOURCES.solo, "One speaker, one crop, complete-thought selection."],
            ["Two-person", BENCHMARK_SOURCES.twoPerson, "Speaker switches, reactions and overlap."],
            ["Panel", BENCHMARK_SOURCES.panel, "Multiple speakers and context retention."],
          ].map(([label, count, detail]) => (
            <div key={label} className="rounded-2xl border border-zinc-200 p-5 dark:border-zinc-800">
              <p className="font-mono text-3xl font-semibold">{count}</p>
              <p className="mt-1 font-medium">{label}</p>
              <p className="mt-2 text-sm leading-6 text-zinc-600 dark:text-zinc-300">{detail}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">What we measure</h2>
        <dl className="mt-7 divide-y divide-zinc-200 dark:divide-zinc-800">
          {BENCHMARK_METRICS.map(({ metric, definition }) => (
            <div key={metric} className="grid gap-2 py-5 sm:grid-cols-[13rem_1fr] sm:gap-8">
              <dt className="font-medium">{metric}</dt>
              <dd className="max-w-2xl leading-7 text-zinc-600 dark:text-zinc-300">{definition}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="mt-16 max-w-2xl">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">What counts as usable</h2>
        <p className="mt-4 leading-8">
          Two independent reviewers score anonymized copies on four binary checks. A third
          reviewer adjudicates a disagreement. A clip is usable only when all four checks
          pass with no repair.
        </p>
        <ol className="mt-6 space-y-3">
          {BENCHMARK_CHECKS.map(([name, rule], index) => (
            <li key={name} className="flex gap-4 rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
              <span className="font-mono text-sm text-zinc-500">0{index + 1}</span>
              <span>
                <strong className="block font-medium">{name}</strong>
                <span className="text-sm leading-6 text-zinc-600 dark:text-zinc-300">{rule}</span>
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">How the run is controlled</h2>
        <ul className="list-disc space-y-3 pl-5 leading-7 text-zinc-600 dark:text-zinc-300">
          <li>Take the first five suggestions in product order, not the best five after browsing.</li>
          <li>Record fewer than five outputs as <code className="rounded bg-zinc-100 px-1 py-0.5 text-sm dark:bg-zinc-800">MISSING</code>, never as zero or a dropped slot.</li>
          <li>Randomize anonymized outputs before review; keep the tool/rank key private.</li>
          <li>Use equivalent default settings. Document every manual intervention.</li>
          <li>Measure repair minutes per clip, including zero.</li>
          <li>Record the plan, price, version, language and test date beside every result.</li>
        </ul>
      </section>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Cost, not just quality</h2>
        <p className="leading-8">
          Cash spent is money that left the account during the pilot. Cost per usable clip
          divides that cash by the number of clips that passed without repair. Shared
          subscriptions and editor time are reported separately with their allocation rule.
          A tool that produces zero usable clips is reported with its cost and zero, not
          omitted.
        </p>
      </section>

      <section className="mt-16 max-w-2xl space-y-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">What we will publish</h2>
        <p className="leading-8">
          Every count, including missing outputs, pending reviews and reviewer
          disagreements. Every tool keeps its result even when it loses. The report will
          name RelatiV as the publisher and a participant, and it will distinguish this
          pilot from consumer-app behaviour. If RelatiV loses on a metric, the largest
          failure category becomes the next product ticket and the test is repeated on
          fresh footage.
        </p>
        <p className="leading-8 text-zinc-600 dark:text-zinc-300">
          It will not claim statistical significance from ten sources, a universal “best”
          tool, or that a result predicts views or retention.
        </p>
      </section>

      <section className="mt-16">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Current status</h2>
        <div className="mt-7 grid gap-4 sm:grid-cols-3">
          {[
            ["Protocol", "Ready", "Method, scoring sheet and report gate are implemented."],
            ["Recordings", "Not assigned", "Ten permissioned sources still need rights and review."],
            ["Results", "Not published", "No comparative score is claimed before the reviews exist."],
          ].map(([label, value, detail]) => (
            <div key={label} className="rounded-2xl border border-zinc-200 p-5 dark:border-zinc-800">
              <p className="font-mono text-xs uppercase tracking-wider text-zinc-500">{label}</p>
              <p className="mt-2 text-lg font-semibold">{value}</p>
              <p className="mt-2 text-sm leading-6 text-zinc-600 dark:text-zinc-300">{detail}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mt-16 max-w-2xl border-t border-zinc-200 pt-8 dark:border-zinc-800">
        <h2 className="text-2xl font-semibold tracking-tight">Follow the work</h2>
        <p className="mt-4 leading-8 text-zinc-600 dark:text-zinc-300">
          For the current plan-based comparisons, read{" "}
          <Link className="underline underline-offset-4" href="/blog/relativ-vs-vizard">
            RelatiV vs Vizard
          </Link>{" "}
          and{" "}
          <Link className="underline underline-offset-4" href="/blog/opus-clip-alternatives">
            four OpusClip alternatives
          </Link>
          . To ask about the pilot, request the scoring sheet or suggest a source recording,
          contact the team.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link href="/contact" className="btn-primary inline-flex items-center gap-2">
            Ask about the benchmark
          </Link>
          <Link href="/plans" className="btn-ghost inline-flex items-center gap-2">
            See RelatiV plans
          </Link>
        </div>
      </section>
    </article>
  );
}
