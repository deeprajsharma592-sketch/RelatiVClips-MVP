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
      <div className="mb-1.5 flex justify-between text-xs font-medium text-[#F2EFE9]/75">
        <span>{label}</span>
        <span role="status" className="font-semibold text-[#8BA6FF]">{message}</span>
      </div>
      <div className="flex gap-2">
        <input ref={field} readOnly aria-label={label} value={value} onFocus={event => event.target.select()}
          className="min-w-0 flex-1 rounded-lg border border-[#F2EFE9]/12 bg-[#0E0F12] px-3 py-2.5 text-sm text-[#F2EFE9] font-mono focus:border-[#4D74FF] focus:ring-2 focus:ring-[#4D74FF]/20 focus:outline-none" />
        <button type="button" onClick={copy} aria-label={"Copy " + label.toLowerCase()}
          className="flex cursor-pointer items-center gap-2 rounded-lg bg-[#4D74FF] px-3.5 text-sm font-semibold text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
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
      className="fixed inset-0 m-auto max-h-[90dvh] w-[min(92vw,480px)] rounded-2xl border border-[#F2EFE9]/10 bg-[#15171C] p-5 text-[#F2EFE9] shadow-[0_28px_80px_rgba(0,0,0,0.65)] backdrop:bg-[#07080B]/80 backdrop:backdrop-blur-md sm:p-7 [&_:focus-visible]:outline-2 [&_:focus-visible]:outline-offset-2 [&_:focus-visible]:outline-[#4D74FF]">
      <div className="mb-5 flex items-center gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[#4D74FF]/25 bg-[#4D74FF]/14 text-[#8BA6FF]">
          <Gift size={18} />
        </span>
        <h2 id="invite-title" className="flex-1 text-xl font-semibold tracking-[-0.02em] text-[#F2EFE9]">Get Free Credits</h2>
        <button type="button" aria-label="Close invitation" onClick={onClose} className="cursor-pointer rounded-lg p-2 text-[#F2EFE9]/60 transition hover:bg-[#1D2028] hover:text-[#F2EFE9]"><X size={18} /></button>
      </div>
      {error && (
        <p role="alert" className="mb-3 rounded-lg border border-rose-500/25 bg-rose-500/15 px-3 py-2 text-sm text-rose-300">Couldn’t refresh your invitation.{" "}
          <button type="button" className="font-semibold text-[#F2EFE9] underline hover:text-[#8BA6FF] cursor-pointer" onClick={() => { setError(false); setAttempt(value => value + 1); }}>Retry</button>
        </p>
      )}
      {!summary && !error && <p role="status" className="text-sm text-[#F2EFE9]/62">Loading your invitation…</p>}
      {summary && (
        <div className="space-y-5">
          <p className="text-sm leading-relaxed text-[#F2EFE9]/68">
            Share your link or code. When a new friend signs up with it and verifies their account within 24 hours, before their first task, you earn{" "}
            <strong className="text-[#8BA6FF] tabular-nums">{summary.reward_credits.toLocaleString()} free credits</strong>.
          </p>
          <CopyField label="Referral code" value={summary.referral_code} />
          <CopyField label="Invite link" value={summary.share_url} />
          <dl className="grid grid-cols-2 divide-x divide-[#F2EFE9]/[0.08] rounded-xl border border-[#F2EFE9]/[0.08] bg-[#1D2028] py-4 text-center text-xs text-[#F2EFE9]/62">
            <div><dt>Friends referred</dt><dd className="mt-1 text-2xl font-bold text-[#F2EFE9] tabular-nums">{summary.total_referrals.toLocaleString()}</dd></div>
            <div><dt>Credits earned</dt><dd className="mt-1 text-2xl font-bold text-[#F2EFE9] tabular-nums">{summary.credits_earned.toLocaleString()}</dd></div>
          </dl>
        </div>
      )}
    </dialog>
  );
}
