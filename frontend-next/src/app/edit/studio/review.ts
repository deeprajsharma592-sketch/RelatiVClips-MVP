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
