"use client";

import Image from "next/image";
import { useState, type MouseEvent } from "react";
import { Check, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/AuthContext";
import { getPolarCheckoutUrl } from "@/lib/polar";
import { MONTHLY_USD_PRICES } from "@/lib/product-facts";

export interface TierConfig {
  id: "creator_go" | "creator_pro" | "creator_max";
  name: string;
  image: string;
  imagePosition: string;
  monthlyPrice: string;
  originalMonthlyPrice?: string;
  yearlyPrice: string;
  yearlyBilled: string;
  clipsCount: string;
  accent: string;
  features: string[];
}

export const TIERS_CONFIG: TierConfig[] = [
  { id: "creator_go", name: "RelatiV Go", image: "/images/pricing/go-mount-fuji.jpg", imagePosition: "50% 48%", monthlyPrice: MONTHLY_USD_PRICES.creator_go, originalMonthlyPrice: "$11.99", yearlyPrice: "$5.99", yearlyBilled: "Billed $71.88 annually", clipsCount: "Up to 100 base clips / month", accent: "#67D8DF", features: ["Captions and vertical framing", "30–90 second clips", "30 minute source videos", "One active processing job"] },
  { id: "creator_pro", name: "Pro Studio", image: "/images/pricing/pro-misty-ridges.jpg", imagePosition: "50% 55%", monthlyPrice: MONTHLY_USD_PRICES.creator_pro, originalMonthlyPrice: "$24.99", yearlyPrice: "$11.99", yearlyBilled: "Billed $143.88 annually", clipsCount: "Up to 300 base clips / month", accent: "#E6B84A", features: ["Captions and vertical framing", "Everything in Go", "60 minute source videos", "Priority processing"] },
  { id: "creator_max", name: "RelatiV Max", image: "/images/pricing/max-tea-sunrise.jpg", imagePosition: "52% 50%", monthlyPrice: MONTHLY_USD_PRICES.creator_max, originalMonthlyPrice: "$49.99", yearlyPrice: "$23.99", yearlyBilled: "Billed $287.88 annually", clipsCount: "Up to 1,000 base clips / month", accent: "#B99AF7", features: ["Captions and vertical framing", "Everything in Pro Studio", "90 minute source videos", "Two active jobs"] },
];

interface InteractiveTierCardsProps { onSelectPlan?: (planId: string) => void; defaultBillingCycle?: "monthly" | "yearly"; className?: string; showBillingToggle?: boolean; }

export default function InteractiveTierCards({ onSelectPlan, defaultBillingCycle = "yearly", className = "", showBillingToggle = true }: InteractiveTierCardsProps) {
  const { user } = useAuth();
  const router = useRouter();
  const [billingCycle, setBillingCycle] = useState<"monthly" | "yearly">(defaultBillingCycle);
  const [loadingPlan, setLoadingPlan] = useState<TierConfig["id"] | null>(null);
  const checkout = (event: MouseEvent<HTMLButtonElement>, tier: TierConfig) => {
    event.stopPropagation();
    if (onSelectPlan) return onSelectPlan(tier.id);
    setLoadingPlan(tier.id);
    if (!user) return router.push("/signup?next=/plans");
    window.location.assign(getPolarCheckoutUrl(tier.id, user));
  };

  return <div className={`w-full ${className}`}>
    {showBillingToggle && <div className="mb-8 flex justify-center"><div className="flex rounded-full border border-[#141519]/12 bg-white/85 p-1 shadow-[0_2px_10px_rgba(20,21,25,0.05)]">{(["monthly", "yearly"] as const).map((cycle) => <button key={cycle} type="button" onClick={() => setBillingCycle(cycle)} className={`rounded-full px-4 py-1.5 text-xs font-medium capitalize transition-colors ${billingCycle === cycle ? "bg-[#141519] text-[#FAF8F3]" : "text-[#4B5260] hover:text-[#141519]"}`}>{cycle}</button>)}</div></div>}
    <div className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-5 md:grid-cols-3 lg:gap-7">
      {TIERS_CONFIG.map((tier) => { const isYearly = billingCycle === "yearly"; const price = isYearly ? tier.yearlyPrice : tier.monthlyPrice; return <article key={tier.id} className="group overflow-hidden rounded-[26px] border border-[#141519]/12 bg-white shadow-[0_18px_48px_rgba(20,21,25,0.08)]">
        <div className="relative h-[300px] overflow-hidden"><Image src={tier.image} alt="" fill priority sizes="(max-width: 768px) 100vw, 33vw" className="object-cover transition-transform duration-700 ease-out group-hover:scale-[1.02]" style={{ objectPosition: tier.imagePosition }} /><div className="absolute inset-0 bg-gradient-to-t from-[#141519]/75 via-[#141519]/15 to-transparent" /><h3 className="absolute inset-x-6 bottom-6 font-display text-3xl font-semibold tracking-[-0.04em] text-[#FAF8F3] sm:text-4xl">{tier.name}</h3></div>
        <div className="p-6 sm:p-7"><div className="flex items-end justify-between gap-4 border-b border-[#141519]/10 pb-5"><div><p className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#666E7D]">{tier.clipsCount}</p><div className="mt-2 flex items-baseline gap-2">{isYearly && <span className="text-sm text-[#666E7D] line-through">{tier.monthlyPrice}</span>}<span className="font-mono text-3xl font-semibold text-emerald-700">{price}</span><span className="text-xs text-[#666E7D]">/mo</span></div></div><span className="rounded-full border border-emerald-700/20 bg-emerald-600/10 px-2.5 py-1 font-mono text-[10px] font-medium text-emerald-800">offer</span></div>
          <ul className="mt-5 grid gap-3">{tier.features.map((feature) => <li key={feature} className="flex items-center gap-2.5 text-sm text-[#4B5260]"><Check className="h-4 w-4 shrink-0 text-emerald-700" />{feature}</li>)}</ul>
          <button type="button" onClick={(event) => checkout(event, tier)} disabled={loadingPlan !== null} className="mt-6 flex h-11 w-full items-center justify-center rounded-full bg-[#141519] text-sm font-semibold text-[#FAF8F3] transition-colors hover:bg-[#2546D8] disabled:cursor-wait disabled:opacity-70">{loadingPlan === tier.id ? <Loader2 className="h-4 w-4 animate-spin" /> : `Get ${tier.name.replace("RelatiV ", "")}`}</button>
          {isYearly && <p className="mt-2 text-center font-mono text-[9px] text-[#666E7D]">{tier.yearlyBilled}</p>}
        </div>
      </article>; })}
    </div>
  </div>;
}
