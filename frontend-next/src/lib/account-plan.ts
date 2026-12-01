const PLAN_NAMES: Record<string, string> = {
  free: "Free",
  go: "RelatiV Go",
  pro: "Pro Studio",
  max: "RelatiV Max",
};

export function getAccountPlan(tier: string | undefined) {
  const key = tier?.trim().toLowerCase().replace(/^creator_/, "");
  if (!key) return null;

  return {
    isFree: key === "free",
    name: Object.prototype.hasOwnProperty.call(PLAN_NAMES, key)
      ? PLAN_NAMES[key]
      : key.replace(/[_-]+/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase()),
  };
}
