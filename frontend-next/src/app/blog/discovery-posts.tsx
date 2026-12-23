import Link from "next/link";
import { PRO_OFFER, SOURCE_LIMITS } from "@/lib/product-facts";
import type { BlogPost } from "./data";

const issue = {
  date: "2026-12-23",
  readTime: "2 min",
  tag: "Comparison",
  author: { name: "RelatiV team", handle: "@relativclips" },
};

export const discoveryPosts: BlogPost[] = [
  {
    ...issue,
    slug: "relativ-vs-vizard",
    title: "RelatiV vs Vizard for a weekly podcast",
    dek: "Four hour-long interviews, ten clips each. Compare what each tool counts and how to judge the first cut.",
    cover: "/blog/relativ-vs-vizard.webp",
  },
  {
    ...issue,
    slug: "opus-clip-alternatives",
    title: "Four OpusClip alternatives for YouTube Shorts",
    dek: "Choose a tool for audience-guided highlights, transcript editing, speaker tracking or a short trial on a full episode.",
    cover: "/blog/opus-clip-alternatives.webp",
  },
];

function Disclosure() {
  return <footer className="mt-10 border-t border-border pt-6">
    The RelatiV team reviewed the linked product pages on December 23, 2026.
    The examples illustrate how to evaluate the tools. We haven’t measured comparative speed or clip quality.
    Check current plan terms before buying.
  </footer>;
}

export const discoveryBodies: Record<string, React.ReactNode> = {
  "relativ-vs-vizard": (
    <>
      <p><strong>Try RelatiV if you want to describe your listeners before selecting highlights. Try Vizard if you want to test an hour of footage on a free monthly allowance.</strong> Your editing schedule determines how quickly you use each allowance.</p>
      <h2>What does one hour cost in credits or clips?</h2>
      <p><a href="https://vizard.ai/pricing">Vizard Clipping</a> charges one credit per uploaded minute. Its free plan lists 60 credits per month, a 1 GB upload limit, 720p exports and three days of storage. One 60-minute upload uses the full monthly credit allowance. Download your examples before storage expires.</p>
      <p><Link href="/plans">RelatiV</Link> counts generated clips. You can keep two free exports without entering a card. For a full hour, Pro Studio costs {PRO_OFFER}. {SOURCE_LIMITS}</p>
      <h2>What happens over four weekly episodes?</h2>
      <ul>
        <li><strong>Vizard</strong> uses 240 clipping credits for four 60-minute uploads. Check the price of a plan that covers that input volume.</li>
        <li><strong>RelatiV</strong> uses 40 base clip allowances if you generate ten clips from each episode. Polishing all 40 costs another ten allowances. Each remake adds two allowances plus the clips it generates.</li>
      </ul>
      <p>Count the clips your editor actually approves. If you generate 40 and publish 16, divide the amount you spent by 16 to estimate your cash cost per published clip. Record unused allowance separately.</p>
      <h2>Which cut would a first-time listener understand?</h2>
      <p>Pick an exchange where the guest changes their mind. Give RelatiV a <Link href="/features/creator-taste">listener brief</Link> asking for the reason behind the change. In both tools, review the first five suggestions in order. Listen without the episode title. Can you tell what the guest believed before, what changed and why?</p>
      <p>Then check names, numbers and the crop when speakers switch. Time the corrections. A clip that needs a minute of cleanup may be a better choice than a polished one missing the question.</p>
      <p>See <Link href="/use-cases/podcasters">two cuts of the same interview</Link> or compare <Link href="/blog/opus-clip-alternatives">four OpusClip alternatives</Link>.</p>
      <Disclosure />
    </>
  ),
  "opus-clip-alternatives": (
    <>
      <p><strong>Choose RelatiV for audience-guided selection, Vizard for a free hour of input, 2short.ai for face tracking, or Descript for transcript editing.</strong> Start with the part of making a Short that takes you the longest.</p>
      <h2>1. RelatiV for finding the right story for a viewer</h2>
      <p>One founder interview can contain a pricing lesson and an engineering story. Use the <Link href="/features/creator-taste">creator taste examples</Link> to compare the two. Write down who will see the clip and what they should learn. The two free exports let you check the result. {SOURCE_LIMITS}</p>
      <h2>2. Vizard for testing a full interview</h2>
      <p><a href="https://vizard.ai/pricing">Vizard</a> offers 60 monthly credits on its free plan. One minute of clipping input uses one credit. The free upload limit is 1 GB. A single hour fills the credit allowance, so check the <Link href="/blog/relativ-vs-vizard">weekly podcast example</Link> if you have several episodes to process.</p>
      <h2>3. 2short.ai for keeping a speaker in frame</h2>
      <p><a href="https://2short.ai/">2short.ai</a> describes active-speaker facial tracking. Try a wide shot where the host interrupts the guest. Watch the moment of overlap on a phone and check whether the crop follows the right face or loses the reaction.</p>
      <h2>4. Descript for a cut you already know</h2>
      <p>When you know which sentence to remove, <a href="https://www.descript.com/">Descript’s transcript editor</a> lets you work directly with the words. Check the <Link href="/blog/relativ-vs-descript">podcast editing example</Link> before removing a pause or qualification that changes the meaning.</p>
      <h2>When should you keep OpusClip?</h2>
      <p>If the moment you want is a specific visual event, such as a game-winning shot, try <a href="https://www.opus.pro/clipanything">ClipAnything</a> with a description of the play. Compare the <Link href="/blog/relativ-vs-opusclip">stream highlight workflow</Link> before switching tools.</p>
      <p>Use the same source in your two finalists. Count how many of the first five cuts stand alone, then record the minutes spent correcting captions and framing. Compare the time per usable Short.</p>
      <Disclosure />
    </>
  ),
};
