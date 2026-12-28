import { effects, type Effect } from "./motion";
export type Taste = {
  enabled?: boolean;
  note: string;
  votes: Partial<Record<Effect, number>>;
};
export function preference(taste: Taste) {
  const explicit = taste.note.trim();
  const choices = Object.entries(taste.votes)
    .filter(([k, n]) => Object.hasOwn(effects, k) && Math.abs(n) >= 3)
    .map(
      ([k, n]) =>
        (n > 0 ? "Often keeps " : "Often removes ") + effects[k as Effect],
    );
  return [explicit, ...choices].filter(Boolean).join(". ");
}
export function vote(taste: Taste, effect: Effect, delta: number): Taste {
  return {
    ...taste,
    votes: {
      ...taste.votes,
      [effect]: Math.min(10, Math.max(-10, (taste.votes[effect] ?? 0) + delta)),
    },
  };
}
