// Shared pure-2D Faceless Story contract (zero Three.js / WebGL).
// Separated strictly from Talking Head edits (/edit/talking-head).
// Credit constants mirror backend/services/entitlements.py.

export type FacelessStyle =
  | "noir_thriller"
  | "cutaway_explainer"
  | "editorial_collage"
  | "xperiment_diary";

export type FacelessNiche =
  | "crime_heist"
  | "mystery"
  | "business_money"
  | "science_body"
  | "survival"
  | "history"
  | "psychology"
  | "tech"
  | "xperiment_diary";

export type FacelessGoal = "max_views" | "comments" | "shares" | "authority";

export type FacelessEndingType = "cliffhanger_ab" | "standalone_twist";

export type FacelessImageTier = "standard" | "budget" | "byo";

export type FrameFocus = "center" | "top" | "bottom" | "left" | "right";

export type FrameMotion =
  | "push_in"
  | "pull_out"
  | "pan_left"
  | "pan_right"
  | "drift_up"
  | "punch_in";

export type OverlayKind = "stamp" | "stat" | "pointer" | "quote";

export interface FrameCrop {
  x: number; // 0..1 normalized center X
  y: number; // 0..1 normalized center Y
  scale: number; // 1.0 = wide, 1.3..1.7 = detail punch-in
}

export interface OverlayBadge {
  kind: OverlayKind;
  label: string;
  detail?: string;
  targetX?: number; // 0..1 for pointer callouts (Zack D. style)
  targetY?: number; // 0..1
}

export interface ChoiceCard {
  prompt: string;
  optionA: string;
  optionB: string;
  cta?: string;
}

export interface VisualBible {
  styleName: string;
  artDirection: string;
  palette: {
    bg: string;
    secondary: string;
    accent: string;
    highlight: string;
    text: string;
  };
  lighting: string;
  characterAnchor?: string;
  lens: string;
  negativeRules: string;
}

export interface KeyframeSpec {
  id: string; // "k1".."k7"
  label: string;
  prompt: string;
  subject: string;
  mood: string;
  defaultFocus?: FrameFocus;
}

export interface StoryboardBeat {
  id: string; // "b1".."b14"
  frameId: string; // references KeyframeSpec.id
  text: string; // exact spoken segment matching script order
  camera: FrameMotion;
  isPunchIn: boolean;
  focus: FrameFocus;
  crop: FrameCrop;
  overlay?: OverlayBadge;
  sfx?: "whoosh" | "hit" | "paper" | "tick" | "shutter" | "click" | "rise" | "pop";
}

export interface FacelessCostEstimate {
  llmUsd: number;
  imagesUsd: number;
  ttsUsd: number;
  renderUsd: number;
  totalUsd: number;
  credits: number;
  imageTier: FacelessImageTier;
  imageModel: string;
}

export interface FacelessStoryPlan {
  version: 2;
  style: FacelessStyle;
  legacyMode: string;
  title: string;
  niche: FacelessNiche;
  goal: FacelessGoal;
  endingType: FacelessEndingType;
  language: string;
  partNumber: number;
  winningAngle: string;
  hookType: string;
  script: string;
  visualBible: VisualBible;
  keyframes: KeyframeSpec[];
  beats: StoryboardBeat[];
  choiceCard?: ChoiceCard;
  antiSlopIssues: string[];
  fallback: boolean;
  provider: string;
  model: string;
  costEstimate: FacelessCostEstimate;
}

export interface FacelessStoryboard {
  plan: FacelessStoryPlan;
  frames: Record<string, string>; // frameId -> safe data:image/* URI
  frameMeta?: Record<
    string,
    {
      model: string;
      costUsd: number;
      cached: boolean;
      fallback: boolean;
      promptHash?: string;
    }
  >;
  wordStarts?: number[];
  duration?: number;
  voiceProvider?: string;
}

export interface FacelessShotTiming {
  beatId: string;
  frameId: string;
  start: number;
  end: number;
  text: string;
  camera: FrameMotion;
  isPunchIn: boolean;
  focus: FrameFocus;
  crop: FrameCrop;
  overlay?: OverlayBadge;
  choiceCard?: ChoiceCard;
  sfx?: StoryboardBeat["sfx"];
  words: Array<{ text: string; start: number; end: number }>;
}

export const FACELESS_CREDITS = {
  scriptOnly: 100,
  budgetStory: 200,
  standardStory: 500,
  redrawSchnell: 30,
  redrawKlein: 100,
} as const;

export const FACELESS_IMAGE_MODELS: Record<
  FacelessImageTier,
  {
    id: string;
    label: string;
    badge: string;
    description: string;
    costPerImageUsd: number;
    storyCredits: number;
    redrawCredits: number;
  }
> = {
  standard: {
    id: "black-forest-labs/flux.2-klein-4b",
    label: "Standard · FLUX.2 Klein",
    badge: "Best quality",
    description: "Sharp, consistent 9:16 2D stills via OpenRouter.",
    costPerImageUsd: 0.0145,
    storyCredits: FACELESS_CREDITS.standardStory,
    redrawCredits: FACELESS_CREDITS.redrawKlein,
  },
  budget: {
    id: "black-forest-labs/flux.1-schnell",
    label: "Budget · FLUX.1 Schnell",
    badge: "Lowest cost",
    description: "Fast draft stills for high-volume testing.",
    costPerImageUsd: 0.003,
    storyCredits: FACELESS_CREDITS.budgetStory,
    redrawCredits: FACELESS_CREDITS.redrawSchnell,
  },
  byo: {
    id: "none",
    label: "Graphic cards only",
    badge: "$0 images",
    description: "Skip AI images and render stylized 2D graphic cards.",
    costPerImageUsd: 0,
    storyCredits: FACELESS_CREDITS.scriptOnly,
    redrawCredits: 0,
  },
};

