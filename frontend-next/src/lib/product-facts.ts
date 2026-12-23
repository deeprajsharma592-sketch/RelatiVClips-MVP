import { creatorPlans, usd } from "./creator-pricing";

export const STARTING_PRICE = usd(creatorPlans.creator_go.cents);

const pro = creatorPlans.creator_pro;
export const PRO_OFFER = `${usd(pro.cents)} ${pro.monthly ? "per month" : "once"} for up to 300 base clips`;
export const SOURCE_LIMITS =
  "Go accepts videos up to 30 minutes, Pro Studio up to 60 minutes and Max up to 90 minutes.";

export const PRODUCT_DESCRIPTION =
  "RelatiV is an AI video clipper with creator taste preferences, audience-aware clip selection, captions and vertical framing. Choose plans for up to 100, 300 or 1,000 base clips.";

export const PLAN_FAQS = [
  {
    q: "Can I try RelatiV without a credit card?",
    a: "Yes. Make two free clips with captions and vertical framing, then keep both exports. No card is required.",
  },
  {
    q: pro.monthly ? "How is Pro Studio billed?" : "Can I buy clips without a subscription?",
    a: `Pro Studio costs ${PRO_OFFER}.${pro.monthly ? "" : " There is no automatic renewal."} Optional polish and remakes use extra allowance.`,
  },
  {
    q: "Which plan can clip a full hour-long podcast?",
    a: `Pro Studio and Max can both process a full hour in one upload. ${SOURCE_LIMITS} On Go, trim the episode to the section you want to clip first.`,
  },
  {
    q: "How many clips are included?",
    a: "RelatiV Go includes up to 100 base clips, and RelatiV Max up to 1,000 per month. Pro Studio includes up to 300 base clips. Optional polish and remakes consume additional allowance, so using them reduces the number of new clips available.",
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
