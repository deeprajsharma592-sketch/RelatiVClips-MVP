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

export function supportDraft({ email, subject, message }: Inquiry, client: "gmail" | "mail" = "gmail") {
  const body = `Reply to: ${email.trim()}\r\n\r\n${message.trim()}`;
  const title = subject.trim().replace(/[\r\n]+/g, " ");
  if (client === "mail") {
    return `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;
  }
  return gmailComposeUrl({ subject: title, body });
}

export const SUPPORT_GMAIL_URL = gmailComposeUrl({
  subject: "RelatiV Support Request",
});

export class SupportDeliveryError extends Error {}

export async function sendSupportOrOpenGmail(inquiry: Inquiry): Promise<string> {
  try {
    return await submitSupportMessage(inquiry);
  } catch (error) {
    if (error instanceof SupportDeliveryError) {
      // Browsers can block tabs after an async request. Leave the form and
      // explicit compose links available whether or not the new tab opens.
      window.open(supportDraft(inquiry), "_blank", "noopener,noreferrer");
    }
    throw error;
  }
}

export async function submitSupportMessage(inquiry: Inquiry): Promise<string> {
  const failure =
    "Couldn’t confirm delivery. Your message is still here.";
  if (inquiry.email.length > 200 || inquiry.subject.length > 200 || inquiry.message.length > 4000) {
    throw new Error("Use up to 200 characters for the email and subject, and 4,000 for the message.");
  }

  const response = await fetch(apiPath("/api/v1/support/contact"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(inquiry),
    signal: AbortSignal.timeout(30000),
  }).catch(() => null);

  if (response?.status === 429) throw new SupportDeliveryError("Too many messages. Please try again in a minute.");
  if (response?.status === 422) throw new Error("Please check your email, subject and message.");
  if (!response?.ok) throw new SupportDeliveryError(failure);

  const receipt = await response.json().catch(() => null);
  // The older intake handler acknowledges a request but discards its body.
  if (receipt?.ok === true && !receipt.id && receipt.email_sent === undefined) {
    throw new SupportDeliveryError(
      "The contact service couldn’t forward your message. You can send it manually below.",
    );
  }
  if (receipt?.ok !== true || typeof receipt.id !== "string" || !receipt.id) {
    throw new SupportDeliveryError(failure);
  }
  if (receipt.email_sent !== true) {
    if (receipt.recorded === false) throw new SupportDeliveryError(failure);
    throw new SupportDeliveryError(
      `Request ${receipt.id} was recorded, but email delivery is unconfirmed.`,
    );
  }
  return receipt.id;
}
