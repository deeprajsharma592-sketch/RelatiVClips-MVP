import { PLAN_FAQS } from "@/lib/product-facts";
import { creatorPlans, quote } from "@/lib/creator-pricing";

export const dynamic = "force-static";

export function GET() {
  const pricing = `# RelatiV regular prices (USD)

- RelatiV Go: ${quote("creator_go", false).base} ${creatorPlans.creator_go.monthly ? "monthly" : "one-time"}
- Pro Studio: ${quote("creator_pro", false).base} ${creatorPlans.creator_pro.monthly ? "monthly" : "one-time"}
- RelatiV Max: ${quote("creator_max", false).base} ${creatorPlans.creator_max.monthly ? "monthly" : "one-time"}

${PLAN_FAQS.map(({ q, a }) => `## ${q}\n\n${a}`).join("\n\n")}

See [plans and billing options](https://www.relativclips.com/plans) for current offers.
`;
  return new Response(pricing, { headers: { "Content-Type": "text/markdown; charset=utf-8" } });
}
