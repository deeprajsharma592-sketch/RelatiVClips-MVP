# Polar creator pricing

The December 15, 2026 checkout check returned USD base prices of $11.99 for Go,
$24.99 for Pro Studio and $49.99 for Max. Go and Max renew monthly. Pro Studio
was a one-time payment. The public checkout links accepted `XmasRelativ` at
40% off with duration `repeating` for three months after replacing the original
single-use discount. The old discount has no code. Polar may quote local
currency and taxes.

The frontend stores the USD reference prices in `frontend-next/src/lib/creator-pricing.ts`.
Keep backend `PLAN_CATALOG` prices in sync when the Polar catalog changes.
The website prefills the code December 1–25, 2026 UTC. Set matching redemption
dates in Polar. The website cannot stop someone entering a code manually.

## Verify the campaign

1. In Polar, verify the monthly products and checkout links. For a new recurring
   Pro Studio product, set its plan_key metadata to creator_pro, update
   POLAR_PRO_PRODUCT_ID on the API and NEXT_PUBLIC_POLAR_PRO_URL on Vercel.
   Verify monthly billing before setting NEXT_PUBLIC_POLAR_PRO_MONTHLY=true.
2. In Polar Discounts, verify XmasRelativ is 40% off for three months.
   Polar has no redemption deadline configured. The website end date only
   controls promotion and code prefill.
3. Check each public checkout with `?discount_code=XmasRelativ` without paying.
   Confirm duration, product, amount and renewal price. The USD prices before
   tax should be $7.19, $14.99 and $29.99. A one-time product gets one discount.
4. After any catalog updates rebuild and check the homepage, /plans and
   the dashboard upgrade dialog. The hero sale link targets /plans#creator-plans.
   The coupon and card decorations share the same sale window. The display settings do not modify Polar.

See [Polar discounts](https://polar.sh/docs/features/discounts) and
[checkout link parameters](https://polar.sh/docs/features/checkout/links).

## Cancellation and credits

Polar keeps a cancel-at-period-end subscription **active with benefits** until
`current_period_end`. Do not downgrade the plan, strip credits, or route the
user to the free pool when `cancel_at_period_end` is true. Only a subscription
that has actually ended (`canceled`/`revoked` or an elapsed
`polar_current_period_end`) loses paid entitlements.

`subscription.revoked` is the immediate end (refund, chargeback, abuse) and is
the only webhook path that calls `remove_polar_plan_credits`. The shared logic
lives in `subscription_ended()` / `effective_plan_tier()` in
`backend/services/entitlements.py`.