export const FACELESS_STYLES: Record<
  FacelessStyle,
  {
    id: FacelessStyle;
    label: string;
    short: string;
    reference: string;
    tagline: string;
    description: string;
    legacyMode: string;
    defaultEnding: FacelessEndingType;
    defaultNiche: FacelessNiche;
    defaultOverlay: OverlayKind;
    defaultSfx: ReadonlyArray<NonNullable<StoryboardBeat["sfx"]>>;
    palette: VisualBible["palette"];
    artDirection: string;
    lighting: string;
    lens: string;
  }
> = {
  noir_thriller: {
    id: "noir_thriller",
    label: "Noir Thriller",
    short: "@saveo.house style",
    reference: "2nd-person story + A/B cliffhanger",
    tagline: "Moody 2D graphic-novel suspense with A/B cliffhanger",
    description:
      "Moody 2D graphic novel stills, film grain, time stamps, and a comment-vote ending.",
    legacyMode: "parallax_story",
    defaultEnding: "cliffhanger_ab",
    defaultNiche: "crime_heist",
    defaultOverlay: "stamp",
    defaultSfx: ["hit", "shutter", "whoosh"],
    palette: {
      bg: "#090D16",
      secondary: "#151D2E",
      accent: "#E6392F",
      highlight: "#F4C95D",
      text: "#F8F6F1",
    },
    artDirection:
      "2D graphic novel illustration, moody noir comic ink lines, atmospheric chiaroscuro, painterly flat shading, cohesive series look, vertical 9:16 composition, no text in image",
    lighting: "hard sodium streetlight and cool midnight rim light, deep shadows",
    lens: "cinematic 35mm storytelling framing with negative space near bottom third for captions",
  },
  cutaway_explainer: {
    id: "cutaway_explainer",
    label: "Cutaway Explainer",
    short: "Zack D. look (2D stills)",
    reference: "Cause-and-effect + callout labels",
    tagline: "Pure-2D stylized cutaway stills with pointer callouts",
    description:
      "Clean stylized 3D-look cutaway stills animated in pure 2D with pointer callouts. Zero WebGL.",
    legacyMode: "3d_explainer",
    defaultEnding: "standalone_twist",
    defaultNiche: "science_body",
    defaultOverlay: "pointer",
    defaultSfx: ["click", "pop", "whoosh"],
    palette: {
      bg: "#0F1D32",
      secondary: "#1B3152",
      accent: "#3B82F6",
      highlight: "#A3E635",
      text: "#FFFFFF",
    },
    artDirection:
      "stylized 3D Blender Pixar cutaway illustration rendered as a crisp still frame, matte clay and satin plastic shaders, clean anatomical or mechanical cross-section, educational visual clarity, vertical 9:16, no text or labels baked into image",
    lighting: "soft bright studio three-point lighting with crisp rim light on neutral gradient backdrop",
    lens: "clean isometric or macro cutaway framing with generous margin for 2D pointer callouts",
  },
  editorial_collage: {
    id: "editorial_collage",
    label: "Editorial Collage",
    short: "Business & history",
    reference: "Paper cutout + big stat callouts",
    tagline: "Warm newsprint cutouts with bold stat breakdowns",
    description:
      "Warm newsprint paper-cutout stills with highlighter reveals and sharp money breakdowns.",
    legacyMode: "editorial_collage",
    defaultEnding: "standalone_twist",
    defaultNiche: "business_money",
    defaultOverlay: "stat",
    defaultSfx: ["paper", "hit", "tick"],
    palette: {
      bg: "#F5EFE0",
      secondary: "#E6DEC8",
      accent: "#2546D8",
      highlight: "#FFE537",
      text: "#141519",
    },
    artDirection:
      "flat 2D editorial collage illustration, textured cream paper cutout aesthetic, bold ink contours, limited halftone print palette with royal blue and warm yellow accents, magazine art direction, vertical 9:16, no text in image",
    lighting: "even flat editorial print lighting with crisp cutout drop shadows",
    lens: "balanced poster-style composition with clear central subject and uncluttered lower third",
  },
  xperiment_diary: {
    id: "xperiment_diary",
    label: "XPERIMENT · Hostel Diary",
    short: "1st-person flash diary",
    reference: "Xerox monochrome grain + late-night founder log",
    tagline: "Raw dark-grain 1st-person hostel & founder diary",
    description:
      "Raw dark-grain 1st-person hostel & founder diary with stark flash shadows, xerox highlights, and amber lamp glints.",
    legacyMode: "parallax_story",
    defaultEnding: "standalone_twist",
    defaultNiche: "xperiment_diary",
    defaultOverlay: "stamp",
    defaultSfx: ["shutter", "hit", "tick", "rise"],
    palette: {
      bg: "#0E0F12",
      secondary: "#1D2028",
      accent: "#E8A849",
      highlight: "#F2EFE9",
      text: "#F2EFE9",
    },
    artDirection:
      "raw high-contrast 2D dark-grain flash illustration, stark xerox monochrome shadows, clipped flash highlights, late-night hostel room, cluttered desk, and concrete hallway atmosphere, subtle amber accent LED and lamp glint, vertical 9:16 composition, no text in image",
    lighting:
      "harsh direct flash with crushed dark-grain monochrome shadows and a subtle warm amber LED or desk lamp glint",
    lens: "raw 28mm 1st-person handheld diary framing with clean negative space near bottom third for captions",
  },
};

