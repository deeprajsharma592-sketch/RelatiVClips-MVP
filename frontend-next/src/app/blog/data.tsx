import { comparisonPosts, comparisonBodies } from "./comparison-posts";
import Link from "next/link";
import { personalizationPosts, personalizationBodies } from "./personalization-posts";

export type BlogPost = {
  slug: string;
  date: string;
  modified?: string;
  readTime: string;
  tag: string;
  title: string;
  dek: string;
  cover: string;
  author: { name: string; handle: string };
};

const team = { name: "RelatiV team", handle: "@relativclips" };

export const posts: BlogPost[] = [
  ...comparisonPosts,
  {
    slug: "relativ-2-0-launch",
    date: "2026-12-16",
    readTime: "1 min",
    tag: "Product news",
    title: "RelatiV 2.0 is in Open Beta",
    dek: "Start watching your first clip while the rest render. Here’s how to try it and what to expect from a two-clip project.",
    cover: "/blog/relativ-2-0-launch.webp",
    author: team,
  },
  {
    slug: "podcast-to-youtube-shorts",
    date: "2026-12-15",
    readTime: "2 min",
    tag: "Podcast editing",
    title: "How to turn a podcast into YouTube Shorts",
    dek: "Find a self-contained answer, cut the setup without losing context, and frame both speakers for a phone screen.",
    cover: "/blog/podcast.webp",
    author: team,
  },
  {
    slug: "vertical-video-framing-and-captions",
    date: "2026-12-15",
    readTime: "2 min",
    tag: "Editing guide",
    title: "How to crop a wide video to 9:16 without losing the story",
    dek: "When to follow a face, when to keep a wide shot, and where to place captions for Shorts, Reels and TikTok.",
    cover: "/blog/framing.webp",
    author: team,
  },
  ...personalizationPosts,
  {
    slug: "taste-not-length",
    date: "2026-06-10",
    modified: "2026-12-15",
    readTime: "1 min",
    tag: "Clip selection",
    title: "How does an AI clipper choose which moments to keep?",
    dek: "A complete idea can beat a punchy opening. Here’s how to review AI picks for interviews, debates and slow reveals.",
    cover: "/blog/selection.webp",
    author: { name: "Deepraj", handle: "@deepraj" },
  },
  {
    slug: "why-three-sided",
    date: "2026-06-12",
    modified: "2026-12-15",
    readTime: "1 min",
    tag: "Founder notes",
    title: "Why creators, clippers and brands share a marketplace",
    dek: "Who owns the footage, who chooses the cut and who pays? A practical look at the three roles in a clipping campaign.",
    cover: "/blog/marketplace.webp",
    author: { name: "Deepraj", handle: "@deepraj" },
  },
];

