import { effects, type Effect } from "./motion";

export const projectTypes = {
  general: "General",
  interview: "Interview or podcast",
  tutorial: "Tutorial or explainer",
  promo: "Product or promo",
  story: "Story or vlog",
  gaming: "Gaming",
};
export type ProjectType = keyof typeof projectTypes;
export type Choice = "prefer" | "avoid";
type Signal = "added" | "removed" | "accepted" | "declined";
type Entry = { recent?: Signal[]; choice?: Choice };
type Profile = Partial<Record<Effect, Entry>>;
export type Taste = {
  enabled?: boolean;
  note: string;
  // Older saves contain only net scores. Never attribute them to a typed project.
  votes: Partial<Record<Effect, number>>;
  profiles?: Partial<Record<ProjectType, Profile>>;
};

const windowSize = 12;
const motions = (Object.keys(effects) as Effect[]).filter((e) => e !== "none");

export function evidence(taste: Taste, type: ProjectType = "general") {
  if (!Object.hasOwn(projectTypes, type)) return [];
  return motions.flatMap((effect) => {
    const entry = taste.profiles?.[type]?.[effect];
    const recent = entry?.recent ?? [];
    const legacy = type === "general" ? (taste.votes[effect] ?? 0) : 0;
    if (!recent.length && !legacy && !entry?.choice) return [];
    const count = (signal: Signal) => recent.filter((s) => s === signal).length;
    const added = count("added"),
      removed = count("removed");
    const accepted = count("accepted"),
      declined = count("declined");
    // Retire the old score as the window fills. Mixed feedback needs a
    // two-thirds majority as well as a lead of at least three decisions.
    const prior =
      Math.sign(legacy) *
        Math.min(Math.abs(legacy), windowSize - recent.length) || 0;
    const score = prior + added + accepted - removed - declined;
    const total = Math.abs(prior) + recent.length;
    const learned =
      Math.abs(score) >= 3 && Math.abs(score) * 3 >= total
        ? score > 0
          ? "prefer"
          : "avoid"
        : undefined;
    return [
      {
        effect,
        added,
        removed,
        accepted,
        declined,
        prior,
        learned,
        choice: entry?.choice,
      },
    ];
  });
}

export function preference(taste: Taste, type: ProjectType = "general") {
  if (taste.enabled === false) return "";
  const parts = [taste.note.trim()];
  for (const { effect, choice, learned } of evidence(taste, type)) {
    if (choice)
      parts.push(
        (choice === "prefer" ? "Prefer " : "Avoid ") + effects[effect],
      );
    else if (learned)
      parts.push(
        (learned === "prefer" ? "Often keeps " : "Often removes ") +
          effects[effect],
      );
  }
  return parts.filter(Boolean).join(". ");
}

function edit(
  taste: Taste,
  type: ProjectType,
  effect: Effect,
  entry?: Entry,
): Taste {
  if (
    !Object.hasOwn(projectTypes, type) ||
    effect === "none" ||
    !Object.hasOwn(effects, effect)
  )
    return taste;
  const profile = { ...taste.profiles?.[type] };
  const votes = { ...taste.votes };
  if (entry) profile[effect] = entry;
  else {
    delete profile[effect];
    if (type === "general") delete votes[effect];
  }
  return { ...taste, votes, profiles: { ...taste.profiles, [type]: profile } };
}

export function vote(
  taste: Taste,
  effect: Effect,
  delta: number,
  type: ProjectType = "general",
  source: "manual" | "proposal" = "manual",
): Taste {
  if (taste.enabled === false || (delta !== 1 && delta !== -1)) return taste;
  const entry = taste.profiles?.[type]?.[effect];
  const signal: Signal =
    source === "manual"
      ? delta > 0
        ? "added"
        : "removed"
      : delta > 0
        ? "accepted"
        : "declined";
  const recent = [...(entry?.recent ?? []), signal].slice(-windowSize);
  return edit(taste, type, effect, { ...entry, recent });
}

export function setChoice(
  taste: Taste,
  type: ProjectType,
  effect: Effect,
  choice?: Choice,
) {
  return edit(taste, type, effect, {
    ...taste.profiles?.[type]?.[effect],
    choice,
  });
}

export function resetTaste(taste: Taste, type: ProjectType, effect?: Effect) {
  if (effect) return edit(taste, type, effect);
  const profiles = { ...taste.profiles };
  delete profiles[type];
  return { ...taste, profiles, votes: type === "general" ? {} : taste.votes };
}
