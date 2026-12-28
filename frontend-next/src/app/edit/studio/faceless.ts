import { matchingAsset } from "./assets";
import { directShots } from "../playground/shots";
import type { Shot } from "./cut";
import type { Effect } from "./motion";
import { editorialMemory, type SavedReview } from "./review";
import { evidence, type Taste, type ProjectType } from "./taste";

export function scriptCuts(
  base: Shot[],
  i: number,
  script: string,
  rows: SavedReview[],
  taste: Taste,
  type: ProjectType,
) {
  const source = base[i],
    duration = source.end - source.start;
  const parts = script
    .trim()
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);
  const timed = parts.some((line) => line.startsWith("["));
  const phrases =
    timed || parts.length > 1
      ? parts
      : (script.trim().match(/\S+(?:\s+\S+){0,5}/g) ?? []);
  const lines = phrases.map((line, n) => {
    const match = line.match(/^\[(\d+(?:\.\d+)?)\]\s*(.+)$/);
    return {
      start: timed ? Number(match?.[1]) : (n * duration) / phrases.length,
      text: match?.[2] ?? line,
    };
  });
  if (
    !lines.length ||
    lines.some(
      ({ start, text }, n) =>
        !Number.isFinite(start) ||
        text.length > 80 ||
        (n === 0 ? start !== 0 : start - lines[n - 1].start < 0.35) ||
        start > duration - 0.35,
    )
  )
    throw Error(
      "Use up to 80 characters per line. Start timestamps at [0] and leave at least 0.35s per line.",
    );
  const blocked = new Set<string>(),
    preferred = new Set<string>();
  if (taste.enabled !== false) {
    const examples = editorialMemory(
      rows.map((row) => row.review),
      type,
      "Faceless",
    );
    for (const item of examples) {
      if (!["Motion graphics", "Visual relevance"].includes(item.area))
        continue;
      if (blocked.has(item.effect) || preferred.has(item.effect)) continue;
      if (item.rating <= 2) blocked.add(item.effect);
      if (item.rating >= 4) preferred.add(item.effect);
    }
    for (const row of evidence(taste, type)) {
      const decision = row.choice ?? row.learned;
      if (decision === "avoid") {
        preferred.delete(row.effect);
        blocked.add(row.effect);
      }
      if (decision === "prefer") {
        blocked.delete(row.effect);
        preferred.add(row.effect);
      }
    }
  }
  const candidates: Effect[] = ["editorial", "spotlight"];
  candidates.sort(
    (a, b) => Number(preferred.has(b)) - Number(preferred.has(a)),
  );
  const shots: Shot[] = [];
  for (const [index, line] of lines.entries()) {
    const until = lines[index + 1]?.start ?? duration;
    const count = Math.ceil((until - line.start) / 3.5);
    for (let j = 0; j < count; j++) {
      const start = line.start + ((until - line.start) * j) / count,
        end = line.start + ((until - line.start) * (j + 1)) / count;
      const kinds = directShots(
        [{ start: 0, text: line.text }],
        "map_explainer",
        end - start,
      );
      const kind = matchingAsset(line.text) ?? kinds[0]?.kind;
      const choices: Effect[] = [
        ...(kind && kind !== "base" ? [kind] : []),
        ...candidates,
      ];
      const allowed = choices.filter((k) => !blocked.has(k));
      const effect =
        allowed.find((k) => k !== shots.at(-1)?.effect) ?? allowed[0];
      if (!effect)
        throw Error(
          "No matching illustration fits your preferences. Add more detail or adjust motion preferences.",
        );
      shots.push({
        ...source,
        start: source.start + start,
        end: source.start + end,
        effect,
        title: line.text,
      });
    }
  }
  if (base.length - 1 + shots.length > 100)
    throw Error("This sequence exceeds 100 scenes. Select a shorter scene.");
  return [...base.slice(0, i), ...shots, ...base.slice(i + 1)];
}