export const FACELESS_NICHES: Array<{ id: FacelessNiche; label: string }> = [
  { id: "crime_heist", label: "Crime & Heist" },
  { id: "mystery", label: "Mystery" },
  { id: "business_money", label: "Business & Money" },
  { id: "science_body", label: "Science & Body" },
  { id: "survival", label: "Survival" },
  { id: "history", label: "History" },
  { id: "psychology", label: "Psychology" },
  { id: "tech", label: "Tech" },
  { id: "xperiment_diary", label: "XPERIMENT · Hostel Diary" },
];

export const FACELESS_GOALS: Array<{ id: FacelessGoal; label: string }> = [
  { id: "max_views", label: "Max views" },
  { id: "comments", label: "Comments" },
  { id: "shares", label: "Shares" },
  { id: "authority", label: "Authority" },
];

export const BANNED_OPENERS = [
  "have you ever wondered",
  "have you ever",
  "imagine a world",
  "imagine if",
  "did you know",
  "let's dive in",
  "lets dive in",
  "in this video",
  "in today's video",
  "in todays video",
  "today we're talking about",
  "today we are talking about",
  "here's why",
  "heres why",
  "and here's the crazy part",
  "hey guys",
  "welcome back",
] as const;

export const LEGACY_MODE_TO_STYLE: Record<string, FacelessStyle> = {
  noir_thriller: "noir_thriller",
  cutaway_explainer: "cutaway_explainer",
  editorial_collage: "editorial_collage",
  xperiment_diary: "xperiment_diary",
  xperiment: "xperiment_diary",
  hostel_diary: "xperiment_diary",
  "3d_explainer": "cutaway_explainer",
  roblox_story: "noir_thriller",
  parallax_story: "noir_thriller",
  map_explainer: "editorial_collage",
};

export function normalizeFacelessStyle(raw?: string | null): FacelessStyle {
  const key = (raw ?? "").trim().toLowerCase();
  return LEGACY_MODE_TO_STYLE[key] ?? "noir_thriller";
}

export function normalizeImageTier(raw?: string | null): FacelessImageTier {
  const key = (raw ?? "").trim().toLowerCase();
  if (key === "budget" || key === "schnell") return "budget";
  if (key === "byo" || key === "none") return "byo";
  return "standard";
}

export function wordList(text: string): string[] {
  return text.trim().split(/\s+/).filter(Boolean);
}

export function checkScriptAntiSlop(script: string): {
  ok: boolean;
  issues: string[];
  wordCount: number;
} {
  const cleaned = script.trim();
  const words = wordList(cleaned);
  const issues: string[] = [];
  if (words.length < 45) {
    issues.push(`Script is short (${words.length} words; target 85-145 for a 35-60s reel).`);
  } else if (words.length > 175) {
    issues.push(`Script is long (${words.length} words; keep under 155 for tight retention).`);
  }
  const lower = cleaned.toLowerCase();
  for (const opener of BANNED_OPENERS) {
    if (lower.startsWith(opener)) {
      issues.push(`Banned cliché opener: "${opener}". Drop straight into the scene.`);
      break;
    }
  }
  const sentences = cleaned
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const longSentences = sentences.filter((s) => wordList(s).length > 22);
  if (longSentences.length > 1) {
    issues.push("Break long sentences under 15-18 words so voiceover hits harder.");
  }
  return { ok: issues.length === 0, issues, wordCount: words.length };
}

export function estimateStoryCost(input: {
  imageTier: FacelessImageTier;
  keyframeCount?: number;
  paidTts?: boolean;
  redraws?: number;
  llmRetries?: number;
}): FacelessCostEstimate {
  const tier = FACELESS_IMAGE_MODELS[input.imageTier];
  const count = input.imageTier === "byo" ? 0 : Math.max(0, Math.min(8, input.keyframeCount ?? 6));
  const retries = Math.max(0, input.llmRetries ?? 0);
  // JarvisLabs deepseek-v4.1-flash-1214: $0.07/M in, $0.49/M out (~4k in + 2.5k out)
  const llmUsd = round4(0.0015 + retries * 0.0012);
  const imagesUsd = round4((count + Math.max(0, input.redraws ?? 0)) * tier.costPerImageUsd);
  const ttsUsd = input.paidTts ? 0.015 : 0;
  const renderUsd = 0; // Browser-first MediaBunny/WebCodecs
  const totalUsd = round4(llmUsd + imagesUsd + ttsUsd + renderUsd);
  const credits =
    tier.storyCredits + Math.max(0, input.redraws ?? 0) * tier.redrawCredits;
  return {
    llmUsd,
    imagesUsd,
    ttsUsd,
    renderUsd,
    totalUsd,
    credits,
    imageTier: input.imageTier,
    imageModel: tier.id,
  };
}

function round4(n: number): number {
  return Math.round(n * 10000) / 10000;
}

