import { apiPath } from "./apiBase";

export const SUPPORT_EMAIL = "support@tryrelativ.com";

type Inquiry = { email: string; subject: string; message: string };

/**
 * Gmail compose URL. The support inbox is Google-hosted, and this works even
 * when the visitor has no desktop mail app configured.
 */
export function gmailComposeUrl({
  subject = "",
  body = "",
  to = SUPPORT_EMAIL,
}: {
  subject?: string;
  body?: string;
  to?: string;
} = {}): string {
  const params = new URLSearchParams({ view: "cm", fs: "1", to });
  if (subject.trim()) params.set("su", subject.trim());
  if (body.trim()) params.set("body", body.trim());
  return `https://mail.google.com/mail/?${params.toString()}`;
}

export function supportDraft({ email, subject, message }: Inquiry) {
  const body = `Reply to: ${email.trim()}\r\n\r\n${message.trim()}`;
  return gmailComposeUrl({ subject: subject.trim(), body });
}

export const SUPPORT_GMAIL_URL = gmailComposeUrl({
  subject: "RelatiV Support Request",
});

export class SupportDeliveryError extends Error {}

export async function submitSupportMessage(inquiry: Inquiry): Promise<string> {
  const failure =
    "Couldn’t confirm delivery. Your message is still here — send it from Gmail below.";
  if (inquiry.email.length > 200 || inquiry.subject.length > 200 || inquiry.message.length > 4000) {
    throw new Error("Use up to 200 characters for the email and subject, and 4,000 for the message.");
  }

  const response = await fetch(apiPath("/api/v1/support/contact"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(inquiry),
    signal: AbortSignal.timeout(30000),
  }).catch(() => null);

  if (response?.status === 429) throw new Error("Too many messages. Please try again in a minute.");
  if (response?.status === 422) throw new Error("Please check your email, subject and message.");
  if (!response?.ok) throw new SupportDeliveryError(failure);

  const receipt = await response.json().catch(() => null);
  // The older intake handler acknowledges a request but discards its body.
  if (receipt?.ok === true && !receipt.id && receipt.email_sent === undefined) {
    throw new SupportDeliveryError(
      "The contact service couldn’t forward your message. Send it from Gmail below instead.",
    );
  }
  if (receipt?.ok !== true || typeof receipt.id !== "string" || !receipt.id) {
    throw new SupportDeliveryError(failure);
  }
  if (receipt.email_sent !== true) {
    throw new SupportDeliveryError(
      `Request ${receipt.id} was recorded, but email delivery failed. Send it from Gmail below instead.`,
    );
  }
  return receipt.id;
}
