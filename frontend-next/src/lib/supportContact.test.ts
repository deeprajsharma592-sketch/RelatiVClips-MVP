import { afterEach, expect, it, vi } from "vitest";
import {
  gmailComposeUrl,
  sendSupportOrOpenGmail,
  submitSupportMessage,
  supportDraft,
  SupportDeliveryError,
  SUPPORT_EMAIL,
} from "./supportContact";

const inquiry = { email: "visitor@example.test", subject: "Clip Credits Request", message: "How do I request credits?" };

afterEach(() => vi.unstubAllGlobals());

it("returns the actual support reference after email acceptance", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ ok: true, id: "msg_1", email_sent: true }));
  vi.stubGlobal("fetch", fetch);
  expect(await submitSupportMessage(inquiry)).toBe("msg_1");
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(inquiry);
});

it("distinguishes a recorded inquiry from a sent email", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ ok: true, id: "msg_2", email_sent: false })));
  await expect(submitSupportMessage(inquiry)).rejects.toThrow("msg_2");
});

it("rejects a missing confirmation and explains rate limits", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("<html>"))
    .mockResolvedValueOnce(new Response(null, { status: 429 })));
  await expect(submitSupportMessage(inquiry)).rejects.toThrow("confirm delivery");
  await expect(submitSupportMessage(inquiry)).rejects.toThrow("Too many");
});

it("offers a Gmail draft for the legacy production acknowledgment", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ ok: true, message: "Message received." })));
  await expect(submitSupportMessage(inquiry)).rejects.toBeInstanceOf(SupportDeliveryError);
  const draft = new URL(supportDraft({ ...inquiry, message: "One & two\n#3 + 4?" }));
  expect(draft.origin).toBe("https://mail.google.com");
  expect(draft.searchParams.get("view")).toBe("cm");
  expect(draft.searchParams.get("to")).toBe(SUPPORT_EMAIL);
  expect(draft.searchParams.get("su")).toBe(inquiry.subject);
  expect(draft.searchParams.get("body")).toContain("One & two\n#3 + 4?");
  expect(draft.searchParams.get("body")).toContain("visitor@example.test");
});

it("builds a plain Gmail compose link with no draft body", () => {
  const url = new URL(gmailComposeUrl());
  expect(url.origin).toBe("https://mail.google.com");
  expect(url.searchParams.get("to")).toBe(SUPPORT_EMAIL);
  expect(url.searchParams.get("su")).toBeNull();
  expect(url.searchParams.get("body")).toBeNull();
});

it("opens a manual email with one recipient and preserves form text", () => {
  const subject = "[Billing & Credits · High] Extra credits + charges?";
  const message = "Line 1\n#2 & cc=other@example.test + 10%";
  const draft = new URL(supportDraft({ ...inquiry, subject, message }, "mail"));
  expect(draft.protocol).toBe("mailto:");
  expect(draft.pathname).toBe("support@tryrelativ.com");
  expect(draft.searchParams.get("subject")).toBe(subject);
  expect(draft.searchParams.get("body")).toBe(`Reply to: ${inquiry.email}\r\n\r\n${message}`);
  expect(draft.searchParams.has("cc")).toBe(false);
});

it("offers a manual draft without claiming a ticket was saved during an outage", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
    ok: true, id: "msg_memory_only", recorded: false, email_sent: false,
  })));
  await expect(submitSupportMessage(inquiry)).rejects.toThrow("Couldn’t confirm delivery");
});

it("uses a single submission and never opens Gmail on success or validation errors", async () => {
  const open = vi.fn();
  vi.stubGlobal("window", { open });
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ ok: true, id: "msg_ok", email_sent: true }))
    .mockResolvedValueOnce(new Response(null, { status: 422 }));
  vi.stubGlobal("fetch", fetch);
  await expect(sendSupportOrOpenGmail(inquiry)).resolves.toBe("msg_ok");
  expect(fetch).toHaveBeenCalledTimes(1);
  await expect(sendSupportOrOpenGmail(inquiry)).rejects.toThrow("Please check");
  expect(open).not.toHaveBeenCalled();
});

it.each(["timeout", "gateway", "unsent"])("opens a prefilled Gmail draft on %s and allows manual fallback", async (failure) => {
  const open = vi.fn().mockReturnValue(null);
  vi.stubGlobal("window", { open });
  vi.stubGlobal("fetch", failure === "timeout" ? vi.fn().mockRejectedValue(new Error("timeout")) :
    vi.fn().mockResolvedValue(failure === "gateway" ? new Response(null, { status: 502 }) :
      Response.json({ ok: true, id: "msg_saved", recorded: true, email_sent: false })));
  await expect(sendSupportOrOpenGmail(inquiry)).rejects.toBeInstanceOf(SupportDeliveryError);
  expect(open).toHaveBeenCalledTimes(1);
  expect(open).toHaveBeenCalledWith(supportDraft(inquiry), "_blank", "noopener,noreferrer");
});
