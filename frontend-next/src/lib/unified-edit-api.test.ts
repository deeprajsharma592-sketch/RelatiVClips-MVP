import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createUnifiedSession,
  parsePreferenceValue,
  pollUnifiedJob,
  startUnifiedSessionJob,
  exportUnifiedSession,
  getUnifiedEditStatus,
  redoUnifiedSession,
  resetCreatorMemory,
  restoreUnifiedAlternateTake,
  reviseUnifiedSession,
  toggleUnifiedSceneLock,
  undoUnifiedSession,
  UnifiedEditApiError,
  unifiedMediaUrl,
  updateCreatorMemory,
  uploadUnifiedMedia,
} from "./unified-edit-api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  vi.stubGlobal("window", {});
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("unified-edit-api client (Phase 5 Milestone 1 + 2)", () => {
  it("routes all calls through the same-origin proxy with credentials and never fakes 503 planner responses", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          planner_model: "deepseek-v4.1-flash-1214",
          live_planner_configured: false,
          silent_fixture_fallback: false,
          gateway_base_url: "https://models.jarvislabs.net/v1",
          transcription: { available: true, faster_whisper: false, whisper_cpp: true },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            detail: {
              code: "live_planner_unconfigured",
              message: "Configure JarvisLabs API key for live planning.",
            },
          },
          503,
        ),
      );

    const st = await getUnifiedEditStatus();
    expect(st.live_planner_configured).toBe(false);
    expect(st.silent_fixture_fallback).toBe(false);
    expect(st.transcription?.available).toBe(true);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/proxy/api/v1/edit/unified/status",
    );
    expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");

    await expect(
      createUnifiedSession({
        prompt: "",
        media_ids: ["med_123456"],
      }),
    ).rejects.toMatchObject({
      name: "UnifiedEditApiError",
      status: 503,
      code: "live_planner_unconfigured",
    } satisfies Partial<UnifiedEditApiError>);
  });

  it("uploads raw media_ids, runs Just edit it -> lock -> revise -> restore-take -> undo -> explicit export", async () => {
    const seen: Array<{ url: string; method: string; body?: unknown }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      const body =
        typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
      seen.push({ url, method, body });
      if (url.endsWith("/media")) {
        return jsonResponse({
          media: [{ media_id: "med_a1", filename: "take1.mp4", duration: 4.2 }],
        }, 201);
      }
      return jsonResponse({ ok: true, session_id: "ue_1", version_id: "v1" });
    });

    const f = new File([new Uint8Array([0, 1, 2])], "take1.mp4", { type: "video/mp4" });
    const uploaded = await uploadUnifiedMedia([f]);
    expect(uploaded[0].media_id).toBe("med_a1");

    await createUnifiedSession({
      title: "Paper Boat Reel",
      prompt: "",
      media_ids: ["med_a1"],
      content_type: "product_showcase",
    });
    await toggleUnifiedSceneLock("ue_1", "scene_1", true);
    await reviseUnifiedSession("ue_1", {
      instruction: "Keep product visible with card over speaker",
      target_scene_ids: ["scene_2"],
      remember: false,
    });
    await restoreUnifiedAlternateTake("ue_1", {
      span_id: "span_1",
      alternate_source_id: "med_b2",
    });
    await undoUnifiedSession("ue_1");
    await redoUnifiedSession("ue_1");

    expect(seen.some((c) => c.url.endsWith("/export"))).toBe(false);

    await exportUnifiedSession("ue_1", "v2", "hash12345678", true);

    expect(seen[0].url).toBe("/api/proxy/api/v1/edit/unified/media");
    expect(seen[1].url).toBe("/api/proxy/api/v1/edit/unified/sessions");
    expect((seen[1].body as Record<string, unknown>).media_ids).toEqual(["med_a1"]);
    expect((seen[1].body as Record<string, unknown>).prompt).toBe("");

    expect(seen[4].url).toBe(
      "/api/proxy/api/v1/edit/unified/sessions/ue_1/restore-take",
    );
    expect(seen[4].body).toEqual({
      span_id: "span_1",
      alternate_source_id: "med_b2",
    });

    const exportCall = seen[7];
    expect(exportCall.url).toBe(
      "/api/proxy/api/v1/edit/unified/sessions/ue_1/export",
    );
    expect(exportCall.body).toEqual({
      explicit_export: true,
      approved_version_id: "v2",
      approved_timeline_hash: "hash12345678",
      polish_audio: true,
    });

    expect(
      unifiedMediaUrl("/api/v1/edit/unified/sessions/ue_1/media/med_a1"),
    ).toBe("/api/proxy/api/v1/edit/unified/sessions/ue_1/media/med_a1");
  });

  it("updates and resets editable creator memory through the authenticated proxy", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () =>
        jsonResponse({
          creator_defaults: {},
          content_type_prefs: {},
          consent_private_signals: false,
        }),
      );

    await updateCreatorMemory({
      scope: "creator_defaults",
      key: "caption_y",
      value: parsePreferenceValue("caption_y", "0.76"),
    });
    await resetCreatorMemory({ scope: "all", clear_signals: true });

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/proxy/api/v1/edit/unified/memory",
    );
    expect(fetchMock.mock.calls[0][1]?.method).toBe("PUT");
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/proxy/api/v1/edit/unified/memory/reset",
    );
    expect(fetchMock.mock.calls[1][1]?.method).toBe("POST");
  });
});


it("preserves false and numeric creator defaults and rejects invalid inputs", () => {
  expect(parsePreferenceValue("default_flip_x", "false")).toBe(false);
  expect(parsePreferenceValue("caption_y", "0.76")).toBe(0.76);
  expect(() => parsePreferenceValue("caption_y", "lower_third")).toThrow();
  expect(() => parsePreferenceValue("default_flip_x", "nope")).toThrow();
});

it("starts HTTP 202 editing jobs and polls stage progress until completion", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({
        job_id: "uej_demo_1",
        kind: "create_session",
        status: "queued",
        stage: "upload_complete",
        progress_pct: 15,
        stages: [{ key: "upload_complete", label: "Upload complete", status: "done" }],
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({
        job_id: "uej_demo_1",
        kind: "create_session",
        status: "running",
        stage: "planning_edit",
        progress_pct: 84,
        stages: [{ key: "planning_edit", label: "Planning your edit", status: "active" }],
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({
        job_id: "uej_demo_1",
        kind: "create_session",
        status: "completed",
        stage: "preparing_preview",
        progress_pct: 100,
        stages: [{ key: "preparing_preview", label: "Preparing preview", status: "done" }],
        result: { session_id: "ue_async_1", version_id: "v1" },
      }),
    });
  vi.stubGlobal("fetch", fetchMock);
  try {
    const started = await startUnifiedSessionJob({ title: "Async", media_ids: ["med_1"] });
    expect(started.job_id).toBe("uej_demo_1");
    const seen: number[] = [];
    const done = await pollUnifiedJob("uej_demo_1", {
      intervalMs: 1,
      onProgress: (j) => seen.push(j.progress_pct),
    });
    expect(done.status).toBe("completed");
    expect(seen).toEqual([84, 100]);
  } finally {
    vi.unstubAllGlobals();
  }
});
