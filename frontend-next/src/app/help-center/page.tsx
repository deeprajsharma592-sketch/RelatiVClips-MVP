"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import {
  HelpCircle,
  ArrowLeft,
  Mail,
  AlertCircle,
  Copy,
  Check,
  ChevronDown,
  LifeBuoy,
} from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import {
  supportDraft,
  sendSupportOrOpenGmail,
  SupportDeliveryError,
  SUPPORT_EMAIL,
  SUPPORT_GMAIL_URL,
} from "@/lib/supportContact";

const CATEGORIES = [
  "Video Processing / Stuck Job",
  "Billing & Credits",
  "YouTube & Social Publishing",
  "API Access & Webhooks",
  "Account & Privacy",
  "Bug Report",
];

const FAQS = [
  {
    q: "My video is taking longer than expected to process. What should I do?",
    a: "Processing time depends on video length and queue activity. Check progress on Studio Home. If it stops updating, send us the task ID and the last step you saw.",
  },
  {
    q: "How do credits work when generating clips?",
    a: "RelatiV reserves credits when a job starts and returns unused credits when it finishes. Open the credit balance at the top of Studio to check usage. Optional AI polish and remakes use extra credits.",
  },
  {
    q: "How do I schedule clips directly to YouTube Shorts?",
    a: "In Studio, open Social accounts and connect YouTube. Open Calendar, choose a date, select your clip and channel, then check the time and visibility before scheduling.",
  },
  {
    q: "How can I export or delete my feedback and preference data?",
    a: "You can export or permanently erase your feedback history at any time via your account privacy settings or by emailing our support team from your registered address.",
  },
];

