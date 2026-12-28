export const families = {
  th1: "TH1",
  th2: "TH2",
  th3: "TH3",
  faceless: "Faceless",
};
export const modes = {
  map_explainer: "Map explainer",
  parallax_story: "Parallax story",
  "3d_explainer": "3D explainer",
  editorial_collage: "Editorial collage",
  roblox_story: "Blocky 3D story",
};
export const styles = {
  th1: "Teach through a visible presenter. Build a diagram one step at a time, then return to the speaker for the answer.",
  th2: "Lead with the speaker. Use restrained serif emphasis and cobalt illustrations only on explanatory beats.",
  th3: "Open with a punchy phrase. Alternate the speaker with blue grid panels and kinetic words on key turns.",
  map_explainer:
    "Trace a route on a blueprint. Emphasize geographic transitions. Never invent places.",
  parallax_story:
    "Layer scenery in depth. Reveal one turning point per camera move.",
  "3d_explainer":
    "Rotate a solid in perspective. Reveal one mechanism at a time.",
  editorial_collage:
    "Use cut paper, newsprint and yellow highlights to frame the evidence.",
  roblox_story:
    "Stage a block character in motion. Emphasize action and reaction.",
};
export type Style = keyof typeof styles;
export const models = {
  deepseek: "deepseek/deepseek-v4.1-flash-1214",
  glm: "zai/glm-5.4",
};
export type Model = keyof typeof models;
export const bands = ["Middle", "Lower", "Bottom"] as const;
export type Band = (typeof bands)[number];
export type Choice = {
  focus: string;
  motion: "hold" | "push" | "reveal";
  reason: string;
};
export type Cue = { start: number; text: string };
export function cues(script: string, duration: number): Cue[] {
  const lines = script
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const parsed = lines.map((l) => l.match(/^\[(\d+(?:\.\d+)?)\]\s*(.+)$/));
  const timed = lines.some((l) => l.startsWith("["));
  if (!lines.length || lines.length > 24 || lines.some((l) => l.length > 100))
    return [];
  const result = lines.map((l, i) => ({
    start: timed ? Number(parsed[i]?.[1]) : (duration * i) / lines.length,
    text: parsed[i]?.[2] ?? l,
  }));
  return result.every(
    ({ start }, i) =>
      start < duration && (i === 0 ? start === 0 : start > result[i - 1].start),
  )
    ? result
    : [];
}
export function validPlan(plan: unknown, lines: string[]): plan is Choice[] {
  return (
    Array.isArray(plan) &&
    plan.length === lines.length &&
    plan.every(
      (item, i) =>
        item &&
        typeof item.focus === "string" &&
        item.focus.trim() &&
        lines[i].includes(item.focus) &&
        ["hold", "push", "reveal"].includes(item.motion) &&
        typeof item.reason === "string" &&
        item.reason.length > 0 &&
        item.reason.length <= 240,
    )
  );
}
export function localPlan(lines: Cue[], style: Style): Choice[] {
  return lines.map(({ text }, i) => ({
    focus: text.split(/\s+/).sort((a, b) => b.length - a.length)[0],
    motion: i % 2 ? "reveal" : style === "th2" ? "hold" : "push",
    reason: i % 2 ? "Reveal the next idea." : styles[style],
  }));
}
