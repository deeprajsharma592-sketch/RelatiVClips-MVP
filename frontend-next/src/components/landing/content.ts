export type ClipCard = {
  id: string;
  image: string;
  title: string;
  duration: string;
  source: string;
  platform: string;
  featured?: boolean;
};

export type SourceCard = {
  id: string;
  image: string;
  kind: string;
  title: string;
  meta: string;
  clips: string[];
};

export type ComparisonRow = {
  feature: string;
  relat: string;
  opus: string;
  klap: string;
};

export type FaqItem = {
  question: string;
  answer: string;
};

// ASTRA SWAP: replace hero.video and hero.poster with the generated film.
export const MEDIA = {
  hero: {
    video: "/relativ-hero-5s.mp4",
    poster: "/relativ-hero-5s-poster.jpg",
    label: "The RelatiV film",
    note: "Astra film slot · replace the src when the cut is ready",
  },
  learns: {
    video: "/relativ-learns-5s.mp4",
    poster: "/relativ-learns-5s-poster.jpg",
  },
  brain: {
    video: "/relativ-brain-5s.mp4",
    poster: "/relativ-brain-5s-poster.jpg",
  },
  sourceA: {
    image: "/relativ-hero-5s-poster.jpg",
  },
  sourceB: {
    image: "/relativ-learns-5s-poster.jpg",
  },
} as const;

export const SOURCES: SourceCard[] = [
  {
    id: "podcast",
    image: MEDIA.sourceA.image,
    kind: "Podcast",
    title: "The founder interview",
    meta: "1h 24m · 2 speakers · 1 upload",
    clips: ["/thumb_r1.jpg", "/thumb_r4.jpg", "/hero-wheel/red-coat-4x5.jpg"],
  },
  {
    id: "interview",
    image: MEDIA.sourceB.image,
    kind: "Interview",
    title: "The creator sit-down",
    meta: "48m · 1 camera · 1 upload",
    clips: ["/thumb_r3.jpg", "/hero-wheel/neon-profile-4x5.jpg", "/hero-wheel/gold-visor-4x5.jpg"],
  },
];

export const CLIPS: ClipCard[] = [
  {
    id: "togi",
    image: "/landing/togi-christmas.jpg",
    title: "The line everyone quotes",
    duration: "0:51",
    source: "Podcast",
    platform: "Shorts",
    featured: true,
  },
  {
    id: "hyperframes",
    image: "/landing/hyperframes.jpg",
    title: "The hook that lands",
    duration: "0:52",
    source: "Interview",
    platform: "Reels",
    featured: true,
  },
  {
    id: "story-turn",
    image: "/thumb_r1.jpg",
    title: "The story turn",
    duration: "0:38",
    source: "Podcast",
    platform: "Shorts",
  },
  {
    id: "quiet-moment",
    image: "/thumb_r4.jpg",
    title: "The quiet moment",
    duration: "0:27",
    source: "Interview",
    platform: "TikTok",
  },
  {
    id: "hot-take",
    image: "/thumb_r3.jpg",
    title: "The hot take",
    duration: "0:33",
    source: "Podcast",
    platform: "Reels",
  },
  {
    id: "payoff",
    image: "/hero-wheel/gold-visor-4x5.jpg",
    title: "The payoff",
    duration: "0:44",
    source: "Interview",
    platform: "Shorts",
  },
  {
    id: "cold-open",
    image: "/hero-wheel/red-coat-4x5.jpg",
    title: "The cold open",
    duration: "0:19",
    source: "Vlog",
    platform: "TikTok",
  },
  {
    id: "reaction",
    image: "/hero-wheel/neon-profile-4x5.jpg",
    title: "The reaction shot",
    duration: "0:31",
    source: "Stream",
    platform: "Reels",
  },
];

export const CLIP_QUEUE = "6 clips ready · 00:41 total · captions included";

export const LOOP_STEPS = [
  {
    id: "see",
    label: "See",
    title: "Watch the whole source",
    body: "Frames, faces, scene changes, on-screen text, and the transcript, read together.",
  },
  {
    id: "cut",
    label: "Cut",
    title: "Find the story arc",
    body: "Hook, turn, and payoff. RelatiV scores whole moments, not isolated punchlines.",
  },
  {
    id: "ship",
    label: "Ship",
    title: "Frame it for the feed",
    body: "Vertical framing, subject-safe captions, and a cut that lands in the first second.",
  },
  {
    id: "learn",
    label: "Learn",
    title: "Take the feedback",
    body: "Keeps, skips, re-cuts, and audience response become the next taste signal.",
  },
] as const;

export const SIGNALS = [
  { label: "Hook strength", value: 86, note: "first 1.5s" },
  { label: "Pacing match", value: 78, note: "your edit rhythm" },
  { label: "Payoff retained", value: 92, note: "story completion" },
  { label: "Voice match", value: 74, note: "word + tone" },
] as const;

export const COMPARISON_ROWS: ComparisonRow[] = [
  {
    feature: "Learns your taste over time",
    relat: "Per creator + audience",
    opus: "Limited public info",
    klap: "Limited public info",
  },
  {
    feature: "Vision-language shot understanding",
    relat: "Frames + audio + text",
    opus: "Transcript-led",
    klap: "Transcript-led",
  },
  {
    feature: "Story-arc selection",
    relat: "Hook → turn → payoff",
    opus: "Hook-led",
    klap: "Hook-led",
  },
  {
    feature: "Captions + vertical reframing",
    relat: "Included",
    opus: "Included",
    klap: "Included",
  },
  {
    feature: "Where your data lives",
    relat: "Your workspace",
    opus: "Per their policy",
    klap: "Per their policy",
  },
];

export const COMPARISON_NOTE =
  "Based on publicly available product information, December 2026. Competitor capabilities change; verify current details on their sites.";

export const FAQ_ITEMS: FaqItem[] = [
  {
    question: "How is RelatiV different from Opus Clip or Klap?",
    answer:
      "Those tools are good at finding a hook. RelatiV is built around a taste model: it learns from your edits, your audience, and your voice, then keeps improving with every clip. The comparison above is our reading of the public product surface, not a verdict on their teams.",
  },
  {
    question: "Does it really learn my taste?",
    answer:
      "Yes. Every keep, skip, re-cut, caption change, and reorder is a signal. RelatiV keeps a per-creator taste profile and uses it to score the next source. You can inspect and reset the profile from your workspace.",
  },
  {
    question: "What can I feed it?",
    answer:
      "YouTube links, podcasts, interviews, streams, and local video files. A 20-minute source typically produces a handful of clips in a few minutes; long sources and premium edits take longer.",
  },
  {
    question: "Do I own the clips?",
    answer:
      "You own the output you create from footage you have the rights to use. RelatiV does not claim ownership of your source or your cuts. Check the plans page for commercial usage details.",
  },
  {
    question: "What does the VLM actually see?",
    answer:
      "Frames sampled across the source: faces, framing, scene cuts, on-screen text, and the relationship between what is said and what is shown. That is how it catches a reaction, a visual punchline, or a moment the transcript alone would miss.",
  },
];

export const HERO = {
  timecode: "00:00",
  marker: "Cold open",
  headline: "Turn any footage into clips that feel like you.",
  deck: "RelatiV watches the whole story, learns what your audience keeps watching, and cuts the moments that sound like you — not a generic highlight reel.",
  primaryCta: "Start creating free",
  secondaryCta: "Watch the film",
} as const;
