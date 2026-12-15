"use client";

import { useEffect, useRef, useState } from "react";
import { Copy, Gift, X } from "lucide-react";
import { getReferralSummary, type ReferralSummary } from "@/lib/referrals";

function CopyField({ label, value }: { label: string; value: string }) {
  const field = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState("");

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setMessage("Copied");
    } catch {
      field.current?.select();
      setMessage("Selected. Copy manually.");
    }
  }

  return (
    <div>
      <div className="mb-1 flex justify-between text-xs font-semibold">
        <span>{label}</span>
        <span role="status" className="text-[#2546D8]">{message}</span>
      </div>
      <div className="flex gap-2">
        <input ref={field} readOnly aria-label={label} value={value} onFocus={event => event.target.select()}
          className="min-w-0 flex-1 rounded-lg border border-black/15 bg-white px-3 py-2.5 text-sm" />
        <button type="button" onClick={copy} aria-label={"Copy " + label.toLowerCase()}
          className="flex cursor-pointer items-center gap-2 rounded-lg bg-[#2546D8] px-3 text-sm font-semibold text-white hover:bg-[#1936b3]">
          <Copy size={15} /> Copy
        </button>
      </div>
    </div>
  );
}

export default function ReferralDialog({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [summary, setSummary] = useState<ReferralSummary>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const panel = dialog.current!;
    panel.showModal();
    return () => panel.close();
  }, []);

  useEffect(() => {
    let controller: AbortController;
    function refresh() {
      controller?.abort();
      controller = new AbortController();
      const { signal } = controller;
      getReferralSummary(signal).then(data => {
        if (!signal.aborted) {
          setSummary(data);
          setError(false);
        }
      }).catch(() => {
        if (!signal.aborted) setError(true);
      });
    }
    refresh();
    window.addEventListener("focus", refresh);
    const timer = window.setInterval(refresh, 60000);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
      window.clearInterval(timer);
    };
  }, [attempt]);

  return (
    <dialog ref={dialog} aria-labelledby="invite-title" onCancel={onClose}
      className="fixed inset-0 m-auto max-h-[90dvh] w-[min(92vw,480px)] rounded-2xl border border-black/10 bg-[#FAF8F3] p-5 text-[#141519] shadow-xl backdrop:bg-black/45 sm:p-7 [&_:focus-visible]:outline-2 [&_:focus-visible]:outline-offset-2 [&_:focus-visible]:outline-[#2546D8]">
      <div className="mb-5 flex items-center gap-3">
        <Gift className="text-[#2546D8]" size={22} />
        <h2 id="invite-title" className="flex-1 text-xl font-bold">Get Free Credits</h2>
        <button type="button" aria-label="Close invitation" onClick={onClose} className="cursor-pointer rounded-lg p-2 hover:bg-black/5"><X size={18} /></button>
      </div>
      {error && (
        <p role="alert" className="mb-3 text-sm">Couldn’t refresh your invitation.{" "}
          <button type="button" className="text-[#2546D8] underline" onClick={() => { setError(false); setAttempt(value => value + 1); }}>Retry</button>
        </p>
      )}
      {!summary && !error && <p role="status">Loading your invitation…</p>}
      {summary && (
        <div className="space-y-5">
          <p className="text-sm leading-relaxed text-[#4B5260]">
            Share your link or code. When a new friend signs up with it and verifies their account within 24 hours, before their first task, you earn{" "}
            <strong className="text-[#2546D8]">{summary.reward_credits.toLocaleString()} free credits</strong>.
          </p>
          <CopyField label="Referral code" value={summary.referral_code} />
          <CopyField label="Invite link" value={summary.share_url} />
          <dl className="grid grid-cols-2 divide-x divide-black/10 rounded-xl border border-black/10 bg-white py-4 text-center text-xs text-[#4B5260]">
            <div><dt>Friends referred</dt><dd className="text-2xl font-bold text-[#141519] tabular-nums">{summary.total_referrals.toLocaleString()}</dd></div>
            <div><dt>Credits earned</dt><dd className="text-2xl font-bold text-[#141519] tabular-nums">{summary.credits_earned.toLocaleString()}</dd></div>
          </dl>
        </div>
      )}
    </dialog>
  );
}
