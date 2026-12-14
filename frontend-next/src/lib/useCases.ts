export interface UseCaseDemo {
  /** Used by gradient placeholders. Real demos derive these from the clip. */
  title?: string;
  source?: string;
  tag: string;
  gradient?: string;
  /** Reference into the curated /demos library. Do not duplicate clip data. */
  sourceId?: string;
  clipId?: string;
}

export interface UseCaseComparisonRow {
  feature: string;
  relat: string;
  opus: string;
  vizard: string;
}

export interface UseCaseArticleSection {
  heading: string;
  paragraphs: string[];
  bullets?: string[];
}

export interface UseCase {
  slug: string;
  navTitle: string;
  eyebrow: string;
  titleLead: string;
  titleAccent: string;
  description: string;
  inputPlaceholder: string;
  sourceNote: string;
  demoTitle: string;
  demoCopy: string;
  demos: UseCaseDemo[];
  article: {
    kicker: string;
    intro: string;
    sections: UseCaseArticleSection[];
    math: Array<{ value: string; label: string }>;
    plan: string;
    planCopy: string;
  };
  comparison: {
    title: string;
    intro: string;
    rows: UseCaseComparisonRow[];
  };
  seo: {
    title: string;
    description: string;
  };
}

const GRADIENTS = [
  "linear-gradient(135deg, #1E3A8A 0%, #2546D8 48%, #7C3AED 100%)",
  "linear-gradient(135deg, #0F766E 0%, #0891B2 52%, #2546D8 100%)",
  "linear-gradient(135deg, #9A3412 0%, #E11D48 52%, #6D28D9 100%)",
];

function comparisonRows(bestFor: string): UseCaseComparisonRow[] {
  return [
    {
      feature: "Best for",
      relat: bestFor,
      opus: "Hook-led clipping",
      vizard: "Fast repurposing",
    },
    {
      feature: "Free to start",
      relat: "2 starter clips",
      opus: "60 min/mo, watermarked",
      vizard: "60 credits/mo",
    },
    {
      feature: "YouTube link input",
      relat: "Yes",
      opus: "Yes",
      vizard: "Yes",
    },
    {
      feature: "Auto captions + vertical framing",
      relat: "Yes",
      opus: "Yes",
      vizard: "Yes",
    },
    {
      feature: "Learns your taste over time",
      relat: "Per creator + audience",
      opus: "Limited",
      vizard: "Limited",
    },
    {
      feature: "Source length",
      relat: "30–90 min by plan",
      opus: "Check current limits",
      vizard: "Check current limits",
    },
    {
      feature: "Clip volume",
      relat: "100–1,000 base clips/mo",
      opus: "Check current plans",
      vizard: "Check current plans",
    },
    {
      feature: "Starting price",
      relat: "$7.99/mo",
      opus: "Check current pricing",
      vizard: "Check current pricing",
    },
    {
      feature: "Where your data lives",
      relat: "Your workspace",
      opus: "Per their policy",
      vizard: "Per their policy",
    },
  ];
}

