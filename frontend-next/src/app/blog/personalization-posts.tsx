import Link from "next/link";
import type { BlogPost } from "./data";

export const personalizationPosts: BlogPost[] = [
  {
    slug: "why-personalization-matters-in-ai-content",
    date: "2026-12-10",
    modified: "2026-12-15",
    readTime: "3 min",
    tag: "Creator perspective",
    cover: "/blog/taste.webp",
    title: "When AI can make the edit, your taste makes the difference",
    dek: "Personalization gives AI-assisted content a point of view: your choice of moments, your voice, and the audience you want to reach.",
    author: { name: "RelatiV team", handle: "@relativclips" },
  },
  {
    slug: "build-a-creative-taste-brief",
    date: "2026-12-10",
    modified: "2026-12-15",
    readTime: "3 min",
    tag: "Practical guide",
    cover: "/blog/brief.webp",
    title: "How to give an AI editor a brief that sounds like you",
    dek: "A practical taste brief for choosing hooks, keeping context, setting the pace, and deciding which moments belong on your channel.",
    author: { name: "RelatiV team", handle: "@relativclips" },
  },
  {
    slug: "audience-feedback-without-losing-your-voice",
    date: "2026-12-10",
    modified: "2026-12-15",
    readTime: "3 min",
    tag: "Audience strategy",
    cover: "/blog/feedback.webp",
    title: "Use audience feedback without losing your creative voice",
    dek: "A repeatable way to learn from retention, comments, and viewer context while keeping the editorial choices that make your channel yours.",
    author: { name: "RelatiV team", handle: "@relativclips" },
  },
];