export function cropForFocus(focus: FrameFocus, punchIn: boolean): FrameCrop {
  const scale = punchIn ? 1.42 : 1.04;
  switch (focus) {
    case "top":
      return { x: 0.5, y: punchIn ? 0.3 : 0.42, scale };
    case "bottom":
      return { x: 0.5, y: punchIn ? 0.68 : 0.56, scale };
    case "left":
      return { x: punchIn ? 0.34 : 0.44, y: 0.48, scale };
    case "right":
      return { x: punchIn ? 0.66 : 0.56, y: 0.48, scale };
    default:
      return { x: 0.5, y: 0.46, scale };
  }
}

export function defaultVisualBible(style: FacelessStyle, custom?: Partial<VisualBible>): VisualBible {
  const preset = FACELESS_STYLES[style];
  return {
    styleName: custom?.styleName?.trim() || preset.label,
    artDirection: custom?.artDirection?.trim() || preset.artDirection,
    palette: {
      bg: safeHex(custom?.palette?.bg, preset.palette.bg),
      secondary: safeHex(custom?.palette?.secondary, preset.palette.secondary),
      accent: safeHex(custom?.palette?.accent, preset.palette.accent),
      highlight: safeHex(custom?.palette?.highlight, preset.palette.highlight),
      text: safeHex(custom?.palette?.text, preset.palette.text),
    },
    lighting: custom?.lighting?.trim() || preset.lighting,
    characterAnchor: custom?.characterAnchor?.trim() || undefined,
    lens: custom?.lens?.trim() || preset.lens,
    negativeRules:
      custom?.negativeRules?.trim() ||
      "no text, no watermarks, no captions, no speech bubbles, no deformed hands, no blurry artifacts",
  };
}

function safeHex(val: string | undefined, fallback: string): string {
  return typeof val === "string" && /^#[0-9a-fA-F]{6}$/.test(val.trim()) ? val.trim() : fallback;
}

export function buildKeyframePrompt(bible: VisualBible, keyframe: KeyframeSpec): string {
  const parts = [
    bible.artDirection,
    bible.characterAnchor ? `Continuity: ${bible.characterAnchor}` : "",
    `Scene: ${keyframe.prompt.trim()}`,
    `Mood: ${keyframe.mood.trim()}`,
    `Lighting: ${bible.lighting}`,
    `Framing: ${bible.lens}`,
    `Color palette anchors: ${bible.palette.bg}, ${bible.palette.secondary}, ${bible.palette.accent}, ${bible.palette.highlight}`,
    `Avoid: ${bible.negativeRules}`,
  ];
  return parts.filter(Boolean).join(". ");
}

