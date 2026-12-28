export type Moment = {
  time: number;
  source: number;
  scene: number;
  version: number;
  preview: boolean;
  effect: string;
  projectType: string;
  tier: string;
};
export type Review = Moment & {
  category: string;
  score: number;
  note: string;
  skill: string;
};

export function timestamp(seconds: number) {
  const tenths = Math.round(seconds * 10);
  return (
    Math.floor(tenths / 600) +
    ":" +
    String(Math.floor(tenths / 10) % 60).padStart(2, "0") +
    "." +
    (tenths % 10)
  );
}

export function describeMoment(m: Moment) {
  return `v${m.version}${m.preview ? " preview" : ""} · Scene ${m.scene} · ${timestamp(m.time)} (source ${timestamp(m.source)})`;
}

// Only include explicit review fields. Never serialize the project or chat.
export function reviewText(entries: Review[]) {
  return entries
    .map((r) =>
      [
        describeMoment(r),
        [
          r.skill,
          r.projectType,
          r.effect,
          "Selected Riv " + r.tier.toUpperCase(),
        ]
          .filter(Boolean)
          .join(" · "),
        `${r.category} · ${r.score}/5 — ${r.note}`,
      ].join("\n"),
    )
    .join("\n\n");
}

export const areas = [
  "Overall edit",
  "Hook & story",
  "Pacing",
  "Visual relevance",
  "Motion graphics",
  "Voice & audio",
  "Captions",
  "Riv response",
  "Interface clarity",
  "Export",
  "Bug",
];
export const skills = ["TH1", "TH2", "TH3", "Faceless"];
export type SavedReview = { id: string; review: Review };

export function cleanReview(value: unknown): Review | null {
  if (!value || typeof value !== "object") return null;
  const {
    category,
    skill,
    note,
    score,
    projectType,
    time,
    source,
    scene,
    version,
    effect,
    tier,
    preview,
  } = value as Review;
  if (
    !areas.includes(category) ||
    !(skill === "" || skills.includes(skill)) ||
    typeof note !== "string" ||
    !note.trim() ||
    note.length > 1200 ||
    note.includes("\0") ||
    !Number.isInteger(score) ||
    score < 1 ||
    score > 5 ||
    ![projectType, effect].every(
      (v) => typeof v === "string" && /^[a-z0-9_]{1,30}$/.test(v),
    ) ||
    ![time, source].every((n) => Number.isFinite(n) && n >= 0 && n <= 301) ||
    ![scene, version].every((n) => Number.isInteger(n) && n >= 1 && n <= 100) ||
    typeof preview !== "boolean" ||
    !["go", "pro"].includes(tier)
  )
    return null;
  return {
    category,
    skill,
    note: note.trim(),
    score,
    projectType,
    time,
    source,
    scene,
    version,
    effect,
    tier,
    preview,
  };
}

// Newest first. A low score critiques the result, not necessarily the entire effect.
export function editorialMemory(rows: unknown[], type: string, skill: string) {
  const seen = new Set<string>();
  const examples = [];
  for (const row of rows) {
    const r = cleanReview(row);
    if (
      !r ||
      ["Bug", "Interface clarity", "Export"].includes(r.category) ||
      (r.projectType !== "general" && r.projectType !== type) ||
      (r.skill && r.skill !== skill)
    )
      continue;
    const key = r.category + "|" + r.effect;
    if (seen.has(key)) continue;
    seen.add(key);
    examples.push({
      area: r.category,
      effect: r.effect,
      rating: r.score,
      interpretation:
        r.score >= 4
          ? "keep what worked"
          : r.score <= 2
            ? "correct the problem"
            : "consider refinement",
      feedback: r.note.slice(0, 320),
    });
    if (examples.length === 6) break;
  }
  return examples;
}