export const postBodies: Record<string, React.ReactNode> = {
  ...comparisonBodies,
  ...personalizationBodies,
  "relativ-2-0-launch": (
    <>
      <p>Today we’re opening RelatiV 2.0 to creators. Paste a YouTube link or upload a video you have permission to use. Ask for two clips and you can start reviewing the first one as soon as it’s ready.</p>
      <h2>What to try first</h2>
      <p>Pick an interview where the guest tells a story. When the first preview appears, listen to the opening line. Can you tell who the guest is talking about? Check the captions for names and numbers, then watch the ending to see whether the answer lands. You can find the finished clips in Clip Vault.</p>
      <h2>How long does it take?</h2>
      <p>In one launch-day test on the same YouTube video, the first clip was ready in 5 minutes 3 seconds on Free and 6 minutes 38 seconds on Premium. Both clips finished in 5 minutes 52 seconds on Free and 7 minutes 45 seconds on Premium.</p>
      <p>That’s one example. Download speed, transcription, framing and queue length all affect timing. Premium can take longer when it needs extra rendering passes.</p>
      <h2>What’s still in beta?</h2>
      <p>Some YouTube links fail to download. If that happens, try uploading the original file. A video with few complete stories may return fewer clips than requested. Please review every cut before publishing.</p>
      <p><Link href="/dashboard">Try your first project</Link> or <Link href="/contact">tell us where a cut went wrong</Link>. A timestamp helps us find the exact moment.</p>
    </>
  ),
  "podcast-to-youtube-shorts": (
    <>
      <p>To turn a podcast into a YouTube Short, choose one exchange that makes sense to a new viewer. Start at the first sentence that names the problem, keep the answer and its evidence, then cut before the host changes topics. Reframe vertically and check the captions on a phone.</p>
      <h2>Which part of the episode should you clip?</h2>
      <p>Look for an answer that changes what the listener understands. A guest describing a mistake, explaining a decision or demonstrating a technique gives you a natural ending. Mark the ending first. Work backward until a stranger would know what the guest is talking about.</p>
      <h2>Example: cutting a 40-second exchange</h2>
      <p>Imagine a bakery owner talking about unsold bread. Here’s an illustrative transcript and the edit we’d make:</p>
      <ul>
        <li><strong>12:04, host:</strong> “So, going back to what we said before, was that the turning point?” Cut this. A new viewer has no idea what “that” means.</li>
        <li><strong>12:12, guest:</strong> “We were throwing out twenty loaves every night.” Start here. The cost is concrete.</li>
        <li><strong>12:19, guest:</strong> “We moved our last bake to lunchtime and took preorders for the evening.” Keep the change that explains the result.</li>
        <li><strong>12:36, guest:</strong> “By Friday we had two loaves left.” End after the sentence, before the host’s next question at 12:44.</li>
      </ul>
      <p>That gives you a 32-second cut. If the guest had said “in our smallest store,” keep that qualifier. Removing it changes the claim.</p>
      <h2>How do you edit a two-person interview?</h2>
      <p>In <Link href="/dashboard">RelatiV Studio</Link>, paste a YouTube link or upload footage you have permission to use. Review the suggested moments against the original. For this example, keep the camera on the guest through the answer. A reaction shot earns its place only if it helps explain the exchange.</p>
      <p>Use a <Link href="/blog/vertical-video-framing-and-captions">9:16 crop and readable captions</Link>. Listen once with the screen turned away, then watch once on mute. Check names, numbers and any words that reverse the meaning, especially “not.”</p>
      <h2>Before you publish</h2>
      <p>Give the Short a title that answers the same question as the clip, such as “How one bakery cut its nightly waste.” Check <a href="https://support.google.com/youtube/answer/15424877">YouTube’s current Shorts requirements</a> and your rights to any music. After posting, review <Link href="/blog/audience-feedback-without-losing-your-voice">where viewers drop off</Link> before changing your next edit.</p>
    </>
  ),
  "vertical-video-framing-and-captions": (
    <>
      <p>To turn a wide video into a vertical clip, set the canvas to 9:16 and identify what a viewer needs to see in each shot. Crop around the speaker for dialogue. If the point depends on a chart, a gesture or a second person, preserve that information even if the face becomes smaller.</p>
      <h2>How much does a vertical crop remove?</h2>
      <p>Take a 1920 × 1080 recording. A full-height 9:16 crop uses roughly 608 of the original 1920 horizontal pixels. That leaves less than a third of the width. Exporting at 1080 × 1920 won’t bring the missing parts back.</p>
      <h2>Choose the layout by what happens on screen</h2>
      <ul>
        <li><strong>Solo interview:</strong> follow the speaker, leaving a little space in the direction they look. Check the end of the shot for movement.</li>
        <li><strong>Two speakers:</strong> cut between speakers for a question and answer. Use a stacked view if a simultaneous reaction explains the joke.</li>
        <li><strong>Screen recording:</strong> hold the wide shot for orientation, then zoom into the exact menu or control. If its label is unreadable at phone size, the shot still needs work.</li>
      </ul>
      <h2>Where should captions go?</h2>
      <p>Start below the face and above the bottom controls. Leave room on the right for platform buttons. Preview inside each destination app because interface elements change with the device, description and platform.</p>
      <p>Break lines at a phrase boundary. In “we didn’t raise prices / we changed the portion size,” keep “didn’t” with its verb. Check that captions don’t cover the product or the hands demonstrating it.</p>
      <p>Compare <Link href="/demos">source videos and vertical cuts</Link>, or follow the <Link href="/blog/podcast-to-youtube-shorts">podcast editing walkthrough</Link> to practice on a conversation.</p>
    </>
  ),
  "taste-not-length": (
    <>
      <p>An AI clipper uses a transcript and timing information to find passages that could stand alone. RelatiV can also use your creative preferences and intended audience to guide which passages it suggests. A suggestion is a starting point for an edit, not a prediction of views.</p>
      <h2>Which answer would you keep?</h2>
      <p>Imagine an interview with a designer. “I lost the client” is a strong opening for a story about a failed pitch. “I stopped sending three concepts” may be more useful to a freelancer who wants a better review process. Both belong to the same interview. Your audience changes the choice.</p>
      <h2>What should you check yourself?</h2>
      <ul>
        <li>For a debate, keep the question or objection that gives the response its meaning.</li>
        <li>For a joke, replay the setup. The punchline may depend on one earlier detail.</li>
        <li>For a personal story, keep enough of the decision to explain why the outcome mattered.</li>
      </ul>
      <p>Write down why you chose one version over the other. Use those notes to <Link href="/blog/build-a-creative-taste-brief">brief your AI editor</Link> before the next episode.</p>
    </>
  ),
  "why-three-sided": (
    <>
      <p>We built the <Link href="/campaigns">RelatiV marketplace</Link> around three roles because choosing a moment is editorial work. The person making that choice needs to know what the creator permits and what the brand will accept before starting an edit.</p>
      <h2>Who does what in a clipping campaign?</h2>
      <ul>
        <li>The <Link href="/creators">creator</Link> supplies footage and defines how their work can be used.</li>
        <li>The <Link href="/clippers">clipper</Link> selects a moment, edits it for the destination and follows the submission rules.</li>
        <li>The <Link href="/brands">brand</Link> sets the brief, budget and criteria for qualifying views.</li>
      </ul>
      <h2>What should a clipper check before editing?</h2>
      <p>Read the campaign terms for approved sources, platforms, deadlines, disclosure requirements and payout limits. A public view counter alone doesn’t tell you how many views qualify.</p>
      <p>For example, a brief might ask for a product demonstration. A funny reaction to the product could make a great standalone clip but still miss the brief if the viewer never sees how the product works. Agree on that distinction before spending an afternoon editing.</p>
    </>
  ),
};
