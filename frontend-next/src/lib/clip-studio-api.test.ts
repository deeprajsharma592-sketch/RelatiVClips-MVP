import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ClipStudioError, exportEditRender, fetchActiveBatches, fetchEditDocument, fetchTaskStatus,
  pollTaskStatus, queueRemake, requestDownloadTicket, submitClipFeedback,
  type ClipRemakePayload, type EditDocument, type FeedbackPayload,
} from "./clip-studio-api";

const fetchMock = vi.fn<typeof fetch>();
const origin = "https://studio.example";
const clip = {
  clip_id: "clip/1", start: 1, end: 5, duration_s: 4, engagement_score: 0,
  caption: "Hello", viral_title: "Title", hashtags: "#hello",
};

beforeEach(() => {
  vi.stubGlobal("window", { location: { origin } });
  vi.stubGlobal("fetch", fetchMock.mockReset());
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Clip Studio", () => {
  it("loads active summaries and progressive clips through the authenticated proxy", async () => {
    const task = { task_id: "task/1", status: "processing", progress: 20 };
    fetchMock.mockResolvedValueOnce(Response.json({ active: true, tasks: [task] }))
      .mockResolvedValueOnce(Response.json({ ...task, clips: [clip] }));
    expect(await fetchActiveBatches()).toEqual([{ ...task, clips: [] }]);
    expect((await fetchTaskStatus(task.task_id)).clips).toEqual([
      { ...clip, duration: 4, score: 0, status: "complete" },
    ]);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/proxy/api/v1/process/active",
      expect.objectContaining({ credentials: "include", cache: "no-store" }));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/proxy/api/v1/status/task%2F1", expect.anything());
  });

  it("does not disguise a 401 as an empty batch list", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 401 }));
    await expect(fetchActiveBatches()).rejects.toMatchObject({ name: "ClipStudioError", status: 401 });
  });

  it("posts feedback codes without adding points", async () => {
    const payload: FeedbackPayload = { event_type: "dislike", reason_codes: ["no_context"] };
    fetchMock.mockResolvedValueOnce(Response.json({ points: -2 }));
    expect(await submitClipFeedback(clip.clip_id, payload)).toEqual({ points: -2 });
    expect(fetchMock).toHaveBeenCalledWith("/api/proxy/api/v1/clips/clip%2F1/feedback",
      expect.objectContaining({ method: "POST", body: JSON.stringify(payload) }));
  });

  it.each([[409, "Already rendering"], [402, { message: "Not enough credits" }]] as const)(
    "preserves HTTP %i and its detail", async (status, detail) => {
      fetchMock.mockResolvedValueOnce(Response.json({ detail }, { status }));
      const result = queueRemake(clip.clip_id, { start: 0, end: 4 } as ClipRemakePayload);
      await expect(result).rejects.toBeInstanceOf(ClipStudioError);
      await expect(result).rejects.toMatchObject({ status, message: typeof detail === "string" ? detail : detail.message });
    },
  );

  it.each(["complete", "failed"])("stops polling after %s", async (status) => {
    vi.useFakeTimers();
    fetchMock.mockResolvedValueOnce(Response.json({ status: "processing" }))
      .mockResolvedValueOnce(Response.json({ status }));
    const update = vi.fn();
    const error = vi.fn();
    pollTaskStatus("task", update, error, 100);
    await vi.advanceTimersByTimeAsync(1000);
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ status }));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(error).not.toHaveBeenCalled();
  });

  it("cancels in-flight polling without notifying a disposed view", async () => {
    vi.useFakeTimers();
    fetchMock.mockResolvedValueOnce(Response.json({ status: "processing" }));
    const update = vi.fn();
    const error = vi.fn();
    const stop = pollTaskStatus("task", update, error, 100);
    stop();
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(update).not.toHaveBeenCalled();
    expect(error).not.toHaveBeenCalled();
  });

  it.each([
    [`${origin}/download/clip?v=1`, "/api/proxy/download/clip?v=1"],
    ["/api/v1/download/clip?v=2", "/api/proxy/api/v1/download/clip?v=2"],
    ["https://media.example/download/clip?v=3", "https://media.example/download/clip?v=3"],
  ])("normalizes download ticket %s", async (url, expected) => {
    fetchMock.mockResolvedValueOnce(Response.json({ url, expires_in: 900 }));
    expect(await requestDownloadTicket(clip.clip_id)).toEqual({ url: expected, expires_in: 900 });
    expect(fetchMock).toHaveBeenCalledWith("/api/proxy/api/v1/download-ticket/clip%2F1?download=1", expect.anything());
  });

  it("loads the edit and submits one idempotent render", async () => {
    const edit = { duration: 4 } as EditDocument;
    fetchMock.mockResolvedValueOnce(Response.json({ edit }))
      .mockResolvedValueOnce(Response.json({ job_id: "job" }, { status: 202 }));
    expect(await fetchEditDocument(clip.clip_id)).toMatchObject({ ok: true, doc: edit });
    expect(await exportEditRender(clip, edit, { idempotencyKey: "retry" })).toMatchObject({ jobId: "job", fallback: false });
    expect(fetchMock).toHaveBeenLastCalledWith("/api/proxy/api/v1/edit/clip%2F1/render", expect.objectContaining({
      method: "POST", body: JSON.stringify({ edit, idempotency_key: "retry", schema_version: "1.0.0" }),
    }));
  });
});
