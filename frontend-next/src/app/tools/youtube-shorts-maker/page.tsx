import { SOURCE_LIMITS } from "@/lib/product-facts";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import UseCaseHero from "@/components/use-cases/UseCaseHero";
import { clipVideoUrl, getDemoSource } from "@/lib/demo-clips";
import { publicPageMetadata } from "@/lib/page-metadata";

export const metadata = publicPageMetadata({
  title: "YouTube Shorts Maker | Turn Long Videos into Shorts with RelatiV",
  description: "Make captioned YouTube Shorts from a video link or upload. Choose your audience, review AI-selected moments and export vertical clips. Try two base clips free.",
  path: "/tools/youtube-shorts-maker",
});

const interview = getDemoSource("xGoQcOIONVs");
const example = interview?.clips.find((clip) => clip.id === "xGoQcOIONVs_1_600s");

export default function ShortsMakerPage() {
  return (
    <main className="min-h-screen bg-[#FAF8F3] text-[#141519]">
      <UseCaseHero
        openDraft
        eyebrow="RelatiV"
        titleLead="YouTube Shorts"
        titleAccent="maker"
        description="Turn a long video into captioned 9:16 Shorts. Tell RelatiV who you’re making them for, then review the moments it picks before you export."
        inputPlaceholder="Paste a YouTube video link"
        sourceNote="Use a video you own or have permission to edit. Review your settings in Studio before generating clips."
      />

      {example && interview && (
        <section aria-labelledby="example-title" className="mx-auto grid max-w-5xl items-center gap-8 border-y border-black/15 px-6 py-12 md:grid-cols-[2fr_3fr] md:gap-16">
          <video
            controls
            playsInline
            preload="none"
            poster={example.thumb}
            src={clipVideoUrl(example)}
            aria-label={example.title}
            className="mx-auto aspect-[9/16] w-full max-w-72 rounded-xl bg-black object-contain"
          />
          <div>
            <p className="font-mono text-sm tabular-nums text-[#2546D8]">
              {interview.durationLabel} interview → {example.durationLabel} Short
            </p>
            <h2 id="example-title" className="mt-4 text-4xl font-semibold tracking-tight sm:text-5xl">
              {example.title}
            </h2>
            <p className="mt-5 leading-7 text-[#4B5260]">
              Would you keep the question or start with the answer? Watch this cut, then listen
              to the original conversation at {example.startLabel}. Try to spot the first sentence
              that makes sense to someone joining the debate halfway through.
            </p>
            <div className="mt-6 flex flex-wrap gap-5 text-sm font-medium text-[#2546D8] underline underline-offset-4">
              <a href={example.sourceUrl + "?t=" + Math.floor(example.startS)} className="inline-flex items-center gap-1">
                Watch the original <ArrowUpRight size={16} aria-hidden="true" />
              </a>
              <Link href={`/demos/${interview.id}`}>See all {interview.clips.length} cuts</Link>
            </div>
          </div>
        </section>
      )}

      <section className="mx-auto max-w-3xl px-6 py-16 text-lg leading-8 [&_a]:text-[#2546D8] [&_a]:underline [&_a]:underline-offset-4">
        <h2 className="text-3xl font-semibold tracking-tight">How to make a Short from a long video</h2>
        <ol className="my-7 list-decimal space-y-4 pl-6 marker:font-mono marker:text-[#2546D8]">
          <li>Paste a link or upload a recording. For a long episode, select the section you want to work from.</li>
          <li>Describe your audience in your <Link href="/features/creator-taste">creator preferences</Link>. For example, ask for explanations a first-time listener can follow without the host’s introduction.</li>
          <li>Review the suggested cut. Check names and numbers in the captions and make sure the <Link href="/blog/vertical-video-framing-and-captions">vertical crop</Link> keeps the speaker in view.</li>
          <li>Download your Short or review and approve the individual upload to your connected YouTube channel.</li>
        </ol>
        <h2 className="mt-12 text-3xl font-semibold tracking-tight">How much of a video can I use?</h2>
        <p className="mt-4">{SOURCE_LIMITS} For longer recordings, trim the source to the exchange you want to clip. <Link href="/plans">Compare plans</Link>.</p>
        <h2 className="mt-12 text-3xl font-semibold tracking-tight">Can a 60-minute podcast become ten Shorts?</h2>
        <p className="mt-4">
          Ten is a useful target if the episode has ten distinct ideas. Start with one question per Short.
          Play each answer on its own. If the guest opens with “it depends,” keep the question so the viewer knows what they mean.
          Stop after the example that completes the answer. Some episodes will yield fewer than ten standalone clips.
        </p>
        <p className="mt-4"><Link href="/use-cases/podcasters">See podcast clips and a weekly editing budget</Link>.</p>
        <p className="mt-8"><Link href="/blog/podcast-to-youtube-shorts">Follow a podcast edit from transcript to Short</Link></p>
      </section>
    </main>
  );
}
