import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

it.each([false, true])("keeps Pro billing consistent when monthly is %s", async (monthly) => {
  vi.stubEnv("NEXT_PUBLIC_POLAR_PRO_MONTHLY", String(monthly));
  const { PLAN_FAQS, PRO_OFFER } = await import("./product-facts");
  const { USE_CASES } = await import("./useCases");
  expect(PRO_OFFER).toContain(monthly ? "per month" : "once");
  expect(PLAN_FAQS.some(({ a }) => a.includes(PRO_OFFER))).toBe(true);
  expect(JSON.stringify(PLAN_FAQS).includes("no automatic renewal")).toBe(!monthly);
  for (const page of USE_CASES) {
    expect(JSON.stringify(page.comparison.rows)).not.toMatch(/Check current|Limited|100–1,000 base clips\/mo/);
    if (["podcasters", "agencies"].includes(page.slug)) {
      expect(page.article.planCopy).toContain(PRO_OFFER);
    }
  }
});

it("keeps the client comparison on the agency page", async () => {
  const { USE_CASES } = await import("./useCases");
  const pages = USE_CASES.filter((page) =>
    page.article.sections.some(({ heading }) => heading.includes("OpusClip or Descript")),
  );
  expect(pages.map(({ slug }) => slug)).toEqual(["agencies"]);
});