function splitScriptIntoBeats(script: string, targetBeats: number): string[] {
  const sentences = script
    .trim()
    .split(/(?<=[.!?])\s+|\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (!sentences.length) return [];
  const chunks: string[] = [];
  for (const s of sentences) {
    const words = wordList(s);
    if (words.length <= 12) {
      chunks.push(s);
    } else {
      const mid = Math.ceil(words.length / 2);
      chunks.push(words.slice(0, mid).join(" "), words.slice(mid).join(" "));
    }
  }
  while (chunks.length > targetBeats && chunks.length > 2) {
    // Merge shortest adjacent pair
    let best = 0;
    let bestLen = Infinity;
    for (let i = 0; i < chunks.length - 1; i++) {
      const len = wordList(chunks[i]).length + wordList(chunks[i + 1]).length;
      if (len < bestLen) {
        bestLen = len;
        best = i;
      }
    }
    chunks.splice(best, 2, `${chunks[best]} ${chunks[best + 1]}`);
  }
  // Ensure even unpunctuated narration can use the full set of stills.
  while (chunks.length < targetBeats) {
    const lengths = chunks.map((chunk) => wordList(chunk).length);
    const longest = Math.max(...lengths);
    if (longest < 2) break;
    const index = lengths.indexOf(longest);
    const words = wordList(chunks[index]);
    const mid = Math.ceil(longest / 2);
    chunks.splice(index, 1, words.slice(0, mid).join(" "), words.slice(mid).join(" "));
  }
  return chunks;
}

export function buildFallbackStoryPlan(input: {
  topic?: string;
  script?: string;
  style?: FacelessStyle;
  niche?: FacelessNiche;
  goal?: FacelessGoal;
  endingType?: FacelessEndingType;
  language?: string;
  partNumber?: number;
  previousChoice?: string;
  imageTier?: FacelessImageTier;
  keyframeCount?: number;
  reason?: string;
}): FacelessStoryPlan {
  const style = input.style ?? "noir_thriller";
  const niche = input.niche ?? FACELESS_STYLES[style].defaultNiche;
  const goal = input.goal ?? "max_views";
  const endingType = input.endingType ?? FACELESS_STYLES[style].defaultEnding;
  const imageTier = input.imageTier ?? "standard";
  const partNumber = Math.max(1, Math.min(99, input.partNumber ?? 1));
  const topic = (input.topic ?? "").trim() || defaultTopicForStyle(style);
  const keyframeCount = Math.max(5, Math.min(7, input.keyframeCount ?? 6));

  let script = (input.script ?? "").trim();
  if (!script) {
    const prev = input.previousChoice?.trim();
    const cont = prev ? `You chose ${prev}. Now ` : "";
    if (style === "xperiment_diary") {
      const diaryCont = prev ? `Last night you picked ${prev}. ` : "";
      script =
        `${diaryCont}3:17 AM in hostel bunk 4B, still debugging ${topic}. ` +
        `My roommate sleeps two feet away while my laptop blinks at four percent. ` +
        `Two founders laughed at this build last week, and my bank app shows eighty dollars. ` +
        `Tonight three strangers signed up anyway and hit a wall on the export screen. ` +
        `I stripped out every gimmick, rewrote the core loop, and pushed a raw fix. ` +
        `At 4:09 AM, the amber status light finally holds steady across the desk. ` +
        `No investors, no studio, just one late shift that proves we are still alive.`;
    } else if (style === "cutaway_explainer") {
      script =
        `${cont}the second ${topic} hits its limit, pressure builds behind a thin wall. ` +
        `First, heat spreads outward three times faster than the outer shell can vent. ` +
        `Next, microscopic stress lines connect along the weakest seam. ` +
        `That tiny gap turns quiet tension into a chain reaction in under two seconds. ` +
        `Everyone watches the surface, but the failure starts buried inside where you cannot see it. ` +
        `Fix the seal early, and the whole system holds ten times longer.`;
    } else if (style === "editorial_collage") {
      script =
        `${cont}most people miss the single number behind ${topic}. ` +
        `On paper, revenue doubles every quarter while cash quietly disappears. ` +
        `Every new customer looks profitable until shipping, returns, and ads hit thirty days later. ` +
        `The founders celebrate the chart. Their bank account tells the opposite story. ` +
        `One tiny pricing tweak flips negative cash flow into real profit overnight. ` +
        `Growth gets applause. Margin keeps the doors open.`;
    } else {
      script =
        `${cont}you open the locker tied to ${topic}. Inside sits an unmarked case and a ticking receipt. ` +
        `The guard logs every badge at 2:14 AM, so you have ninety seconds before the cameras loop. ` +
        `Your phone buzzes from an unknown number: leave the case and walk straight to Exit B. ` +
        `Then you check the tag. Your own signature is already on the claim slip. ` +
        `Footsteps stop outside the steel door. ` +
        `Take the case and run, or lock it back and wait?`;
    }
  }

  const bible = defaultVisualBible(style);
  const beatTexts = splitScriptIntoBeats(script, keyframeCount * 2);
  const focuses: FrameFocus[] = ["center", "top", "left", "right", "bottom", "center", "top"];
  const diarySettings = [
    "cramped late-night hostel bunk and flickering laptop screen",
    "cluttered dorm desk with tangled cables and amber desk lamp glint",
    "stark concrete hostel hallway under harsh flash shadows",
    "close-up hands typing on scuffed keyboard in monochrome xerox grain",
    "steaming paper cup beside terminal logs at 4 AM",
    "empty stairwell door ajar into quiet pre-dawn street",
    "notebook margin with crossed-out launch checklist under warm LED",
  ];
  const keyframes: KeyframeSpec[] = Array.from({ length: keyframeCount }, (_, i) => {
    const sample = beatTexts[Math.min(beatTexts.length - 1, i * 2)] ?? topic;
    return {
      id: `k${i + 1}`,
      label: style === "xperiment_diary" ? `Log ${String(i + 1).padStart(2, "0")}` : `Scene ${i + 1}`,
      prompt:
        style === "xperiment_diary"
          ? `1st-person raw flash frame in a ${diarySettings[i % diarySettings.length]} depicting: ${sample.slice(0, 110)}`
          : `Visual depicting: ${sample.slice(0, 120)}`,
      subject: topic.slice(0, 80),
      mood:
        style === "xperiment_diary"
          ? "raw late-night flash grain intensity"
          : style === "cutaway_explainer"
            ? "crisp educational tension"
            : style === "editorial_collage"
              ? "sharp analytical contrast"
              : "tense atmospheric suspense",
      defaultFocus: focuses[i % focuses.length],
    };
  });

  const wideMoves: FrameMotion[] = ["push_in", "pan_right", "drift_up", "pan_left", "pull_out"];
  const beats: StoryboardBeat[] = beatTexts.map((text, idx) => {
    const frameIndex = Math.min(keyframes.length - 1, Math.floor(idx / 2));
    const isPunchIn = idx % 2 === 1;
    const focus = keyframes[frameIndex].defaultFocus ?? "center";
    const numberMatch = text.match(/\b\d+(?:[.,:]\d+)?%?\b/);
    const overlay: OverlayBadge | undefined =
      idx === 0
        ? {
            kind: "stamp",
            label:
              style === "xperiment_diary"
                ? partNumber > 1
                  ? `XPERIMENT · LOG ${String(partNumber).padStart(2, "0")}`
                  : "03:17 AM · BUNK 4B"
                : partNumber > 1
                  ? `PART ${partNumber}`
                  : style === "noir_thriller"
                    ? "02:14 AM · FILE 01"
                    : style === "cutaway_explainer"
                      ? "STEP 01"
                      : "BREAKDOWN",
          }
        : style === "cutaway_explainer" && idx % 3 === 1
          ? {
              kind: "pointer",
              label: `PHASE ${Math.floor(idx / 2) + 1}`,
              detail: text.split(/\s+/).slice(0, 3).join(" "),
              targetX: 0.52,
              targetY: 0.44,
            }
          : style === "xperiment_diary" && idx === beatTexts.length - 1
            ? {
                kind: "stamp",
                label: "04:09 AM · LIVE BUILD",
              }
            : numberMatch
              ? { kind: "stat", label: numberMatch[0], detail: topic.slice(0, 26) }
              : undefined;
    const beatSfx: StoryboardBeat["sfx"] =
      style === "xperiment_diary"
        ? idx === 0
          ? "hit"
          : idx === beatTexts.length - 1
            ? "rise"
            : isPunchIn
              ? "shutter"
              : "tick"
        : idx === 0
          ? "hit"
          : isPunchIn
            ? style === "editorial_collage"
              ? "paper"
              : "shutter"
            : "whoosh";
    return {
      id: `b${idx + 1}`,
      frameId: keyframes[frameIndex].id,
      text,
      camera: isPunchIn ? "punch_in" : wideMoves[frameIndex % wideMoves.length],
      isPunchIn,
      focus,
      crop: cropForFocus(focus, isPunchIn),
      overlay,
      sfx: beatSfx,
    };
  });

  const choiceCard: ChoiceCard | undefined =
    endingType === "cliffhanger_ab"
      ? {
          prompt: "What happens next?",
          optionA: "TAKE IT & RUN",
          optionB: "LOCK IT & WAIT",
          cta: "Comment A or B for Part " + (partNumber + 1),
        }
      : undefined;

  const quality = checkScriptAntiSlop(script);
  return {
    version: 2,
    style,
    legacyMode: FACELESS_STYLES[style].legacyMode,
    title: topic.slice(0, 60),
    niche,
    goal,
    endingType,
    language: (input.language ?? "en").trim() || "en",
    partNumber,
    winningAngle:
      input.reason ||
      (style === "xperiment_diary"
        ? "Unfiltered 3 AM founder hostel dispatch with raw proof"
        : "Cold open stakes with escalating tension"),
    hookType: style === "xperiment_diary" ? "time_stamped_diary" : "mid_action",
    script,
    visualBible: bible,
    keyframes,
    beats,
    choiceCard,
    antiSlopIssues: quality.issues,
    fallback: true,
    provider: "local_fallback",
    model: "deterministic",
    costEstimate: estimateStoryCost({ imageTier, keyframeCount }),
  };
}

function defaultTopicForStyle(style: FacelessStyle): string {
  if (style === "xperiment_diary") return "shipping v1 from hostel bunk 4B";
  if (style === "cutaway_explainer") return "what happens when a phone battery swells";
  if (style === "editorial_collage") return "why free trials make millions";
  return "the wrong suitcase at Belt 4";
}

function safeFocus(val: unknown): FrameFocus {
  return val === "top" || val === "bottom" || val === "left" || val === "right" ? val : "center";
}

function safeMotion(val: unknown, isPunchIn: boolean): FrameMotion {
  if (
    val === "push_in" ||
    val === "pull_out" ||
    val === "pan_left" ||
    val === "pan_right" ||
    val === "drift_up" ||
    val === "punch_in"
  ) {
    return val;
  }
  return isPunchIn ? "punch_in" : "push_in";
}

function safeSfx(val: unknown): StoryboardBeat["sfx"] {
  if (
    val === "whoosh" ||
    val === "hit" ||
    val === "paper" ||
    val === "tick" ||
    val === "shutter" ||
    val === "click" ||
    val === "rise" ||
    val === "pop"
  ) {
    return val;
  }
  return undefined;
}

export function parseFacelessStoryPlan(
  raw: unknown,
  options: {
    style: FacelessStyle;
    niche: FacelessNiche;
    goal: FacelessGoal;
    endingType: FacelessEndingType;
    language: string;
    partNumber: number;
    imageTier: FacelessImageTier;
    lockedScript?: string;
    model: string;
    provider: string;
  },
): FacelessStoryPlan | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const script =
    options.lockedScript?.trim() ||
    (typeof obj.script === "string" ? obj.script.trim() : "");
  if (script.length > 3200 || script.includes("\0") || wordList(script).length < 4 || wordList(script).length > 360)
    return null;

  const bibleRaw =
    obj.visual_bible && typeof obj.visual_bible === "object"
      ? (obj.visual_bible as Record<string, unknown>)
      : obj.visualBible && typeof obj.visualBible === "object"
        ? (obj.visualBible as Record<string, unknown>)
        : {};
  const visualBible = defaultVisualBible(options.style, {
    styleName: typeof bibleRaw.style_name === "string" ? bibleRaw.style_name : (bibleRaw.styleName as string | undefined),
    artDirection: typeof bibleRaw.art_direction === "string" ? bibleRaw.art_direction : (bibleRaw.artDirection as string | undefined),
    lighting: typeof bibleRaw.lighting === "string" ? bibleRaw.lighting : undefined,
    characterAnchor: typeof bibleRaw.character_anchor === "string" ? bibleRaw.character_anchor : (bibleRaw.characterAnchor as string | undefined),
    lens: typeof bibleRaw.lens === "string" ? bibleRaw.lens : undefined,
    negativeRules: typeof bibleRaw.negative_rules === "string" ? bibleRaw.negative_rules : (bibleRaw.negativeRules as string | undefined),
    palette:
      bibleRaw.palette && typeof bibleRaw.palette === "object"
        ? (bibleRaw.palette as VisualBible["palette"])
        : undefined,
  });

  const rawFrames = Array.isArray(obj.keyframes) ? obj.keyframes : [];
  const keyframes: KeyframeSpec[] = rawFrames
    .slice(0, 7)
    .map((entry, idx): KeyframeSpec | null => {
      const f = (entry && typeof entry === "object" ? entry : {}) as Record<string, unknown>;
      const prompt = typeof f.prompt === "string" ? f.prompt.trim() : "";
      if (!prompt) return null;
      return {
        id: typeof f.id === "string" && /^k[1-9]\d?$/.test(f.id) ? f.id : `k${idx + 1}`,
        label: typeof f.label === "string" && f.label.trim() ? f.label.trim().slice(0, 48) : `Scene ${idx + 1}`,
        prompt: prompt.slice(0, 700),
        subject: typeof f.subject === "string" ? f.subject.trim().slice(0, 120) : "",
        mood: typeof f.mood === "string" ? f.mood.trim().slice(0, 80) : "dramatic",
        defaultFocus: safeFocus(f.default_focus ?? f.defaultFocus),
      };
    })
    .filter((k): k is KeyframeSpec => k !== null);

  if (keyframes.length < 3) return null;
  const frameIds = new Set(keyframes.map((k) => k.id));
  // Frames and redraws share an ID-keyed image map. Reject ambiguous IDs.
  if (frameIds.size !== keyframes.length ||
      new Set(keyframes.map((frame) => frame.prompt.toLowerCase().replace(/\s+/g, " "))).size !== keyframes.length)
    return null;

  const rawBeats = Array.isArray(obj.beats) ? obj.beats : [];
  let beats: StoryboardBeat[] = rawBeats
    .slice(0, 16)
    .map((entry, idx): StoryboardBeat | null => {
      const b = (entry && typeof entry === "object" ? entry : {}) as Record<string, unknown>;
      const text = typeof b.text === "string" ? b.text.trim() : "";
      if (!text) return null;
      const requestedId = typeof b.frame_id === "string" ? b.frame_id : typeof b.frameId === "string" ? b.frameId : "";
      const frameId = frameIds.has(requestedId)
        ? requestedId
        : keyframes[Math.min(keyframes.length - 1, Math.floor(idx / 2))].id;
      const isPunchIn =
        typeof b.is_punch_in === "boolean"
          ? b.is_punch_in
          : typeof b.isPunchIn === "boolean"
            ? b.isPunchIn
            : idx % 2 === 1;
      const focus = safeFocus(b.focus);
      const rawOverlay = b.overlay && typeof b.overlay === "object" ? (b.overlay as Record<string, unknown>) : null;
      const overlay: OverlayBadge | undefined =
        rawOverlay && typeof rawOverlay.label === "string" && rawOverlay.label.trim()
          ? {
              kind:
                rawOverlay.kind === "stat" ||
                rawOverlay.kind === "pointer" ||
                rawOverlay.kind === "quote"
                  ? rawOverlay.kind
                  : "stamp",
              label: rawOverlay.label.trim().slice(0, 36),
              detail:
                typeof rawOverlay.detail === "string" && rawOverlay.detail.trim()
                  ? rawOverlay.detail.trim().slice(0, 48)
                  : undefined,
              targetX:
                typeof rawOverlay.target_x === "number"
                  ? clamp01(rawOverlay.target_x)
                  : typeof rawOverlay.targetX === "number"
                    ? clamp01(rawOverlay.targetX)
                    : undefined,
              targetY:
                typeof rawOverlay.target_y === "number"
                  ? clamp01(rawOverlay.target_y)
                  : typeof rawOverlay.targetY === "number"
                    ? clamp01(rawOverlay.targetY)
                    : undefined,
            }
          : undefined;
      return {
        id: typeof b.id === "string" && b.id.trim() ? b.id.trim() : `b${idx + 1}`,
        frameId,
        text,
        camera: safeMotion(b.camera, isPunchIn),
        isPunchIn,
        focus,
        crop: cropForFocus(focus, isPunchIn),
        overlay,
        sfx: safeSfx(b.sfx),
      };
    })
    .filter((b): b is StoryboardBeat => b !== null);

  // Narration is authoritative. Repair missing, repeated or rewritten lines
  // locally before timing captions so the audio and displayed words agree.
  const spoken = wordList(script);
  if (beats.length < 3 || wordList(beats.map((beat) => beat.text).join(" ")).join(" ") !== spoken.join(" ")) {
    const oldBeats = beats;
    beats = splitScriptIntoBeats(script, keyframes.length * 2).map((text, idx) => {
      const kf = keyframes[Math.floor(idx * keyframes.length / Math.min(spoken.length, keyframes.length * 2))];
      const isPunchIn = idx % 2 === 1;
      const focus = kf.defaultFocus ?? "center";
      return {
        id: `b${idx + 1}`,
        frameId: kf.id,
        text,
        camera: isPunchIn ? "punch_in" : "push_in",
        isPunchIn,
        focus,
        crop: cropForFocus(focus, isPunchIn),
        overlay: oldBeats[idx]?.text === text ? oldBeats[idx].overlay : undefined,
        sfx: isPunchIn ? "shutter" : "whoosh",
      };
    });
  }

  const rawChoice =
    obj.choice_card && typeof obj.choice_card === "object"
      ? (obj.choice_card as Record<string, unknown>)
      : obj.choiceCard && typeof obj.choiceCard === "object"
        ? (obj.choiceCard as Record<string, unknown>)
        : null;
  const choiceCard: ChoiceCard | undefined =
    options.endingType === "cliffhanger_ab"
      ? {
          prompt:
            rawChoice && typeof rawChoice.prompt === "string" && rawChoice.prompt.trim()
              ? rawChoice.prompt.trim().slice(0, 60)
              : "What would you do?",
          optionA:
            rawChoice && typeof rawChoice.option_a === "string" && rawChoice.option_a.trim()
              ? rawChoice.option_a.trim().slice(0, 28)
              : rawChoice && typeof rawChoice.optionA === "string" && rawChoice.optionA.trim()
                ? rawChoice.optionA.trim().slice(0, 28)
                : "OPTION A",
          optionB:
            rawChoice && typeof rawChoice.option_b === "string" && rawChoice.option_b.trim()
              ? rawChoice.option_b.trim().slice(0, 28)
              : rawChoice && typeof rawChoice.optionB === "string" && rawChoice.optionB.trim()
                ? rawChoice.optionB.trim().slice(0, 28)
                : "OPTION B",
          cta:
            rawChoice && typeof rawChoice.cta === "string" && rawChoice.cta.trim()
              ? rawChoice.cta.trim().slice(0, 60)
              : `Comment A or B for Part ${options.partNumber + 1}`,
        }
      : undefined;

  const quality = checkScriptAntiSlop(script);
  return {
    version: 2,
    style: options.style,
    legacyMode: FACELESS_STYLES[options.style].legacyMode,
    title:
      typeof obj.title === "string" && obj.title.trim()
        ? obj.title.trim().slice(0, 72)
        : "Untitled story",
    niche: options.niche,
    goal: options.goal,
    endingType: options.endingType,
    language: options.language,
    partNumber: options.partNumber,
    winningAngle:
      typeof obj.winning_angle === "string"
        ? obj.winning_angle.trim().slice(0, 140)
        : typeof obj.winningAngle === "string"
          ? obj.winningAngle.trim().slice(0, 140)
          : "High-tension cold open",
    hookType:
      typeof obj.hook_type === "string"
        ? obj.hook_type.trim().slice(0, 60)
        : typeof obj.hookType === "string"
          ? obj.hookType.trim().slice(0, 60)
          : "mid_action",
    script,
    visualBible,
    keyframes,
    beats,
    choiceCard,
    antiSlopIssues: quality.issues,
    fallback: false,
    provider: options.provider,
    model: options.model,
    costEstimate: estimateStoryCost({
      imageTier: options.imageTier,
      keyframeCount: keyframes.length,
    }),
  };
}

