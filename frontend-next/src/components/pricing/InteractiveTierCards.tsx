"use client";

import Image from "next/image";
import { useState, type MouseEvent } from "react";
import { Check, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/AuthContext";
import { getPolarCheckoutUrl } from "@/lib/polar";
import { quote } from "@/lib/creator-pricing";
import styles from "./Christmas.module.css";
import { ChristmasReward, useChristmasSale } from "./ChristmasReward";

export interface TierConfig {
  id: "creator_go" | "creator_pro" | "creator_max";
  name: string;
  image: string;
  imagePosition: string;
  clipsCount: string;
  accent: string;
  features: string[];
}

export const TIERS_CONFIG: TierConfig[] = [
  {
    id: "creator_go",
    name: "RelatiV Go",
    image: "/images/pricing/go-mount-fuji.jpg",
    imagePosition: "50% 48%",
    clipsCount: "Up to 100 base clips / month",
    accent: "#67D8DF",
    features: [
      "Captions and vertical framing",
      "30–90 second clips",
      "30 minute source videos",
      "One active processing job",
    ],
  },
  {
    id: "creator_pro",
    name: "Pro Studio",
    image: "/images/pricing/pro-misty-ridges.jpg",
    imagePosition: "50% 55%",
    clipsCount: "Up to 300 base clips",
    accent: "#E6B84A",
    features: [
      "Captions and vertical framing",
      "Everything in Go",
      "60 minute source videos",
      "Priority processing",
    ],
  },
  {
    id: "creator_max",
    name: "RelatiV Max",
    image: "/images/pricing/max-tea-sunrise.jpg",
    imagePosition: "52% 50%",
    clipsCount: "Up to 1,000 base clips / month",
    accent: "#B99AF7",
    features: [
      "Captions and vertical framing",
      "Everything in Pro Studio",
      "90 minute source videos",
      "Two active jobs",
    ],
  },
];

interface InteractiveTierCardsProps {
  onSelectPlan?: (planId: string) => void;
  className?: string;
}

export default function InteractiveTierCards({
  onSelectPlan,
  className = "",
}: InteractiveTierCardsProps) {
  const { user } = useAuth();
  const router = useRouter();
  const sale = useChristmasSale();
  const [loadingPlan, setLoadingPlan] = useState<TierConfig["id"] | null>(null);
  const checkout = (event: MouseEvent<HTMLButtonElement>, tier: TierConfig) => {
    event.stopPropagation();
    if (onSelectPlan) return onSelectPlan(tier.id);
    setLoadingPlan(tier.id);
    if (!user) return router.push("/signup?next=/plans");
    window.location.assign(getPolarCheckoutUrl(tier.id, user));
  };

  return (
    <div className={`w-full ${className}`}>
      {sale && <ChristmasReward />}
      <p className="mb-4 text-center text-xs sm:text-sm text-(color:--text-secondary)">
        USD prices. Local prices and taxes may vary.
        {sale && " Check your discount before paying."}
      </p>
      <div className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-7">
        {TIERS_CONFIG.map((tier) => {
          const { monthly, base, price, terms } = quote(tier.id, sale);
          return (
            <article
              key={tier.id}
              className="group flex flex-col overflow-hidden rounded-[26px] border border-(color:--border-interactive) bg-(--surface-elevated) shadow-[0_18px_48px_rgba(20,21,25,0.08)]"
            >
              <div className="relative h-36 sm:h-[200px] lg:h-[235px] overflow-hidden">
                <Image
                  src={tier.image}
                  alt=""
                  fill
                  priority
                  sizes="(max-width: 768px) 100vw, 33vw"
                  className="object-cover transition-transform duration-700 ease-out group-hover:scale-[1.02]"
                  style={{ objectPosition: tier.imagePosition }}
                />
                <div className="absolute inset-0 bg-gradient-to-t from-[#141519]/75 via-[#141519]/15 to-transparent" />
                {sale && <div aria-hidden="true" className={styles.trim} />}
                <h3 className="absolute inset-x-6 bottom-6 font-display text-3xl font-semibold tracking-[-0.04em] text-[#FAF8F3] sm:text-4xl">
                  {tier.name}
                </h3>
              </div>
              <div className="flex flex-1 flex-col p-5 sm:p-6">
                <div className="border-b border-(color:--border-subtle) pb-4">
                  <p className="text-sm text-(color:--text-secondary)">
                    {tier.clipsCount}
                    {tier.id === "creator_pro" && monthly ? " / month" : ""}
                  </p>
                  <div className="mt-2 flex flex-wrap items-baseline gap-2 tabular-nums">
                    {sale && <s className="text-sm text-(color:--text-muted)">{base}</s>}
                    <span className="font-display text-4xl font-semibold tracking-tight text-[color:light-dark(#103F35,#F2EFE9)]">
                      {price}
                    </span>
                    <span className="text-sm text-(color:--text-secondary)">
                      {monthly ? "/mo" : "once"}
                    </span>
                  </div>
                  <p className="mt-2 min-h-9 text-xs leading-5 text-(color:--text-secondary)">
                    {terms}
                  </p>
                </div>
                <ul className="mt-5 grid flex-1 content-start gap-3">
                  {tier.features.map((feature) => (
                    <li
                      key={feature}
                      className="flex items-center gap-2.5 text-sm text-(color:--text-secondary)"
                    >
                      <Check className="h-4 w-4 shrink-0 text-[color:light-dark(#047857,#6ee7b7)]" />
                      {feature}
                    </li>
                  ))}
                </ul>
                <button
                  type="button"
                  onClick={(event) => checkout(event, tier)}
                  disabled={loadingPlan !== null}
                  className="mt-6 flex h-11 w-full items-center justify-center rounded-full bg-[light-dark(#141519,#365ad5)] text-sm font-semibold text-[#FAF8F3] transition-colors hover:bg-[#2546D8] disabled:cursor-wait disabled:opacity-70"
                >
                  {loadingPlan === tier.id ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    `Get ${tier.name.replace("RelatiV ", "")}`
                  )}
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
