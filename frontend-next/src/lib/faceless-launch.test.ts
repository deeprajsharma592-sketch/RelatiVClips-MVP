import { afterEach, expect, it, vi } from "vitest";
import { facelessTaskUrl, submitFaceless } from "./faceless-launch";

afterEach(() => vi.unstubAllGlobals());

it.each([500, 501, 3200])("queues %i characters and resumes by task ID alone", async length => {
  vi.stubGlobal("window", {});
  const post = vi.fn().mockResolvedValue(Response.json({ task_id: "id/1" }, {status: 202}));
  vi.stubGlobal("fetch", post);
  const text = "x".repeat(length);
  const id = await submitFaceless(" " + text, "key");
  expect(post).toHaveBeenCalledWith("/api/proxy/api/v1/faceless/jobs", expect.objectContaining({method:"POST"}));
  expect(JSON.parse(post.mock.calls[0][1].body)).toEqual({
    [length > 500 ? "script" : "topic"]: text, idempotency_key: "key",
  });
  expect(facelessTaskUrl(id)).toBe("/dashboard/workspace?taskId=id%2F1&workflow=faceless&clipCount=1");
  expect(post).toHaveBeenCalledTimes(1);
});

it("rejects invalid input before queueing", async () => {
  const post = vi.fn();
  vi.stubGlobal("fetch", post);
  await expect(submitFaceless(" ", "key")).rejects.toThrow();
  await expect(submitFaceless("x".repeat(3201), "key")).rejects.toThrow();
  expect(post).not.toHaveBeenCalled();
});

it("reports plan limits and does not open unrelated active jobs", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
    detail: {message: "Slots full"}, task_id: "other",
  }, {status:409})));
  await expect(submitFaceless("story", "key")).rejects.toThrow("Slots full");
});