function clamp01(n: number): number {
  if (!Number.isFinite(n)) return 0.5;
  return Math.max(0.05, Math.min(0.95, n));
}

export function compileStoryboardTimings(
  plan: FacelessStoryPlan,
  durationSeconds: number,
  wordStarts?: number[],
): FacelessShotTiming[] {
  const safeDuration =
    Number.isFinite(durationSeconds) && durationSeconds > 0
      ? Math.max(0.2, durationSeconds)
      : 30;
  const beats = plan.beats.length ? plan.beats : [];
  if (!beats.length) return [];

  const allWords = beats.flatMap((b) => wordList(b.text));
  const hasValidWordStarts =
    Array.isArray(wordStarts) &&
    wordStarts.length === allWords.length &&
    wordStarts.every((t, i) => Number.isFinite(t) && t >= 0 && t < safeDuration && (i === 0 || t > wordStarts[i - 1]));

  // Build per-word timing array (exact from TTS or character-weighted fallback)
  let wordTimes: Array<{ text: string; start: number; end: number }> = [];
  if (hasValidWordStarts && wordStarts) {
    wordTimes = allWords.map((text, i) => ({
      text,
      start: wordStarts[i],
      end: i + 1 < wordStarts.length ? wordStarts[i + 1] : safeDuration,
    }));
  } else {
    const weights = allWords.map((w) => Math.max(2, w.replace(/[^a-zA-Z0-9]/g, "").length + 1));
    const totalW = weights.reduce((a, b) => a + b, 0) || 1;
    let cursor = 0;
    wordTimes = allWords.map((text, i) => {
      const span = (weights[i] / totalW) * safeDuration;
      const start = cursor;
      const end = i === allWords.length - 1 ? safeDuration : cursor + span;
      cursor = end;
      return { text, start, end };
    });
  }

  let wordCursor = 0;
  let prevStart = 0;
  const drafts = beats.map((beat, idx) => {
    const count = Math.max(1, wordList(beat.text).length);
    const slice = wordTimes.slice(wordCursor, wordCursor + count);
    wordCursor += count;
    const rawStart =
      idx === 0 ? 0 : slice[0]?.start ?? (idx / beats.length) * safeDuration;
    const start =
      idx === 0 ? 0 : Math.max(prevStart, Math.min(safeDuration, rawStart));
    prevStart = start;
    const rawEnd =
      idx === beats.length - 1
        ? safeDuration
        : slice[slice.length - 1]?.end ?? ((idx + 1) / beats.length) * safeDuration;
    return { beat, idx, slice, start, rawEnd };
  });

  return drafts.map(({ beat, idx, slice, start, rawEnd }) => {
    const nextStart =
      idx < drafts.length - 1 ? drafts[idx + 1].start : safeDuration;
    const minEnd = Math.min(nextStart, start + 0.15);
    const end = Math.max(minEnd, Math.min(nextStart, safeDuration, rawEnd));
    return {
      beatId: beat.id,
      frameId: beat.frameId,
      start,
      end,
      text: beat.text,
      camera: beat.camera,
      isPunchIn: beat.isPunchIn,
      focus: beat.focus,
      crop: beat.crop,
      overlay: beat.overlay,
      choiceCard: idx === beats.length - 1 ? plan.choiceCard : undefined,
      sfx: beat.sfx,
      words: slice,
    };
  });
}
