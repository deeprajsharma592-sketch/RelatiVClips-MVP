import { afterEach, expect, it, vi } from "vitest";
import { submitSupportMessage, supportDraft, SupportDeliveryError } from "./supportContact";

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

it("offers an email draft for the legacy production acknowledgment", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ ok: true, message: "Message received." })));
  await expect(submitSupportMessage(inquiry)).rejects.toBeInstanceOf(SupportDeliveryError);
  const draft = new URL(supportDraft({ ...inquiry, message: "One & two\n#3 + 4?" }));
  expect(draft.pathname).toBe("support@tryrelativ.com");
  expect(draft.searchParams.get("subject")).toBe(inquiry.subject);
  expect(draft.searchParams.get("body")).toContain("One & two\n#3 + 4?");
});
