import type { ReactNode } from "react";
import Link from "next/link";

export default function LegalPage({
  title,
  updated,
  children,
}: {
  title: string;
  updated: string;
  children: ReactNode;
}) {
  return (
    <main className="min-h-screen bg-[#F6F3EC] text-[#141519]">
      <div className="mx-auto max-w-3xl px-5 py-16 sm:px-8 lg:py-24">
        <Link
          href="/"
          className="inline-flex items-center gap-2 text-xs font-medium text-[#4B5260] transition hover:text-[#2546D8]"
        >
          ← Back to RelatiV
        </Link>
        <p className="mt-10 font-mono text-[11px] uppercase tracking-[0.18em] text-[#2546D8]">
          Legal
        </p>
        <h1 className="mt-3 font-display text-4xl font-semibold tracking-[-0.04em] sm:text-5xl">
          {title}
        </h1>
        <p className="mt-3 text-xs text-[#666E7D]">Last updated: {updated}</p>
        <div className="mt-10 space-y-8 text-sm leading-7 text-[#4B5260] [&_a]:underline [&_a]:decoration-[#141519]/25 [&_a]:underline-offset-2 [&_a:hover]:text-[#2546D8] [&_h2]:font-display [&_h2]:text-xl [&_h2]:font-semibold [&_h2]:tracking-[-0.02em] [&_h2]:text-[#141519] [&_li]:ml-5 [&_li]:list-disc [&_p]:mt-3 [&_strong]:font-semibold [&_strong]:text-[#141519] [&_ul]:mt-3 [&_ul]:space-y-1.5">
          {children}
        </div>
      </div>
    </main>
  );
}