export const USE_CASES: UseCase[] = [
  {
    slug: "creators",
    navTitle: "Creators",
    eyebrow: "For creators",
    titleLead: "Clip a creator's",
    titleAccent: "week.",
    description:
      "Turn this week's long upload into next week's shorts — without living inside an editor.",
    inputPlaceholder: "Paste a YouTube video link",
    sourceNote: "YouTube links and direct uploads. Works best with a single long-form video.",
    demoTitle: "Long uploads, already cut.",
    demoCopy:
      "Demo slots for creator VODs. Real examples will land here; until then these show the shape of the page.",
    demos: [
      {
        title: "Weekly long-form upload",
        source: "Creator VOD · 24 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Talking-head deep dive",
        source: "Creator VOD · 38 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Collab interview",
        source: "Creator VOD · 52 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The creator workflow",
      intro:
        "Creators do not need another highlight generator that turns every upload into the same three beats. They need a reliable way to turn one long video into a week of clips that still sound like them.",
      sections: [
        {
          heading: "The problem is not finding a loud moment",
          paragraphs: [
            "A weekly upload contains dozens of potentially good moments. Generic clipping tools tend to pick the loudest reaction, the fastest cut, or the moment with the most transcript keywords. That is not the same as the moment your audience follows you for.",
            "The real cost is review time. If every clip needs to be re-cut because the opening line is wrong or the framing loses the point, the tool has not saved a step — it has moved the work.",
          ],
          bullets: [
            "Opening lines that sound like the creator, not a template",
            "A complete thought, not a sentence that starts mid-context",
            "Captions and framing that survive a phone screen",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV starts with your taste profile and intended audience, then looks for the moments that fit that pattern. It weighs hook, turn and payoff instead of rewarding volume alone.",
            "The result is a first pass you can review instead of rebuild. Captions are timed, the subject stays framed, and the clip is ready for Shorts, Reels or TikTok without a second edit.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A typical 20–40 minute upload yields roughly 8–12 usable base clips. If you publish once a week, that is 32–48 clips a month before remakes or polish.",
            "Go covers 100 base clips a month, which is enough for a weekly upload plus a few extra cuts. Pro raises the source limit to 60 minutes and adds priority processing when your uploads get longer.",
          ],
        },
      ],
      math: [
        { value: "~10", label: "clips from one 20–40 min upload" },
        { value: "~40", label: "clips from four uploads a month" },
        { value: "100", label: "base clips included on Go" },
      ],
      plan: "Start on Go. Move to Pro when your source videos pass 30 minutes.",
      planCopy:
        "Go is built for a weekly creator cadence. Pro gives you longer sources and priority processing when the channel becomes the main channel.",
    },
    comparison: {
      title: "The creator's clipper shortlist",
      intro:
        "A quick read on where RelatiV fits against the tools creators most often compare it with.",
      rows: comparisonRows("Taste-led creator clips"),
    },
    seo: {
      title: "Clip a creator's week — RelatiV for creators",
      description:
        "Turn long creator uploads into a week of short clips with taste-led selection, automatic captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "podcasters",
    navTitle: "Podcasters",
    eyebrow: "For podcasters",
    titleLead: "Clip a",
    titleAccent: "podcast.",
    description:
      "Turn a 90-minute conversation into the moments people will actually share.",
    inputPlaceholder: "Paste a YouTube podcast link",
    sourceNote: "YouTube links and direct uploads. Episode source limits follow your plan.",
    demoTitle: "Episodes that travel well.",
    demoCopy:
      "Placeholder episode slots. Real podcast demos will replace these cards; the layout is ready.",
    demos: [
      {
        title: "Two-person interview",
        source: "Podcast VOD · 78 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Solo deep dive",
        source: "Podcast VOD · 42 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Panel conversation",
        source: "Podcast VOD · 94 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The podcast workflow",
      intro:
        "Podcasts are full of great moments that do not survive a cold open. The clip has to carry enough context to make sense to someone who has never heard the episode.",
      sections: [
        {
          heading: "Why generic clips feel like out-of-context quotes",
          paragraphs: [
            "A podcast conversation moves slowly. The setup might happen two minutes before the line that lands. A clipping tool that only looks at the transcript will often start at the punchline and leave the audience behind.",
            "Speaker changes make it harder. The camera should follow the person speaking, not hold a wide shot of the table while the audio jumps between voices.",
          ],
        },
        {
          heading: "What RelatiV looks for",
          paragraphs: [
            "RelatiV treats the episode as a story. It looks for a hook, a turn and a payoff, then checks whether the selected range can stand on its own. Taste preferences decide whether a clip should lead with the disagreement, the insight or the funny aside.",
            "Captions are timed to the conversation and the vertical frame keeps the active speaker readable. That makes the first export usable without a separate editing pass.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 60–90 minute episode typically produces 10–15 base clips. Four episodes a month puts you around 40–60 clips — enough to post daily without hollowing out the episode.",
            "Go covers 100 base clips but caps source videos at 30 minutes. Pro handles a full 60-minute episode; Max handles up to 90 minutes and two active jobs.",
          ],
        },
      ],
      math: [
        { value: "~12", label: "clips from a 90-minute episode" },
        { value: "~48", label: "clips from four episodes a month" },
        { value: "300", label: "base clips included on Pro" },
      ],
      plan: "Pro is the natural podcast plan. Max if episodes run long.",
      planCopy:
        "Pro covers a full hour of source and 300 base clips a month. Max raises the source limit to 90 minutes when the conversation needs the room.",
    },
    comparison: {
      title: "The podcaster's clipper shortlist",
      intro:
        "How RelatiV compares with the tools podcast teams usually evaluate first.",
      rows: comparisonRows("Context-aware podcast clips"),
    },
    seo: {
      title: "Clip a podcast — RelatiV for podcasters",
      description:
        "Turn long podcast episodes into context-aware short clips with speaker framing, captions and taste-led selection. Start with 2 free clips.",
    },
  },
  {
    slug: "livestreamers",
    navTitle: "Livestreamers",
    eyebrow: "For streamers & livestreamers",
    titleLead: "Clip a",
    titleAccent: "stream.",
    description:
      "Turn a stream highlight into a week of shorts — without scrubbing four hours of VOD.",
    inputPlaceholder: "Paste a YouTube stream VOD or highlight link",
    sourceNote:
      "Works best with a 30–90 minute highlight block, depending on plan. Longer VODs should be trimmed to the segment you want clipped.",
    demoTitle: "Stream highlights, cut for the feed.",
    demoCopy:
      "Placeholder stream VOD slots. Real streamer demos will land here; these cards show the final layout.",
    demos: [
      {
        title: "Late-night ranked session",
        source: "Stream VOD · 60 min segment",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Chat-driven reaction",
        source: "Stream VOD · 74 min segment",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Guest co-stream",
        source: "Stream VOD · 88 min segment",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The streamer workflow",
      intro:
        "A four-hour stream is a highlight reel buried inside a marathon. The work is not finding volume — it is finding the ten moments that still make sense when they leave the stream.",
      sections: [
        {
          heading: "Why clipping a stream is different",
          paragraphs: [
            "Streams have dead air, inside jokes, gameplay and conversation that only works live. A generic clipper often grabs the loudest reaction or the biggest kill and calls it a day. That clip may get a click, but it does not tell a new viewer why they should stay.",
            "Context is the hard part. The setup can happen minutes before the payoff, and the camera should follow the reaction, not a static overlay.",
          ],
          bullets: [
            "Strong opening line, not a mid-sentence start",
            "A complete beat: setup, turn and reaction",
            "Speaker-aware vertical framing for co-streams",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV learns which stream moments you want: the dry one-liners, the clutch plays, the arguments, the explanations. It reads the stream as a story and looks for a usable arc, then adds timed captions and a phone-first crop.",
            "For long streams, the cleanest workflow is to give RelatiV the highlight block you already know is worth clipping. It works on the segment, not the entire marathon, so the output stays focused.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 60–90 minute highlight block usually yields 8–12 base clips. One stream a week puts you around 30–50 clips a month — enough for a daily Shorts cadence with room for tests.",
            "Go covers 100 base clips but caps source at 30 minutes. Pro handles a 60-minute stream segment; Max handles up to 90 minutes and two active jobs. If your VOD is longer, export the block first.",
          ],
        },
      ],
      math: [
        { value: "~10", label: "clips from one 60–90 min block" },
        { value: "~40", label: "clips from four streams a month" },
        { value: "100", label: "base clips included on Go" },
      ],
      plan: "Go for short highlight blocks; Pro or Max for longer VOD segments.",
      planCopy:
        "Start on Go with a 30-minute highlight. Move to Pro or Max when the segment you want to clip runs longer than that.",
    },
    comparison: {
      title: "The streamer's clipper shortlist",
      intro:
        "How RelatiV compares with the tools streamers usually try first. Public product details change; verify current limits before you commit.",
      rows: comparisonRows("Taste-led stream clips"),
    },
    seo: {
      title: "Clip a stream — RelatiV for streamers",
      description:
        "Turn stream highlights and VOD segments into short clips with taste-led selection, captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "advertisers",
    navTitle: "Advertisers",
    eyebrow: "For advertisers",
    titleLead: "Clip an",
    titleAccent: "ad.",
    description:
      "Turn one long-form asset into a batch of paid-social cuts built to be tested.",
    inputPlaceholder: "Paste a YouTube link or upload a video",
    sourceNote: "YouTube links and direct uploads. Batch the source you already use for paid social.",
    demoTitle: "One asset, many cuts.",
    demoCopy:
      "Placeholder ad VODs. Real performance-creative examples will replace these cards.",
    demos: [
      {
        title: "Founder story",
        source: "Brand VOD · 18 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Product demo",
        source: "Brand VOD · 12 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Customer testimonial",
        source: "Brand VOD · 26 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The performance-creative workflow",
      intro:
        "Paid social rewards iteration. The bottleneck is usually not the idea — it is turning one good long-form asset into enough distinct cuts to learn what works.",
      sections: [
        {
          heading: "The same asset cannot carry every placement",
          paragraphs: [
            "A founder story, a product demo and a customer testimonial all need a different opening beat. A clipping tool that applies one hook style to every source gives you variants, but not real tests.",
            "Brand voice matters too. The captions and pacing should feel like the brand, not like a generic template with the logo dropped on top.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV lets you keep the creative direction in the taste profile: direct, warm, technical, playful. It selects the moments that fit and produces a first pass with timed captions and a vertical crop.",
            "That gives a media buyer a batch of cuts to test without booking an editor for every variation. The team still reviews the work, but the starting point is specific to the brief.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 20–30 minute webinar or founder interview can produce 12–18 usable ad cuts. If you test two concepts a month, that is 24–36 variants before you count remakes.",
            "Pro covers 300 base clips and 60-minute sources. Max is the higher-volume option with 1,000 clips and 90-minute sources.",
          ],
        },
      ],
      math: [
        { value: "~15", label: "cuts from a 20–30 min asset" },
        { value: "~30", label: "variants across two concepts" },
        { value: "300", label: "base clips included on Pro" },
      ],
      plan: "Pro is the usual starting point for a creative testing cadence.",
      planCopy:
        "Pro gives you 300 base clips and 60-minute source videos. Max adds volume and a second active job when the testing calendar gets crowded.",
    },
    comparison: {
      title: "The advertiser's clipper shortlist",
      intro:
        "Where RelatiV fits against the tools creative teams compare for short-form ad production.",
      rows: comparisonRows("Taste-led ad variants"),
    },
    seo: {
      title: "Clip an ad — RelatiV for advertisers",
      description:
        "Turn long-form brand assets into paid-social cuts with taste-led selection, captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "real-estate",
    navTitle: "Real estate",
    eyebrow: "For real estate",
    titleLead: "Clip a",
    titleAccent: "listing.",
    description:
      "Turn a property walkthrough into short tours that fill viewings.",
    inputPlaceholder: "Paste a YouTube walkthrough link",
    sourceNote: "YouTube links and direct uploads. A 10–20 minute walkthrough is the sweet spot.",
    demoTitle: "Walkthroughs that stop the scroll.",
    demoCopy:
      "Placeholder listing VODs. Real agent walkthroughs will replace these cards.",
    demos: [
      {
        title: "Luxury home walkthrough",
        source: "Listing VOD · 16 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Neighborhood tour",
        source: "Listing VOD · 12 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Agent introduction",
        source: "Listing VOD · 8 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The listing workflow",
      intro:
        "A property walkthrough is already visual. The problem is that the best rooms, views and details are buried inside a long video that most buyers will never finish.",
      sections: [
        {
          heading: "What gets lost in a full walkthrough",
          paragraphs: [
            "A buyer scrolling on a phone needs one clear reason to stop: the kitchen island, the light in the living room, the view from the balcony. A generic clip can land in the middle of a hallway with no context.",
            "Vertical framing is unforgiving. If the crop centers on a doorway instead of the agent or the room's defining feature, the clip feels like a real-estate slideshow rather than a tour.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV selects the moments with a clear subject, keeps the speaker framed when they are talking, and adds captions that make the clip work with the sound off.",
            "You can steer the taste profile toward the details that matter in your market: architecture, lifestyle, investment math or the agent's local knowledge.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 10–20 minute walkthrough typically produces 6–10 base clips. Two listings a week gives you 48–80 clips a month — enough to keep a listing visible without repeating the same teaser.",
            "Go covers 100 base clips and 30-minute sources, which fits most single-property walkthroughs.",
          ],
        },
      ],
      math: [
        { value: "~8", label: "clips from a 10–20 min walkthrough" },
        { value: "~64", label: "clips from eight listings a month" },
        { value: "100", label: "base clips included on Go" },
      ],
      plan: "Go is usually enough for a listing-led workflow.",
      planCopy:
        "Go covers 100 base clips and 30-minute source videos. Pro is there when you start batching longer neighborhood or market-update videos.",
    },
    comparison: {
      title: "The real-estate clipper shortlist",
      intro:
        "How RelatiV compares with the tools agents and listing teams usually try.",
      rows: comparisonRows("Listing-aware short tours"),
    },
    seo: {
      title: "Clip a listing — RelatiV for real estate",
      description:
        "Turn property walkthroughs into short listing tours with captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "media-entertainment",
    navTitle: "Media & entertainment",
    eyebrow: "For media & entertainment",
    titleLead: "Clip a",
    titleAccent: "show.",
    description:
      "Turn episodes, interviews and behind-the-scenes footage into an always-on shorts channel.",
    inputPlaceholder: "Paste a YouTube episode or interview link",
    sourceNote: "YouTube links and direct uploads. Built for recurring episode formats.",
    demoTitle: "Episodes into an always-on feed.",
    demoCopy:
      "Real cuts from the demo library — an episode highlight, a celebrity panel moment and a behind-the-scenes fan clip, already framed and captioned for the feed. Open any card to watch the vertical preview.",
    demos: [
      {
        tag: "Episode highlight",
        sourceId: "E9P8rXGnzHc",
        clipId: "E9P8rXGnzHc_3_1893s",
      },
      {
        tag: "Celebrity panel",
        sourceId: "NQ6gWHMvna8",
        clipId: "NQ6gWHMvna8_3_1651s",
      },
      {
        tag: "Behind the scenes",
        sourceId: "bASwlpgUBR8",
        clipId: "bASwlpgUBR8_1_108s",
      },
    ],
    article: {
      kicker: "The entertainment workflow",
      intro:
        "Media teams do not struggle to make one clip. They struggle to keep a shorts channel fed while the next episode, interview and campaign are already in production.",
      sections: [
        {
          heading: "Volume is the real production problem",
          paragraphs: [
            "A single episode can produce a week of clips, but the team still has to review every cut. If the first pass misses the story or the tone, the savings disappear.",
            "Recurring formats need consistency. The opening beat, caption style and framing should feel like the show, not like a different editor every week.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV keeps a taste profile for the show and uses it across episodes. It looks for a complete beat, adds timed captions and keeps the active subject in frame.",
            "That makes the first pass closer to the finished cut, so the team can spend its review time on the few clips that deserve a bespoke edit.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 45-minute episode typically yields 8–12 base clips. Four episodes a month gives you 32–48 clips; interviews and BTS footage add more without a new production day.",
            "Pro covers 300 base clips and 60-minute sources. Max covers 1,000 clips and 90-minute sources when the slate gets bigger.",
          ],
        },
      ],
      math: [
        { value: "~10", label: "clips from a 45-min episode" },
        { value: "~40", label: "clips from four episodes" },
        { value: "300", label: "base clips included on Pro" },
      ],
      plan: "Pro is the natural home for a recurring show.",
      planCopy:
        "Pro covers 300 base clips, 60-minute sources and priority processing. Max is there for a larger slate or longer episodes.",
    },
    comparison: {
      title: "The entertainment clipper shortlist",
      intro:
        "A quick comparison for teams choosing a short-form workflow for a recurring show.",
      rows: comparisonRows("Show-consistent episode clips"),
    },
    seo: {
      title: "Clip a show — RelatiV for media & entertainment",
      description:
        "Turn episodes, interviews and behind-the-scenes footage into a consistent short-form feed. Start with 2 free clips.",
    },
  },
  {
    slug: "agencies",
    navTitle: "Agencies",
    eyebrow: "For agencies",
    titleLead: "Clip for every",
    titleAccent: "client.",
    description:
      "Ship more shorts across more accounts without adding another editor to the bench.",
    inputPlaceholder: "Paste a client YouTube link",
    sourceNote: "YouTube links and direct uploads. Keep each client's source and taste separate.",
    demoTitle: "A repeatable clip desk.",
    demoCopy:
      "Placeholder client VODs. Real agency examples will replace these cards.",
    demos: [
      {
        title: "Client weekly batch",
        source: "Agency VOD · 36 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Product launch",
        source: "Agency VOD · 28 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Founder series",
        source: "Agency VOD · 48 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The agency workflow",
      intro:
        "Agencies do not have a clipping problem. They have a throughput problem: every client wants more cuts, a different voice and a faster turnaround.",
      sections: [
        {
          heading: "Every client needs a different first pass",
          paragraphs: [
            "A fintech founder, a skincare brand and a B2B webinar should not produce the same pacing. If the tool only knows one hook style, the account team ends up re-briefing every export.",
            "The other constraint is review capacity. More clips only help if the first pass is close enough to approve.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV separates the workflow from the creative direction. The source and the taste profile change per client; the review flow stays consistent.",
            "Timed captions and vertical framing remove the repetitive production steps, so the team can focus on the creative exceptions and the client relationship.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "Five clients with four source videos each and eight clips per video is 160 base clips a month. That fits comfortably inside a Pro allowance, with room for retakes.",
            "If every client needs an isolated taste profile, run separate workspaces. Max adds 1,000 base clips and a second active job for the busiest production weeks.",
          ],
        },
      ],
      math: [
        { value: "160", label: "clips across 5 clients × 4 videos" },
        { value: "300", label: "base clips included on Pro" },
        { value: "1,000", label: "base clips included on Max" },
      ],
      plan: "Pro for a small roster; Max for higher volume and concurrency.",
      planCopy:
        "Pro covers a five-client rhythm with 300 base clips and 60-minute sources. Max adds headroom, 90-minute sources and two active jobs.",
    },
    comparison: {
      title: "The agency clipper shortlist",
      intro:
        "How RelatiV compares when the buying decision is about throughput and consistency, not one viral clip.",
      rows: comparisonRows("Repeatable multi-client clips"),
    },
    seo: {
      title: "Clip for every client — RelatiV for agencies",
      description:
        "Give every client a consistent short-form output without adding editors. Start with 2 free clips.",
    },
  },
  {
    slug: "church",
    navTitle: "Church",
    eyebrow: "For churches",
    titleLead: "Clip a",
    titleAccent: "service.",
    description:
      "Turn a weekly message into short moments of encouragement that travel beyond the room.",
    inputPlaceholder: "Paste a YouTube service or sermon link",
    sourceNote: "YouTube links and direct uploads. Works best with the message segment.",
    demoTitle: "Messages that reach beyond Sunday.",
    demoCopy:
      "Placeholder service VODs. Real church examples will replace these cards.",
    demos: [
      {
        title: "Sunday message",
        source: "Service VOD · 42 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Testimony",
        source: "Service VOD · 14 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Youth night",
        source: "Service VOD · 24 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The church workflow",
      intro:
        "A sermon is built for a room, but most of the people who need it will meet it on a phone. The clip has to carry the encouragement without losing the context.",
      sections: [
        {
          heading: "The tone matters as much as the hook",
          paragraphs: [
            "A generic highlight tool optimizes for excitement. A sermon often lands in a quiet story, a repeated phrase or a moment of explanation. The loudest moment is not always the one that travels.",
            "The clip also needs to be respectful. Splicing a sentence into a different idea can change the meaning, which is a real risk for a faith community.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV follows the shape of the message: the setup, the turn and the application. You can steer the taste profile toward teaching, testimony or invitation, and the first pass follows that intent.",
            "Captions make the clip work in a silent feed, while the vertical frame keeps the speaker present instead of cropping them out.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 40-minute message typically yields 6–10 base clips. One service a week gives you 24–40 clips a month — enough for a consistent midweek presence without asking the media team to work another day.",
            "Go covers 100 base clips and 30-minute sources. If the full service is longer, trim to the message segment first.",
          ],
        },
      ],
      math: [
        { value: "~8", label: "clips from a 40-min message" },
        { value: "~32", label: "clips from four services" },
        { value: "100", label: "base clips included on Go" },
      ],
      plan: "Go is a good fit for a weekly message.",
      planCopy:
        "Go covers 100 base clips and 30-minute sources. Pro is there when the media team also clips full services, interviews and midweek content.",
    },
    comparison: {
      title: "The church clipper shortlist",
      intro:
        "A comparison for teams that care about tone and context, not just volume.",
      rows: comparisonRows("Tone-aware message clips"),
    },
    seo: {
      title: "Clip a service — RelatiV for churches",
      description:
        "Turn weekly messages and testimonies into short, respectful clips with captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "marketers",
    navTitle: "Marketers",
    eyebrow: "For marketers",
    titleLead: "Clip a",
    titleAccent: "campaign.",
    description:
      "Turn webinars, demos and founder footage into a content engine the whole team can feed.",
    inputPlaceholder: "Paste a YouTube webinar or demo link",
    sourceNote: "YouTube links and direct uploads. Ideal for webinar and demo libraries.",
    demoTitle: "Campaign assets, cut down.",
    demoCopy:
      "Placeholder marketing VODs. Real campaign examples will replace these cards.",
    demos: [
      {
        title: "Webinar highlight",
        source: "Marketing VOD · 58 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "Product launch",
        source: "Marketing VOD · 22 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Customer story",
        source: "Marketing VOD · 18 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The marketing workflow",
      intro:
        "Marketing teams already have the raw material: webinars, product demos, founder interviews, customer calls. What they do not have is a repeatable way to turn it into short-form without another production cycle.",
      sections: [
        {
          heading: "The content is there; the cuts are not",
          paragraphs: [
            "A 60-minute webinar can support a month of clips, but only if someone finds the moments, writes the openings and cuts the vertical frames. That is a production task, not a scheduling task.",
            "Generic clipping tools get volume but flatten the brand. The result is a feed that looks busy without sounding like the company.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV keeps the campaign's taste profile: the claims that are on-limits, the tone, the audience and the metric that matters. It selects the moments that fit that brief, then adds timed captions and a phone-first crop.",
            "The team can review a batch instead of starting from a timeline. That makes it realistic to feed every channel from one webinar library.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 60-minute webinar typically yields 12–20 base clips. Two webinars a month is 24–40 clips before you count product demos or customer stories.",
            "Pro covers 300 base clips and 60-minute sources. Max covers 1,000 clips and 90-minute sources for a larger content calendar.",
          ],
        },
      ],
      math: [
        { value: "~16", label: "clips from a 60-min webinar" },
        { value: "~32", label: "clips from two webinars" },
        { value: "300", label: "base clips included on Pro" },
      ],
      plan: "Pro is the usual marketing starting point.",
      planCopy:
        "Pro covers 300 base clips, 60-minute sources and priority processing. Max is there when one content library feeds several brands or regions.",
    },
    comparison: {
      title: "The marketer's clipper shortlist",
      intro:
        "How RelatiV compares with the tools marketing teams evaluate for short-form production.",
      rows: comparisonRows("Brief-aware marketing clips"),
    },
    seo: {
      title: "Clip a campaign — RelatiV for marketers",
      description:
        "Turn webinars, demos and founder footage into short-form content with taste-led selection, captions and vertical framing. Start with 2 free clips.",
    },
  },
  {
    slug: "ecommerce",
    navTitle: "E-commerce",
    eyebrow: "For e-commerce",
    titleLead: "Clip a",
    titleAccent: "product.",
    description:
      "Turn product videos and creator footage into short, shoppable cuts that show the detail.",
    inputPlaceholder: "Paste a YouTube product video link",
    sourceNote: "YouTube links and direct uploads. Works with demos, UGC and founder footage.",
    demoTitle: "Product detail, made scrollable.",
    demoCopy:
      "Placeholder product VODs. Real e-commerce examples will replace these cards.",
    demos: [
      {
        title: "Product demo",
        source: "Product VOD · 12 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[0],
      },
      {
        title: "UGC review",
        source: "Creator VOD · 9 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[1],
      },
      {
        title: "Founder story",
        source: "Brand VOD · 16 min",
        tag: "Demo VOD",
        gradient: GRADIENTS[2],
      },
    ],
    article: {
      kicker: "The e-commerce workflow",
      intro:
        "A product video has to do two jobs at once: show the detail and give someone a reason to stop scrolling. Most long-form demos only do the first one.",
      sections: [
        {
          heading: "The hook is the product benefit",
          paragraphs: [
            "A generic clip that starts on a logo or a wide shot asks the viewer to wait. A good product clip starts with the problem, the transformation or the detail that makes the product different.",
            "UGC and creator footage bring a second challenge: the framing and captions have to stay clean enough to sit next to paid creative.",
          ],
        },
        {
          heading: "What RelatiV does differently",
          paragraphs: [
            "RelatiV looks for the moment where the product is actually understood, then gives it a clean vertical frame and timed captions. The taste profile can favor demo, testimonial or founder-led storytelling.",
            "That produces a batch of cuts a growth team can test across organic and paid, without rebuilding each one from the raw file.",
          ],
        },
        {
          heading: "The volume math",
          paragraphs: [
            "A 10–15 minute product video typically yields 4–8 base clips. Twenty products a month is 80–160 clips — enough to keep a catalog moving through the feed.",
            "Pro covers 300 base clips and 60-minute sources. Max covers 1,000 clips and 90-minute sources for a larger catalog or creator program.",
          ],
        },
      ],
      math: [
        { value: "~6", label: "clips from a 10–15 min product video" },
        { value: "~120", label: "clips from twenty products" },
        { value: "300", label: "base clips included on Pro" },
      ],
      plan: "Pro fits a catalog cadence; Max if creator footage is the main source.",
      planCopy:
        "Pro covers 300 base clips and 60-minute sources. Max adds volume, 90-minute sources and a second active job for launch weeks.",
    },
    comparison: {
      title: "The e-commerce clipper shortlist",
      intro:
        "How RelatiV compares with the tools growth teams use for product-led short-form.",
      rows: comparisonRows("Product-detail short clips"),
    },
    seo: {
      title: "Clip a product — RelatiV for e-commerce",
      description:
        "Turn product demos, UGC and founder footage into short, shoppable clips with captions and vertical framing. Start with 2 free clips.",
    },
  },
];

export function getUseCase(slug: string): UseCase | undefined {
  return USE_CASES.find((useCase) => useCase.slug === slug);
}
