/** Intended monthly USD prices, confirmed by the owner on 2026-12-10.
 * Polar checkout reconciliation remains separate from the public catalog. */
export const MONTHLY_USD_PRICES = {
  creator_go: "$7.99",
  creator_pro: "$14.99",
  creator_max: "$29.99",
} as const;

export const PRODUCT_DESCRIPTION =
  "RelatiV is an AI video clipper with creator taste preferences, audience-aware clip selection, captions and vertical framing. Choose plans for up to 100, 300 or 1,000 base clips per month.";

export const PLAN_FAQS = [
  {
    q: "How many clips are included each month?",
    a: "RelatiV Go includes up to 100 base clips, Pro Studio up to 300, and RelatiV Max up to 1,000 per month. Optional polish and remakes consume additional allowance, so using them reduces the number of new clips available.",
  },
  {
    q: "What counts as a base clip?",
    a: "A base clip is a generated short video with narrative selection, automated captions and vertical framing. The allowance is based on generated clips, rather than a monthly pool of uploaded source minutes. Per-video source-length limits still apply.",
  },
  {
    q: "How do optional polish and remakes affect my allowance?",
    a: "Polish adds a quarter of a base clip allowance per clip. For example, a 100-base-clip allowance covers 80 clips with polish if you make no remakes. A remake uses two base clip allowances plus the clips generated, and polish costs extra if enabled. The underlying accounting is 200 credits per base clip, 50 for polish and a 400-credit remake fee.",
  },
  {
    q: "What happens if generation fails?",
    a: "Generation reserves allowance before processing. A failed job refunds its reservation; a completed job refunds the unused per-clip reservation when fewer clips are delivered than requested.",
  },
  {
    q: "How does RelatiV personalize clip selection?",
    a: "Your taste profile captures creative preferences and your intended audience. These preferences guide personalized clip selection. Target-audience information you supply is different from measured audience demographics or connected post analytics.",
  },
] as const;
