"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, LogOut, Mail } from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import { getAccountPlan } from "@/lib/account-plan";
import { type UserRole } from "@/lib/auth";
import { resendVerification } from "@/lib/api";

const ROLES: Record<UserRole, { name: string; dashboard: string }> = {
  creator: { name: "Creator", dashboard: "/dashboard" },
  brand: { name: "D2C Brand", dashboard: "/brands/dashboard" },
  clipper: { name: "Paying Clipper", dashboard: "/clippers/dashboard" },
};

export default function AccountPage() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const [resendState, setResendState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [resendError, setResendError] = useState("");

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  useEffect(() => {
    if (resendState !== "sent") return;
    const timeout = window.setTimeout(() => setResendState("idle"), 5000);
    return () => window.clearTimeout(timeout);
  }, [resendState]);

  async function handleResendVerification() {
    setResendState("sending");
    setResendError("");
    try {
      await resendVerification();
      setResendState("sent");
    } catch (error: unknown) {
      setResendError(error instanceof Error ? error.message : "Could not send the email. Try again shortly.");
      setResendState("error");
    }
  }

  if (loading || !user) {
    return (
      <section className="grid min-h-[70vh] place-items-center bg-[#161617] px-6 text-sm text-zinc-400" role="status">
        {loading ? "Loading your account…" : "Redirecting to sign in…"}
      </section>
    );
  }

  const role = ROLES[user.role];
  const plan = user.profile_pending ? null : getAccountPlan(user.plan_tier);
  const profileFields = Object.entries(user.profile);
  const initials = user.name.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase() || "?";

  return (
    <section className="min-h-screen bg-[#161617] px-5 pb-20 pt-28 text-zinc-100 sm:px-8">
      <div className="mx-auto max-w-3xl">
        <Link href={role.dashboard} className="inline-flex items-center gap-2 text-sm text-zinc-400 hover:text-white">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to dashboard
        </Link>

        <header className="flex flex-col items-center py-10 text-center sm:py-14">
          <div aria-hidden="true" className="grid size-24 place-items-center rounded-full bg-[#414749] text-3xl font-medium text-white">
            {initials}
          </div>
          <h1 className="mt-5 break-words text-3xl font-semibold tracking-tight">{user.name}</h1>
          <p className="mt-2 break-all text-sm text-zinc-400">{user.email}</p>
        </header>

        <dl className="grid grid-cols-3 divide-x divide-white/10 rounded-2xl border border-white/10 bg-[#1d1d1f] text-center">
          <div className="px-2 py-4">
            <dt className="text-xs text-zinc-400">Current plan</dt>
            <dd className="mt-1 text-sm font-semibold">{plan?.name ?? "—"}</dd>
          </div>
          <div className="px-2 py-4">
            <dt className="text-xs text-zinc-400">Credits</dt>
            <dd className="mt-1 text-sm font-semibold tabular-nums">{user.profile_pending ? "—" : user.credit_balance.toLocaleString()}</dd>
          </div>
          <div className="px-2 py-4">
            <dt className="text-xs text-zinc-400">Role</dt>
            <dd className="mt-1 text-sm font-semibold">{role.name}</dd>
          </div>
        </dl>

        {!user.is_verified && (
          <div className="mt-6 flex items-start gap-3 rounded-2xl border border-white/10 bg-[#202022] p-4 text-sm">
            <Mail size={18} className="mt-0.5 shrink-0 text-zinc-400" aria-hidden="true" />
            <div>
              <p className="font-medium">Verify your email</p>
              <p className="mt-1 text-zinc-400">Check your inbox for the verification link.</p>
              <button type="button" onClick={handleResendVerification} disabled={resendState === "sending" || resendState === "sent"} className="mt-2 underline underline-offset-4 disabled:opacity-60">
                {resendState === "sending" ? "Sending…" : "Resend verification email"}
              </button>
              <p role="status" className="text-zinc-300">{resendState === "sent" && "Verification email sent."}</p>
              {resendState === "error" && <p role="alert" className="mt-1 text-rose-300">{resendError}</p>}
            </div>
          </div>
        )}

        <section className="mt-8">
          <h2 className="mb-3 text-base font-semibold">Account details</h2>
          <dl className="divide-y divide-white/10 rounded-2xl border border-white/10 bg-[#1d1d1f] px-4 sm:px-5">
            {[
              ["Member since", new Date(user.created_at).toLocaleDateString()],
              ["Last sign-in", user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "—"],
              ...profileFields,
            ].map(([label, value], index) => (
              <div key={index} className="flex items-start justify-between gap-4 py-3.5 text-sm">
                <dt className="min-w-0 break-words text-zinc-400">{String(label).replaceAll("_", " ")}</dt>
                <dd className="min-w-0 break-words text-right">{formatValue(value)}</dd>
              </div>
            ))}
          </dl>
        </section>

        <div className="mt-6 flex flex-wrap items-center gap-3 text-sm">
          {user.role === "creator" && <Link href="/creators/taste" className="rounded-lg border border-white/10 px-3 py-2 hover:bg-white/5">Taste profile</Link>}
          {plan?.isFree && <Link href="/plans" className="rounded-lg border border-white/10 px-3 py-2 hover:bg-white/5">View plans</Link>}
          <Link href="/" className="rounded-lg px-3 py-2 text-zinc-400 hover:text-white">Back to home</Link>
          <button type="button" onClick={() => void logout()} className="ml-auto inline-flex items-center gap-2 rounded-lg border border-white/10 px-3 py-2 hover:bg-white/5">
            <LogOut size={15} aria-hidden="true" /> Sign out
          </button>
        </div>
      </div>
    </section>
  );
}

function formatValue(value: unknown): string {
  if (value == null || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return value.toLocaleString();
  return String(value);
}
