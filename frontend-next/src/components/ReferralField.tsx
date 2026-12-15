"use client";

import { useEffect, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { captureReferral, normalizeReferral, saveReferral } from "@/lib/referrals";

export default function ReferralField() {
  const search = useSearchParams();
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (field.current) field.current.value = captureReferral(new URLSearchParams(search));
  }, [search]);

  return (
    <label className="block text-sm font-medium text-[#323741] dark:text-white">
      Referral code <span className="font-normal text-[#596172] dark:text-zinc-300">(optional, new accounts only)</span>
      <input
        ref={field}
        autoComplete="off"
        spellCheck={false}
        defaultValue={normalizeReferral(search.get("ref"))}
        onChange={event => {
          const input = event.currentTarget;
          input.value = input.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12);
          saveReferral(input.value);
        }}
        className="mt-2 block w-full rounded-xl border border-black/15 bg-transparent px-4 py-3 font-mono focus-visible:outline-2 focus-visible:outline-[#2546D8] dark:border-white/25"
      />
    </label>
  );
}
