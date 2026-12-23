/**
 * Public benchmark protocol. Change STATUS to "published" only after the
 * scorer reports every slot resolved. That flips the page to indexable and
 * is the point where results can be added.
 */
export const BENCHMARK_STATUS: "pilot" | "published" = "pilot";
export const BENCHMARK_UPDATED = "2026-12-23";
export const BENCHMARK_SOURCES = { total: 10, solo: 4, twoPerson: 4, panel: 2 };

export const BENCHMARK_TOOLS = [
  {
    name: "RelatiV",
    plan: "Pro Studio",
    url: "/plans",
    note: "Audience brief and creator taste preferences.",
  },
  {
    name: "Vizard",
    plan: "Clipping",
    url: "https://vizard.ai/pricing",
    note: "Uploaded minutes consume clipping credits.",
  },
  {
    name: "OpusClip",
    plan: "Current published plan",
    url: "https://www.opus.pro/pricing",
    note: "Prompt-based selection and virality scoring.",
  },
  {
    name: "2short.ai",
    plan: "Current published plan",
    url: "https://2short.ai/",
    note: "Active-speaker face tracking.",
  },
  {
    name: "Klap",
    plan: "Where available",
    url: "https://klap.app/",
    note: "Included in the named comparison if access is available.",
  },
] as const;

export const BENCHMARK_METRICS = [
  {
    metric: "Usable clips",
    definition: "How many of the first five suggestions pass all four checks without repair.",
  },
  {
    metric: "Complete-thought rate",
    definition: "Whether a stranger can understand the clip without the full episode.",
  },
  {
    metric: "Caption accuracy",
    definition: "Whether names, numbers and meaning survive transcription.",
  },
  {
    metric: "Speaker framing",
    definition: "Whether the active speaker stays visible through switches and overlap.",
  },
  {
    metric: "Repair time",
    definition: "Measured editor minutes per reviewed clip, including zero.",
  },
  {
    metric: "Cash per usable clip",
    definition: "Money actually spent during the pilot divided by usable clips.",
  },
] as const;

export const BENCHMARK_CHECKS = [
  ["Context", "A stranger can tell what is happening without the full episode."],
  ["Complete thought", "The idea finishes instead of cutting mid-sentence or mid-argument."],
  ["Framing", "The active speaker stays visible in the vertical crop."],
  ["Captions", "No material transcription error changes the meaning."],
] as const;
