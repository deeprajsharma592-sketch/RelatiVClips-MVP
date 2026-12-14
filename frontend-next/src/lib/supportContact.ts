import { apiPath } from "./apiBase";

export const SUPPORT_EMAIL = "support@tryrelativ.com";

type Inquiry = { email: string; subject: string; message: string };

export function supportDraft({ email, subject, message }: Inquiry) {
  const body = `Reply to: ${email.trim()}\r\n\r\n${message.trim()}`;
  return `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(subject.trim())}&body=${encodeURIComponent(body)}`;
}

export class SupportDeliveryError extends Error {}

export async function submitSupportMessage(inquiry: Inquiry): Promise<string> {
  const failure = `Couldn’t confirm delivery. Your message is still here. Please email ${SUPPORT_EMAIL} directly.`;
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
    throw new SupportDeliveryError("The contact service couldn’t forward your message. Open the draft below and press Send in your email app.");
  }
  if (receipt?.ok !== true || typeof receipt.id !== "string" || !receipt.id) throw new SupportDeliveryError(failure);
  if (receipt.email_sent !== true) {
    const relayRes = await fetch(`https://formsubmit.co/ajax/${SUPPORT_EMAIL}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        email: inquiry.email.trim(),
        subject: inquiry.subject.trim(),
        message: inquiry.message.trim(),
        _replyto: inquiry.email.trim(),
        _subject: `[RelatiV Support] ${inquiry.subject.trim()}`,
        _template: "table",
        _captcha: "false",
      }),
      signal: AbortSignal.timeout(15000),
    }).catch(() => null);
    const relayData = await relayRes?.json().catch(() => null);
    if (relayRes?.ok && (relayData?.success === "true" || relayData?.success === true)) {
      return receipt.id;
    }
    throw new SupportDeliveryError(
      relayData?.message && relayData?.success === "false"
        ? `Request ${receipt.id} was recorded. ${relayData.message}`
        : `Request ${receipt.id} was recorded, but email delivery failed. Please email ${SUPPORT_EMAIL} directly.`,
    );
  }
  return receipt.id;
}
