"use client";

import { Minus, Plus } from "lucide-react";
import styles from "@/app/dashboard/dashboard.module.css";

export type ClipPricing = {rate:number; polish:number; balance:number|null};

export function affordableClips({balance, rate}: ClipPricing) {
  return balance === null || rate <= 0 ? 0 : Math.max(0, Math.min(4, Math.floor(balance / rate)));
}

export function ClipCounter({count, pricing, change, disabled}: {
  count:number; pricing:ClipPricing; change:(value:number)=>void; disabled:boolean;
}) {
  const limit = affordableClips(pricing);
  return <div className={styles.clipCounter} role="group" aria-label="Clip count">
    <button type="button" aria-label="Fewer clips" disabled={disabled || count <= 1} onClick={()=>change(count-1)}><Minus size={15}/></button>
    <span aria-live="polite" aria-atomic="true">
      <strong><span className={styles.countWindow} aria-hidden>
        <span style={{transform:`translateY(${(1-count)*25}%)`}}>{[1,2,3,4].map(n=><span key={n}>{n}</span>)}</span>
      </span><span className="sr-only">{count}</span> {count === 1 ? "clip" : "clips"}</strong>
      <small>{count*pricing.rate} credits</small>
    </span>
    <button type="button" aria-label="More clips" disabled={disabled || count >= limit} onClick={()=>change(count+1)}><Plus size={15}/></button>
  </div>;
}
