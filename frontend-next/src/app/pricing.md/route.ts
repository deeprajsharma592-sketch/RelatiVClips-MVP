import { MONTHLY_USD_PRICES, PLAN_FAQS } from "@/lib/product-facts";

export const dynamic = "force-static";

export function GET() {
  const pricing = `# RelatiV monthly plans (USD)

- RelatiV Go: ${MONTHLY_USD_PRICES.creator_go}
- Pro Studio: ${MONTHLY_USD_PRICES.creator_pro}
- RelatiV Max: ${MONTHLY_USD_PRICES.creator_max}

${PLAN_FAQS.map(({ q, a }) => `## ${q}\n\n${a}`).join("\n\n")}

See [plans and billing options](https://relativclips.com/plans) for current offers.
`;
  return new Response(pricing, { headers: { "Content-Type": "text/markdown; charset=utf-8" } });
}
