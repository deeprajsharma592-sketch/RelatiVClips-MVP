import { afterEach, describe, expect, it, vi } from "vitest";
import {
  christmas,
  christmasActive,
  creatorPlans,
  quote,
} from "./creator-pricing";
import { getPolarCheckoutUrl, POLAR_LINKS } from "./polar";

describe("Christmas creator pricing", () => {
  afterEach(() => vi.useRealTimers());

  it.each([
    ["creator_go", "$11.99", "$7.19"],
    ["creator_pro", "$24.99", "$14.99"],
    ["creator_max", "$49.99", "$29.99"],
  ] as const)("rounds the discount to cents on %s", (plan, regular, sale) => {
    expect(quote(plan, false).price).toBe(regular);
    expect(quote(plan, true)).toMatchObject({ base: regular, price: sale });
  });

  it("distinguishes recurring discounts from a single payment", () => {
    expect(quote("creator_go", true).terms).toContain(
      "first 3 months, then $11.99/mo",
    );
    expect(quote("creator_max", true, 1).terms).toContain(
      "first month, then $49.99/mo",
    );
    expect(quote("creator_pro", true, 3).terms).toContain(
      creatorPlans.creator_pro.monthly ? "first 3 months" : "One-time",
    );
  });

  it("limits code prefill to the offer window and preserves account details", () => {
    expect(christmasActive(christmas.starts - 1)).toBe(false);
    expect(christmasActive(christmas.starts)).toBe(true);
    vi.useFakeTimers();
    const user = { email: "viewer+test@example.com", id: "test-id" };
    for (const plan of Object.keys(POLAR_LINKS)) {
      vi.setSystemTime(christmas.ends - 1);
      const params = new URL(getPolarCheckoutUrl(plan, user)).searchParams;
      expect(params.get("discount_code")).toBe("XmasRelativ");
      expect(params.get("customer_email")).toBe(user.email);
      expect(params.get("metadata[user_id]")).toBe(user.id);
      vi.setSystemTime(christmas.ends);
      expect(
        new URL(getPolarCheckoutUrl(plan)).searchParams.has("discount_code"),
      ).toBe(false);
    }
  });
});
