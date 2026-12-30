"use client";

import { useState } from "react";
import { Minus, Plus, MessageSquarePlus } from "lucide-react";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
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

// Own the text here. No callback, form data or composer state can pass it to generation.
export function ProductFeedback({preview}: {preview:boolean}) {
  const [text,setText] = useState("");
  const [status,setStatus] = useState<"idle"|"sending"|"sent"|"error">("idle");
  async function send() {
    if (preview || !text.trim() || status==="sending") return;
    setStatus("sending");
    try {
      const {error} = await getSupabaseBrowserClient().from("clip_product_feedback").insert({message:text.trim()});
      if (error) throw new Error();
      setText("");
      setStatus("sent");
    } catch { setStatus("error"); }
  }
  return <details className={styles.productFeedback}>
    <summary><MessageSquarePlus size={14}/> Product feedback <span>Optional</span></summary>
    <p id="feedback-info">Only sent to the product team when you click Send feedback. This won’t change your clips.</p>
    <textarea aria-label="Product feedback" aria-describedby="feedback-info" placeholder="What would you like clipping to do?" maxLength={1000}
      disabled={status==="sending"} value={text} onChange={e=>{setText(e.target.value);setStatus("idle");}}/>
    <div><small role="status">{preview ? "Preview only" : status==="sent" ? "Thanks for the feedback!" : status==="error" ? "Couldn’t send. Try again." : text.length + "/1000"}</small>
      <button type="button" disabled={preview || !text.trim() || status==="sending"} onClick={send}>{status==="sending" ? "Sending…" : "Send feedback"}</button>
    </div>
  </details>;
}
