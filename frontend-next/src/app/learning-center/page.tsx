import { StudioPage, type StudioPageProps } from "@/components/dashboard/StudioPage";
import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "How to make your first clip — RelatiV",
  description: "Choose a section of a YouTube video, set up captions and framing, then review and publish your clips.",
  alternates: { canonical: "/learning-center" },
};

const steps = [
  ["Choose your source", "Paste a YouTube link into Studio and select Get clips."],
  ["Narrow down a YouTube video", "In Adjust range, drag the handles or type the start and end times. For example, select 12:00 to 18:30 to focus on six minutes and thirty seconds. Check the selected duration before generating."],
  ["Set the frame and captions", "Choose 9:16 for a vertical short or 16:9 for a landscape video. Pick a caption style and clip count."],
  ["Review the cut", "Play each clip from the beginning. Can a new viewer understand the first sentence? Check that names are spelled correctly, faces stay in frame and the last sentence finishes. Open the editor to make adjustments."],
  ["Save or share", "Open VOD Vault to find your clips and download the ones you want. To schedule a post, connect a channel in Social accounts, then choose a date in Calendar. Check the caption, visibility and time zone before scheduling."],
];

export default async function LearningCenter({ searchParams }: StudioPageProps) {
  const studio = (await searchParams).from === "dashboard";
  return (
    <StudioPage studio={studio}>
    <article className="mx-auto max-w-3xl px-6 pb-24 pt-32 text-[#141519]">
      {studio && <Link href="/dashboard" className="mb-10 inline-block text-sm text-neutral-300 hover:text-white">← Back to dashboard</Link>}
      <h1 className="font-display text-4xl font-semibold tracking-tight sm:text-5xl">Make your first clip</h1>
      <p className="mt-4 leading-7 text-[#4B5260]">Start with a recording you know well. A single answer, demonstration or story makes a good first clip.</p>
      <ol className="my-10 divide-y divide-black/10 border-y border-black/10">
        {steps.map(([title, body], index) => (
          <li key={title} className="flex gap-5 py-6">
            <span aria-hidden className="pt-1 text-sm font-medium tabular-nums text-[#2546D8]">0{index + 1}</span>
            <div>
              <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
              <p className="mt-2 leading-7 text-[#4B5260]">{body}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-6 text-sm font-medium">
        <Link href="/dashboard" className="rounded-lg bg-[#141519] px-5 py-3 text-white hover:bg-[#2546D8]">Open Studio</Link>
        <Link href={studio ? "/help-center?from=dashboard" : "/help-center"} className="underline underline-offset-4">Visit the help center</Link>
      </div>
    </article>
    </StudioPage>
  );
}
