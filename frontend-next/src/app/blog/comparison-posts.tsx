import Link from "next/link";
import type { BlogPost } from "./data";

const publication = {
  date: "2026-12-17",
  readTime: "2 min",
  tag: "Comparison",
  author: { name: "RelatiV team", handle: "@relativclips" },
};

export const comparisonPosts: BlogPost[] = [
  {
    ...publication,
    slug: "relativ-vs-opusclip",
    title: "RelatiV vs OpusClip for stream highlights",
    dek: "Should you prompt for a specific play or let your audience brief guide the cut? Compare two ways to find highlights in a long stream.",
    cover: "/blog/relativ-vs-opusclip.webp",
  },
  {
    ...publication,
    slug: "relativ-vs-descript",
    title: "RelatiV vs Descript for podcast clips",
    dek: "Compare transcript editing and AI clip selection with a podcast example where cutting six seconds changes the meaning of the guest’s answer.",
    cover: "/blog/relativ-vs-descript.webp",
  },
  {
    ...publication,
    slug: "relativ-vs-capcut",
    title: "RelatiV vs CapCut for YouTube Shorts",
    dek: "Both tools can turn long videos into vertical clips. Use a product demo to compare highlight selection, cropping, captions and final edits.",
    cover: "/blog/relativ-vs-capcut.webp",
  },
];

function FurtherReading({ current }: { current: string }) {
  return (
    <footer className="mt-10 border-t border-border pt-6">
      <p><strong>How we compared these tools.</strong> The RelatiV team reviewed the product documentation linked above on December 17, 2026. The examples are illustrative. We didn’t benchmark processing speed, views or retention. Features can vary by plan.</p>
      <nav aria-label="More clipping tool comparisons">
        <strong>Compare another workflow</strong>
        <ul>{comparisonPosts.filter(post => post.slug !== current).map(post => (
          <li key={post.slug}><Link href={`/blog/${post.slug}`}>{post.title}</Link></li>
        ))}</ul>
      </nav>
    </footer>
  );
}

