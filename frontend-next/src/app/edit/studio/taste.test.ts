import { expect, it } from "vitest";
import {
  evidence,
  preference,
  resetTaste,
  setChoice,
  vote,
  type Taste,
} from "./taste";

const start: Taste = { note: "Quiet", votes: { lens: -4 } };
const learned = [1, 1, 1].reduce(
  (t, n) => vote(t, "push", n, "promo", "proposal"),
  start,
);

it("keeps legacy scores in General and written notes across types", () => {
  expect(preference(learned)).toBe("Quiet. Often removes 3D lens assembly");
  expect(preference(learned, "promo")).toBe("Quiet. Often keeps Slow push");
  expect(preference(learned, "interview")).toBe("Quiet");
  expect(evidence(start, "promo")).toEqual([]);
  expect(preference(resetTaste(learned, "general", "lens"))).toBe("Quiet");
});

it("tracks manual and proposal evidence separately and discounts mixed decisions", () => {
  const mixed = [1, 1, 1, -1, -1, -1].reduce(
    (t, n) => vote(t, "push", n, "promo"),
    learned,
  );
  expect(evidence(mixed, "promo")[0]).toMatchObject({
    accepted: 3,
    added: 3,
    removed: 3,
    learned: "prefer",
  });
  const split = vote(
    vote(mixed, "push", 1, "promo"),
    "push",
    -1,
    "promo",
    "proposal",
  );
  expect(preference(split, "promo")).toBe("Quiet");
  expect(evidence(split, "promo")[0].declined).toBe(1);
});

it("allows correction, returning to automatic learning and scoped erasure", () => {
  const edited = setChoice(learned, "promo", "push", "avoid");
  expect(preference(edited, "promo")).toBe("Quiet. Avoid Slow push");
  expect(preference(setChoice(edited, "promo", "push"), "promo")).toBe(
    preference(learned, "promo"),
  );
  const more = vote(edited, "focus", 1, "promo");
  expect(
    evidence(resetTaste(more, "promo", "push"), "promo").map(
      (row) => row.effect,
    ),
  ).toEqual(["focus"]);
  expect(evidence(resetTaste(more, "promo"), "promo")).toEqual([]);
  expect(preference(resetTaste(more, "promo"))).toBe(preference(start));
});

it("bounds history and retires prior scores", () => {
  let t = start;
  for (let i = 0; i < 30; i++) t = vote(t, "lens", 1);
  expect(evidence(t)[0]).toMatchObject({
    added: 12,
    prior: 0,
    learned: "prefer",
  });
  expect(t.profiles?.general?.lens?.recent).toHaveLength(12);
});

it("does not send or learn preferences while disabled and ignores non-effects", () => {
  const off = { ...learned, enabled: false };
  expect(preference(off, "promo")).toBe("");
  expect(vote(off, "push", -1, "promo")).toBe(off);
  expect(vote(start, "none", 1)).toBe(start);
  expect(vote(start, "push", Infinity)).toBe(start);
});