export default function HelpCenterPage() {
  const { user } = useAuth();

  const [enteredEmail, setEmail] = useState<string>();
  const email = enteredEmail ?? user?.email ?? "";
  const [category, setCategory] = useState(CATEGORIES[0]);
  const [priority, setPriority] = useState<"Normal" | "High">("Normal");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [ticketId, setTicketId] = useState("");
  const [showDraft, setShowDraft] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedEmail, setCopiedEmail] = useState(false);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  const handleCopyEmail = async () => {
    try {
      await navigator.clipboard.writeText(SUPPORT_EMAIL);
      setCopiedEmail(true);
      setTimeout(() => setCopiedEmail(false), 2000);
    } catch {
      // ignore
    }
  };

  const inquiry = {
    email: email.trim(),
    subject: `[${category} · ${priority}] ${subject.trim()}`,
    message: description.trim(),
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (submitting) return;
    setShowDraft(false);
    if (!inquiry.email || !subject.trim() || !inquiry.message) {
      setError("Please fill in your email, subject, and issue description.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      setTicketId(await sendSupportOrOpenGmail(inquiry));
      setSubject("");
      setDescription("");
    } catch (err) {
      setShowDraft(err instanceof SupportDeliveryError);
      setError(err instanceof Error ? err.message : "Could not send your message.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="min-h-screen bg-[#F6F3EC] text-[#141519] pt-28 pb-24">
      <div className="mx-auto max-w-6xl px-6">
        {/* Top Bar */}
        <div className="mb-10 flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 rounded-lg border border-[#141519]/12 bg-white px-3.5 py-2 text-xs text-[#4B5260] transition hover:border-[#141519]/25 hover:text-[#141519]"
          >
            <ArrowLeft size={14} />
            Back to Studio
          </Link>
          <span className="inline-flex items-center gap-2 rounded-full border border-[#B45309]/25 bg-[#B45309]/10 px-3 py-1 font-mono text-[11px] font-medium text-[#B45309]">
            <HelpCircle size={12} />
            Help Center & Support
          </span>
        </div>

        {/* Hero */}
        <section className="border-b border-[#141519]/10 pb-10">
          <h1 className="font-display text-4xl font-semibold tracking-tight text-[#141519] sm:text-5xl">
            How can we help?
          </h1>
          <p className="mt-4 max-w-2xl text-base text-[#4B5260]">
            Send a message below or email us at{" "}
            <a
              href={`mailto:${SUPPORT_EMAIL}`}
              className="font-medium text-[#2546D8] underline underline-offset-4"
            >
              {SUPPORT_EMAIL}
            </a>
            .
          </p>
        </section>

        {/* Main 2-Col Grid: Ticket Form + Email/FAQ */}
        <section className="mt-12 grid gap-10 lg:grid-cols-12">
          {/* Left: Email Support */}
          <div className="lg:col-span-7">
            <div className="rounded-xl border border-[#141519]/10 bg-white p-6 sm:p-8 shadow-xs">
              <div className="flex items-center gap-2.5 border-b border-[#141519]/10 pb-4">
                <LifeBuoy size={18} className="text-[#B45309]" />
                <h2 className="font-display text-xl font-semibold text-[#141519]">Email Support</h2>
              </div>

              {ticketId ? (
                <div role="status" className="mt-6 space-y-3">
                  <p className="font-semibold">Message sent to support</p>
                  <p className="text-sm text-[#4B5260]">Your ticket reference is {ticketId}.</p>
                  <button type="button" className="text-sm font-medium text-[#2546D8] underline" onClick={() => setTicketId("")}>
                    Send another message
                  </button>
                </div>
              ) : (
                <form onSubmit={handleSubmit} className="mt-6">
                  <fieldset disabled={submitting} className="min-w-0 space-y-5">
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div>
                        <label htmlFor="support-email" className="mb-1.5 block text-xs font-medium text-[#4B5260]">
                          Your Email
                        </label>
                        <input
                          type="email"
                          required
                          id="support-email"
                          value={email}
                          onChange={(e) => setEmail(e.target.value)}
                          placeholder="you@company.com"
                          className="w-full rounded-lg border border-[#141519]/15 bg-[#FAF8F3] px-3.5 py-2.5 text-sm text-[#141519] placeholder:text-[#8A919E] focus:border-[#2546D8] focus:outline-none"
                        />
                      </div>
                      <div>
                        <label htmlFor="support-category" className="mb-1.5 block text-xs font-medium text-[#4B5260]">
                          Issue Category
                        </label>
                        <select
                          id="support-category"
                          value={category}
                          onChange={(e) => setCategory(e.target.value)}
                          className="w-full rounded-lg border border-[#141519]/15 bg-[#FAF8F3] px-3.5 py-2.5 text-sm text-[#141519] focus:border-[#2546D8] focus:outline-none"
                        >
                          {CATEGORIES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="sm:col-span-2">
                        <label htmlFor="support-subject" className="mb-1.5 block text-xs font-medium text-[#4B5260]">
                          Subject
                        </label>
                        <input
                          type="text"
                          required
                          id="support-subject"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          placeholder="Brief summary of the issue"
                          className="w-full rounded-lg border border-[#141519]/15 bg-[#FAF8F3] px-3.5 py-2.5 text-sm text-[#141519] placeholder:text-[#8A919E] focus:border-[#2546D8] focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1.5 block text-xs font-medium text-[#4B5260]">
                          Priority
                        </label>
                        <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-[#141519]/15 bg-[#FAF8F3] p-1">
                          {(["Normal", "High"] as const).map((p) => (
                            <button
                              key={p}
                              type="button"
                              aria-pressed={priority === p}
                              onClick={() => setPriority(p)}
                              className={`rounded-md py-1.5 text-xs font-medium transition ${
                                priority === p
                                  ? p === "High"
                                    ? "bg-amber-600/15 text-amber-900"
                                    : "bg-[#141519] text-[#FAF8F3]"
                                  : "text-[#666E7D] hover:text-[#141519]"
                              }`}
                            >
                              {p}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div>
                      <label htmlFor="support-description" className="mb-1.5 block text-xs font-medium text-[#4B5260]">
                        Issue Details
                      </label>
                      <textarea
                        required
                        rows={5}
                        id="support-description"
                        value={description}
                        onChange={(e) => setDescription(e.target.value)}
                        placeholder="Describe what happened, steps to reproduce, and any Task ID or YouTube URL if applicable..."
                        className="w-full rounded-lg border border-[#141519]/15 bg-[#FAF8F3] px-3.5 py-2.5 text-sm text-[#141519] placeholder:text-[#8A919E] focus:border-[#2546D8] focus:outline-none resize-y"
                      />
                    </div>

                    {error && (
                      <div role="alert" className="space-y-2 text-sm text-[#4B5260]">
                        <p className="flex items-start gap-2"><AlertCircle size={16} className="mt-0.5 shrink-0" />{error}</p>
                        {showDraft && (
                          <>
                            <p>Press Send in Gmail to finish. If no draft opened, use a link below.</p>
                            <div className="flex flex-wrap gap-4 font-medium text-[#2546D8] underline underline-offset-4">
                              <a href={supportDraft(inquiry, "mail")}>Open email app</a>
                              <a href={supportDraft(inquiry)} target="_blank" rel="noopener noreferrer">Open Gmail draft</a>
                            </div>
                          </>
                        )}
                      </div>
                    )}
                    {!showDraft && (
                      <p className="text-xs text-[#4B5260]">
                        If we can’t confirm delivery, we’ll open a Gmail draft for you to send.
                      </p>
                    )}
                    <button type="submit"
                      className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#2546D8] px-4 py-3 text-sm font-semibold text-white hover:bg-[#1D38AC] disabled:opacity-60">
                      <Mail size={16} /> {submitting ? "Sending…" : showDraft ? "Retry sending" : "Send to support"}
                    </button>
                  </fieldset>
                </form>
              )}
            </div>
          </div>

          {/* Right: Mail Support Team + FAQs */}
          <div className="lg:col-span-5 space-y-6">
            {/* Mail our Support Team */}
            <div className="rounded-xl border border-[#141519]/10 bg-white p-6 shadow-xs">
              <div className="flex items-center gap-2.5">
                <Mail size={18} className="text-[#0E7490]" />
                <h2 className="font-display text-lg font-semibold text-[#141519]">
                  Mail Our Support Team
                </h2>
              </div>
              <p className="mt-2 text-sm text-[#4B5260]">
                To include screenshots or recordings, email us directly.
              </p>

              <div className="mt-4 flex items-center justify-between rounded-lg border border-[#141519]/10 bg-[#FAF8F3] px-3.5 py-2.5">
                <span className="font-mono text-xs text-[#141519]">{SUPPORT_EMAIL}</span>
                <button
                  type="button"
                  onClick={handleCopyEmail}
                  className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-[#4B5260] transition hover:bg-[#141519]/[0.06] hover:text-[#141519]"
                >
                  {copiedEmail ? <Check size={13} className="text-[#15803D]" /> : <Copy size={13} />}
                  {copiedEmail ? "Copied" : "Copy"}
                </button>
              </div>

              <a
                href={SUPPORT_GMAIL_URL}
                target="_blank"
                rel="noopener noreferrer"
                title="Compose in Gmail"
                className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg border border-[#0E7490]/30 bg-[#0E7490]/10 px-4 py-2.5 text-sm font-medium text-[#0E7490] transition hover:bg-[#0E7490]/18"
              >
                <Mail size={15} />
                Start a blank email in Gmail
              </a>
            </div>

            {/* Quick Troubleshooting FAQ */}
            <div className="rounded-xl border border-[#141519]/10 bg-white p-6 shadow-xs">
              <h2 className="font-display text-lg font-semibold text-[#141519] mb-4">
                Common Questions
              </h2>
              <div className="divide-y divide-white/10">
                {FAQS.map((item, idx) => {
                  const isOpen = openFaq === idx;
                  return (
                    <div key={item.q} className="py-3 first:pt-0 last:pb-0">
                      <button
                        type="button"
                        onClick={() => setOpenFaq(isOpen ? null : idx)}
                        className="flex w-full items-center justify-between gap-3 text-left text-sm font-medium text-[#141519] hover:text-[#2546D8]"
                      >
                        <span>{item.q}</span>
                        <ChevronDown
                          size={15}
                          className={`shrink-0 text-[#666E7D] transition-transform ${
                            isOpen ? "rotate-180" : ""
                          }`}
                        />
                      </button>
                      {isOpen && (
                        <p className="mt-2 text-xs leading-relaxed text-[#4B5260]">
                          {item.a}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