export const comparisonBodies: Record<string, React.ReactNode> = {
  "relativ-vs-opusclip": (
    <>
      <p><strong>Choose OpusClip if you can describe the exact event you want to find. Choose RelatiV if you know who the clip is for and want help deciding which moment to show them.</strong> Those are different starting points, even when both editors are looking at the same stream.</p>
      <h2>How do OpusClip and RelatiV find highlights?</h2>
      <p>OpusClip’s <a href="https://www.opus.pro/clipanything">ClipAnything</a> accepts a written prompt and uses visual, audio and sentiment cues. That makes it worth trying when the important action happens without commentary. A player might make the winning move in silence and start shouting five seconds later.</p>
      <p>RelatiV’s <Link href="/features/creator-taste">creator taste profile</Link> lets you describe your intended audience and creative preferences. That gives the selector context for deciding which moments fit your channel. You supply the audience description yourself. It doesn’t come from measuring who watched your last stream.</p>
      <h2>One comeback, three possible openings</h2>
      <p>Imagine a ranked match. At 18:04 the streamer says, “I’ve got one shot left.” At 18:16 they make the shot. At 18:19 a teammate who had given up starts laughing.</p>
      <ul>
        <li><strong>For a highlight reel,</strong> try the ClipAnything prompt “Find the last shot that wins the round and keep the teammate’s reaction.” Check that the reticle and score survive the vertical crop.</li>
        <li><strong>For a new audience,</strong> give RelatiV a brief aimed at casual viewers who like close calls. Look for a cut that starts with “one shot left.” That line explains the stakes without a lesson in the game’s rules.</li>
        <li><strong>For regular viewers,</strong> the teammate’s change of heart may be the story. Keep the earlier prediction that the round was lost, or the laugh has no setup.</li>
      </ul>
      <h2>Which is a better fit for a long VOD?</h2>
      <p>Check input limits before buying. A three-hour broadcast exceeds RelatiV’s current 90-minute Max selection limit. For a YouTube VOD, narrow the selection to a match or chapter first. Compare <Link href="/plans">RelatiV’s source limits</Link> with <a href="https://www.opus.pro/pricing">OpusClip’s plan allowances</a> for the footage you actually process.</p>
      <p>For a fair trial, use the same match in both tools. Count how many picks preserve the decisive action, explain why it matters and end after the reaction. A clip that misses the shot needs a recut even if its first line is excellent.</p>
      <p>See the <Link href="/use-cases/livestreamers">stream clipping workflow</Link> or <Link href="/blog/build-a-creative-taste-brief">write your first audience brief</Link>.</p>
      <FurtherReading current="relativ-vs-opusclip" />
    </>
  ),
  "relativ-vs-descript": (
    <>
      <p><strong>Descript is a strong fit when you’re still editing the conversation. RelatiV is a good fit when the episode is ready and you need to choose which answers will stand on their own as Shorts.</strong> Both products offer AI-assisted clip selection.</p>
      <h2>What changes when you edit the transcript?</h2>
      <p><a href="https://www.descript.com/">Descript’s text-based editor</a> lets you edit a recording through its transcript. Its <a href="https://www.descript.com/clips">Create Clips feature</a> also suggests moments and lets you adjust the layout, captions and aspect ratio. If you already produce the full episode there, try that workflow before moving a second copy of the recording.</p>
      <p>RelatiV starts with the long video and a <Link href="/features/creator-taste">brief about your audience and editing preferences</Link>. It selects moments and prepares vertical framing and captions. A host can review the proposed cuts against a specific editorial question, such as “Will a first-time founder understand this advice without hearing the introduction?”</p>
      <h2>Six seconds that change the advice</h2>
      <p>Consider this fictional exchange from a business podcast.</p>
      <blockquote>
        <p>12:08 · Host — “Should a founder hire a salesperson before they’ve sold the product themselves?”</p>
        <p>12:14 · Guest — “Absolutely. If the goal is to burn through your savings.”</p>
        <p>12:20 · Guest — “I’d close the first ten customers myself. You need to hear what makes people hesitate.”</p>
      </blockquote>
      <p>A clip beginning at 12:14 makes the viewer guess what “absolutely” refers to. Cut away after that word and the guest appears to recommend the opposite of what they believe.</p>
      <h3>If you’re working in Descript</h3>
      <p>Keep the host’s question next to the answer in the transcript. Read the exchange aloud before trimming pauses. The beat after “Absolutely” is part of the joke. Check the resulting cut with headphones to catch abrupt changes in room tone.</p>
      <h3>If you’re working in RelatiV</h3>
      <p>Set the intended audience to early-stage founders and look for practical advice in the picks. For a short takeaway, start with “I’d close the first ten customers myself.” For a personality-led clip, keep the question and the joke together. Either version needs the final reason.</p>
      <h2>Do you need both tools?</h2>
      <p>Try one finished interview first. Track the minutes you spend restoring missing questions, correcting names and adjusting speaker crops. If most of the work happens before the episode is finished, prioritize transcript editing. If you spend it choosing between dozens of good answers, try audience-guided selection.</p>
      <p>Use our <Link href="/blog/podcast-to-youtube-shorts">podcast-to-Shorts walkthrough</Link> to review the first cut.</p>
      <FurtherReading current="relativ-vs-descript" />
    </>
  ),
  "relativ-vs-capcut": (
    <>
      <p><strong>Try CapCut when you already know the scene and want to control its visual edit. Try RelatiV when you have a long recording and need help picking the right scene for a particular audience.</strong> Both can identify highlights, add captions and prepare a vertical video.</p>
      <h2>Can CapCut automatically make Shorts?</h2>
      <p>Yes. CapCut’s <a href="https://www.capcut.com/tools/long-video-to-shorts">Long Video to Shorts guide</a> describes automatic highlight selection, subject tracking, 9:16 resizing and editable captions. You can preview a suggestion and continue editing it. For a tutorial that needs a precisely timed arrow or a sequence of close-ups, that second step matters.</p>
      <p>RelatiV uses <Link href="/features/creator-taste">creative preferences and an intended audience</Link> to guide selection. Its base clips include vertical framing and captions. That’s useful when you record one walkthrough for people with very different levels of experience.</p>
      <h2>Which part of a product demo would you cut?</h2>
      <p>Suppose a 12-minute spreadsheet tutorial shows how to remove duplicate orders. The presenter imports a file, spots two rows with the same order number, runs a cleanup command and checks the total.</p>
      <ul>
        <li><strong>For beginners,</strong> start with the duplicated order. Keep the click that removes it and the corrected total. A viewer needs to see what was wrong before the fix makes sense.</li>
        <li><strong>For experienced users,</strong> open with the unusual detail. Two customers can share a name, so the presenter matches on order ID. That decision may be worth more than the whole menu walkthrough.</li>
      </ul>
      <p>In RelatiV, describe one of those audiences before generating the clip. In CapCut, review the suggested highlight and adjust the sequence so the relevant column is visible at the exact moment the presenter names it.</p>
      <h2>How do you compare the finished Shorts?</h2>
      <p>Watch each export once on a phone with the sound off. Pause on the cleanup command. Can you read the column header? Does a caption cover the total? Does the last frame stay up long enough to confirm the result?</p>
      <p>If every version needs a manual zoom, prioritize the editor you find easiest to adjust. If the crops look fine but the clip starts halfway through an explanation, spend your trial on moment selection. Measure the time it takes to get one publishable Short, including corrections.</p>
      <p>See <Link href="/blog/vertical-video-framing-and-captions">how to frame a wide screen for 9:16</Link> and <Link href="/demos">browse real clip examples</Link>.</p>
      <FurtherReading current="relativ-vs-capcut" />
    </>
  ),
};
