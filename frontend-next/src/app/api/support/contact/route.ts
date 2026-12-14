import { NextRequest, NextResponse } from "next/server";
import { getBackendBase } from "@/lib/backend-base";

const SUPPORT_EMAIL = process.env.SUPPORT_EMAIL || "support@tryrelativ.com";

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function sendViaResend(apiKey: string, email: string, subject: string, message: string) {
  const from = process.env.EMAIL_FROM || process.env.RESEND_FROM || "RelatiV <noreply@relativclips.com>";
  const res = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from,
      to: [SUPPORT_EMAIL],
      reply_to: email,
      subject: `[RelatiV Support] ${subject}`,
      html: `<h3>New support message</h3><p><strong>From:</strong> ${escapeHtml(email)}</p><p><strong>Subject:</strong> ${escapeHtml(subject)}</p><hr><p>${escapeHtml(message).replace(/\n/g, "<br>")}</p>`,
      text: `From: ${email}\nSubject: ${subject}\n\n${message}`,
    }),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    return { ok: false, provider: "resend", detail: `HTTP ${res.status}: ${detail.slice(0, 200)}` };
  }
  return { ok: true, provider: "resend", detail: "Sent via Resend" };
}

async function sendViaPostmark(token: string, email: string, subject: string, message: string) {
  const from = process.env.EMAIL_FROM || "RelatiV <noreply@relativclips.com>";
  const res = await fetch("https://api.postmarkapp.com/email", {
    method: "POST",
    headers: {
      "X-Postmark-Server-Token": token,
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      From: from,
      To: SUPPORT_EMAIL,
      ReplyTo: email,
      Subject: `[RelatiV Support] ${subject}`,
      HtmlBody: `<h3>New support message</h3><p><strong>From:</strong> ${escapeHtml(email)}</p><p><strong>Subject:</strong> ${escapeHtml(subject)}</p><hr><p>${escapeHtml(message).replace(/\n/g, "<br>")}</p>`,
      TextBody: `From: ${email}\nSubject: ${subject}\n\n${message}`,
    }),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    return { ok: false, provider: "postmark", detail: `HTTP ${res.status}: ${detail.slice(0, 200)}` };
  }
  return { ok: true, provider: "postmark", detail: "Sent via Postmark" };
}

async function sendViaFormSubmit(email: string, subject: string, message: string) {
  const res = await fetch(`https://formsubmit.co/ajax/${encodeURIComponent(SUPPORT_EMAIL)}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      Origin: "https://www.relativclips.com",
      Referer: "https://www.relativclips.com/contact",
    },
    body: JSON.stringify({
      email,
      subject,
      message,
      _replyto: email,
      _subject: `[RelatiV Support] ${subject}`,
      _template: "table",
      _captcha: "false",
    }),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || data?.success === "false" || data?.success === false) {
    return {
      ok: false,
      provider: "formsubmit",
      detail: data?.message || `HTTP ${res.status}`,
    };
  }
  return {
    ok: true,
    provider: "formsubmit",
    detail: data?.message || "Sent via FormSubmit",
  };
}

export async function POST(req: NextRequest) {
  const body = await req.json().catch(() => null);
  const email = typeof body?.email === "string" ? body.email.trim() : "";
  const subject = typeof body?.subject === "string" ? body.subject.trim() : "";
  const message = typeof body?.message === "string" ? body.message.trim() : "";

  if (!email || !subject || !message) {
    return NextResponse.json(
      { detail: "All fields are required. Please fill in your email, subject, and message." },
      { status: 400 },
    );
  }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    return NextResponse.json({ detail: "Please enter a valid email address." }, { status: 400 });
  }

  // Forward to backend in parallel (best-effort) so backend logs/admin still record it.
  const backendForward = fetch(`${getBackendBase()}/api/v1/support/contact`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, subject, message }),
  }).catch(() => null);

  let result: { ok: boolean; provider: string; detail: string } = {
    ok: false,
    provider: "none",
    detail: "No provider attempted",
  };

  const resendKey = (process.env.RESEND_API_KEY || "").trim();
  const postmarkToken = (process.env.POSTMARK_TOKEN || "").trim();

  if (resendKey) {
    result = await sendViaResend(resendKey, email, subject, message);
  }
  if (!result.ok && postmarkToken) {
    result = await sendViaPostmark(postmarkToken, email, subject, message);
  }
  if (!result.ok) {
    result = await sendViaFormSubmit(email, subject, message);
  }

  await backendForward;

  if (!result.ok) {
    return NextResponse.json(
      {
        detail: `Could not deliver message right now (${result.detail}). Please email ${SUPPORT_EMAIL} directly.`,
        email_sent: false,
        email_provider: result.provider,
      },
      { status: 502 },
    );
  }

  return NextResponse.json({
    ok: true,
    email_sent: true,
    email_provider: result.provider,
    email_detail: result.detail,
    message: "Message received. We'll respond within 24 hours.",
  });
}