export const personalizationBodies: Record<string, React.ReactNode> = {
  "why-personalization-matters-in-ai-content": (
    <>
      <p>Personalization matters because a technically clean edit can still be wrong for its creator. The strongest moment for your audience depends on what they know, why they follow you, and the way you tell a story. Giving an AI editor that context helps it work toward a more specific creative goal.</p>
      <p>Captions, reframing, and quick cuts are useful production tools. But applying the same treatment to every speaker leaves an important decision unanswered: why should this particular moment come from your channel? Our view at RelatiV is that the answer starts with taste.</p>
      <h2>Your signature begins before the captions</h2>
      <p>A channel develops a recognizable voice through repeated choices. You might keep the pause before a difficult answer, open with a practical example, or let a joke reach its payoff. Another creator might choose a direct question and a tightly edited explanation. Those choices change what a viewer experiences, even when the footage is identical.</p>
      <p>Personalization should reach those editorial decisions. A preferred font can make a clip look familiar; a well-chosen moment can make it feel like something you would have published yourself.</p>
      <h2>One interview, three editorial choices</h2>
      <p>Imagine an interview with a founder describing a failed product launch. This is an illustrative example, not a product benchmark.</p>
      <ul>
        <li><strong>A beginner educator</strong> might choose the explanation of how to test demand, keeping the definition that makes the lesson understandable.</li>
        <li><strong>An expert interviewer</strong> might choose the disagreement about which evidence counts as validation, preserving the reasoning on both sides.</li>
        <li><strong>A story-led creator</strong> might choose the moment the founder realized the launch had failed, keeping enough setup for the admission to land.</li>
      </ul>
      <p>All three can be good clips. A useful editorial brief tells the tool which kind of good you are looking for. Volume alone does not resolve that choice.</p>
      <h2>Give the tool a point of view</h2>
      <p>Start with a sentence about your audience and a sentence about your approach. “I explain business decisions to people building their first product. I prefer specific examples and honest uncertainty to sweeping advice.” That is a more useful direction than “make this viral.”</p>
      <p>Then identify what you want to preserve. It could be technical detail, dry humor, an unhurried explanation, or the speaker’s original qualification. A clip that removes an important caveat may be punchier while misrepresenting the person who said it.</p>
      <h2>Where RelatiV fits</h2>
      <p>RelatiV’s taste profile gives personalized clip selection context about your creative preferences and intended audience. That is the product direction behind our emphasis on taste: help creators find moments that fit their channel, alongside automated captions and vertical framing.</p>
      <p>Personalization does not guarantee more views. It gives you a clearer basis for reviewing the output: does the clip make sense on its own, represent the speaker fairly, and feel right for the people you want to reach?</p>
      <p>Read our <Link href="/personalization">guide to personalization in AI content</Link>, then use the <Link href="/blog/build-a-creative-taste-brief">creative taste brief</Link> to put your own direction into words.</p>
    </>
  ),
  "build-a-creative-taste-brief": (
    <>
      <p>A useful creative taste brief tells an AI editor who the clip is for, which moments matter, what context must survive, and how the result should feel. You can write one before choosing any tool. It also gives you a consistent way to review a human editor’s work.</p>
      <p>“Make engaging clips” leaves most editorial choices open. A specific brief helps you spot whether a disappointing result came from the selection, the pacing, or the instructions themselves.</p>
      <h2>Start with the viewer’s situation</h2>
      <p>Describe what your viewer already knows and what they came to learn. “First-time founders deciding what to build” is more actionable than “people aged 18–34.” An age range can provide context, but it does not tell you whether someone needs a definition, a worked example, or a challenging counterargument.</p>
      <p>Choose one primary audience for the next batch. You can make different content for different viewers without asking every individual clip to serve all of them.</p>
      <h2>Name the moments you would choose</h2>
      <p>List two or three editorial preferences. For example: a mistake followed by its consequence; a concrete demonstration; a surprising answer with the explanation intact. Include a reason. “Keep the explanation because my viewers want to apply the idea” is more useful than “longer clips.”</p>
      <p>Also write down what you would reject. You might avoid context-free controversy, repetitive introductions, or hooks that promise an answer the clip never delivers. These are editorial boundaries rather than universal rules about what performs.</p>
      <h2>A brief you can adapt</h2>
      <blockquote>My audience is new founders testing their first product. Choose moments with a specific decision and its consequence. Keep enough context to explain why the decision mattered. Preserve the speaker’s uncertainty. Use a direct opening and readable captions. Avoid hype, unexplained jargon, and cutting off the lesson to shorten the clip.</blockquote>
      <p>This is an illustrative working brief, not a list of fields available in every editing tool. Use the preferences your tool supports, then keep the rest as a checklist for your final review.</p>
      <h2>Review a small batch with reasons</h2>
      <p>Review a few clips before producing a large batch. For each one, record whether you would publish it and why. “The opening needs the question that came before it” points to a context problem. “The advice is too introductory for this channel” points to an audience mismatch.</p>
      <p>Change one instruction at a time where practical. If you change the audience, pacing, caption style, and hook together, it becomes harder to tell which decision helped. Keep examples of work you like as references for your own review.</p>
      <h2>Use the brief with RelatiV</h2>
      <p>RelatiV uses creative preferences and intended-audience information to guide personalized selection. Fill in the supported taste preferences, then check the resulting clips against your brief. A saved preference is useful context; it does not mean every instruction is guaranteed to appear in every result.</p>
      <p>Explore <Link href="/features/creator-taste">how creator taste works in RelatiV</Link>. When you start publishing, use <Link href="/blog/audience-feedback-without-losing-your-voice">audience feedback</Link> to refine your brief with evidence.</p>
    </>
  ),
  "audience-feedback-without-losing-your-voice": (
    <>
      <p>Audience feedback is most useful when it helps you answer a specific editorial question. Retention can suggest where a clip lost attention; comments can reveal confusion or interest. Neither tells you, on its own, what kind of creator to become. Use those signals to refine your decisions while keeping a clear purpose for your channel.</p>
      <h2>Separate the audience you want from the audience you measure</h2>
      <p>Your target audience is a creative choice. Your measured audience is an observation from a platform, limited by the data and permissions available. The two may overlap, but they are not interchangeable.</p>
      <p>Demographics can help you understand who is watching. They do not fully describe a viewer’s interests, experience, or reason for following you. Combine available audience data with the questions people ask and the knowledge your content assumes.</p>
      <h2>Ask a question before looking at the numbers</h2>
      <p>Suppose you suspect your clips open with too much background. Test a direct opening on a few comparable clips while keeping enough context for the answer to make sense. Your question is whether that opening helps viewers reach the useful part, not whether one post gets the most views you have ever had.</p>
      <p>Compare posts on the same platform at a similar time after publication. Consider topic, length, distribution, and audience size. A large difference in views may reflect any of these. A small experiment can guide your next decision without proving that one editing choice caused the result.</p>
      <h2>Read retention and comments together</h2>
      <p>A drop during an explanation could mean the section is slow, confusing, or simply reaching viewers who wanted something else. Comments asking for a definition support a different next step from comments asking you to get to the point.</p>
      <p>Check the clip itself before making a rule. Was the opening promise fulfilled? Did a cut remove the sentence that explains the example? Did the captions cover something the viewer needed to see? Analytics can direct your attention; review helps you interpret it.</p>
      <h2>Keep an editorial learning log</h2>
      <p>For each batch, record the question, the change you tried, the observation, and the next decision. For example: “Viewers asked what validation meant. Next batch, keep the short definition before the example.” Treat this as a working hypothesis, not a permanent verdict about your audience.</p>
      <p>Also record what you will preserve. If careful explanations are the reason people follow you, a single fast-paced post should not automatically change the whole channel. You can improve an opening while keeping the depth that gives the work its value.</p>
      <h2>Applying this to RelatiV</h2>
      <p>RelatiV’s taste preferences describe your creative direction and intended audience. Connected analytics, where available, describe observed performance. You can use those observations to reconsider the preferences you provide and to review your next batch.</p>
      <p>This workflow does not assume that every platform metric automatically updates RelatiV’s selector. That distinction matters: you should know whether a decision comes from your brief, your review, or a supported automated feature.</p>
      <p>Start with a <Link href="/blog/build-a-creative-taste-brief">creative taste brief</Link> and see <Link href="/personalization">why personalization matters for AI-assisted content</Link>. The aim is a clearer creative direction informed by the people watching.</p>
    </>
  ),
};
