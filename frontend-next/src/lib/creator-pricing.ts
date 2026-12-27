// USD catalog snapshot. Polar can localize checkout amounts and currency.
export const creatorPlans = {
  creator_go: { cents: 1199, monthly: true },
  creator_pro: {
    cents: 2499,
    monthly: process.env.NEXT_PUBLIC_POLAR_PRO_MONTHLY === "true",
  },
  creator_max: { cents: 4999, monthly: true },
} as const;

export type CreatorPlan = keyof typeof creatorPlans;

// Mirrors backend/services/entitlements.py for Edit submission estimates.
export const BASE_CREDITS_PER_CLIP = 200;
export const POLISH_CREDITS_PER_CLIP = 50;

export const christmas = {
  code: "XmasRelativ",
  percent: 40,
  months: 3,
  starts: Date.parse("2026-12-01T00:00:00Z"),
  ends: Date.parse("2026-12-26T00:00:00Z"),
};

export function christmasActive(now = Date.now()) {
  return now >= christmas.starts && now < christmas.ends;
}

export function usd(cents: number) {
  return "$" + (cents / 100).toFixed(2);
}

export function quote(
  plan: CreatorPlan,
  sale: boolean,
  months = christmas.months,
) {
  const { cents, monthly } = creatorPlans[plan];
  const price = sale
    ? cents - Math.round((cents * christmas.percent) / 100)
    : cents;
  const period = months === 1 ? "first month" : `first ${months} months`;
  return {
    monthly,
    base: usd(cents),
    price: usd(price),
    terms: !monthly
      ? "One-time payment. No automatic renewal."
      : sale
        ? `For your ${period}, then ${usd(cents)}/mo.`
        : "Billed monthly.",
  };
}
