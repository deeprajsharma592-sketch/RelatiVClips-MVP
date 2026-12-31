import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createUnifiedSession,
  exportUnifiedSession,
  getUnifiedEditStatus,
  redoUnifiedSession,
  resetCreatorMemory,
  reviseUnifiedSession,
  toggleUnifiedSceneLock,
  undoUnifiedSession,
  UnifiedEditApiError,
  unifiedMediaUrl,
  updateCreatorMemory,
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

describe("unified-edit-api client (Phase 5 Milestone 1)", () => {
  it("routes all calls through the same-origin proxy with credentials and never fakes 503 planner responses", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          planner_model: "deepseek-v4.1-flash-1214",
          live_planner_configured: false,
          silent_fixture_fallback: false,
          gateway_base_url: "https://models.jarvislabs.net/v1",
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
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/proxy/api/v1/edit/unified/status",
    );
    expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");

    await expect(
      createUnifiedSession({
        prompt: "",
        transcript_text: "Distribution wins.",
      }),
    ).rejects.toMatchObject({
      name: "UnifiedEditApiError",
      status: 503,
      code: "live_planner_unconfigured",
    } satisfies Partial<UnifiedEditApiError>);
  });

  it("executes Just edit it -> lock -> localized revision -> undo/redo -> explicit export with exact version/hash", async () => {
    const seen: Array<{ url: string; method: string; body?: unknown }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      const body =
        typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      seen.push({ url, method, body });
      return jsonResponse({ ok: true, session_id: "ue_1", version_id: "v1" });
    });

    await createUnifiedSession({
      title: "Paper Boat Reel",
      prompt: "",
      content_type: "product_showcase",
      transcript_text: "This drink has 75 mg caffeine.",
    });
    await toggleUnifiedSceneLock("ue_1", "scene_1", true);
    await reviseUnifiedSession("ue_1", {
      instruction: "Keep product visible with card over speaker",
      target_scene_ids: ["scene_2"],
      remember: false,
    });
    await undoUnifiedSession("ue_1");
    await redoUnifiedSession("ue_1");

    // Verify ZERO export calls happened during Just edit it, lock, revise, undo, redo!
    expect(seen.some((c) => c.url.endsWith("/export"))).toBe(false);

    await exportUnifiedSession("ue_1", "v2", "hash12345678", true);

    const createCall = seen[0];
    expect(createCall.url).toBe("/api/proxy/api/v1/edit/unified/sessions");
    expect((createCall.body as Record<string, unknown>).prompt).toBe("");

    const lockCall = seen[1];
    expect(lockCall.url).toBe(
      "/api/proxy/api/v1/edit/unified/sessions/ue_1/lock",
    );
    expect(lockCall.body).toEqual({ scene_id: "scene_1", locked: true });

    const reviseCall = seen[2];
    expect(reviseCall.url).toBe(
      "/api/proxy/api/v1/edit/unified/sessions/ue_1/revise",
    );
    expect(reviseCall.body).toMatchObject({
      target_scene_ids: ["scene_2"],
      remember: false,
    });

    const exportCall = seen[5];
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
      unifiedMediaUrl("/api/v1/edit/unified/sessions/ue_1/export/exp_1"),
    ).toBe("/api/proxy/api/v1/edit/unified/sessions/ue_1/export/exp_1");
  });

  it("updates and resets editable creator memory through the authenticated proxy", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        jsonResponse({
          creator_defaults: {},
          content_type_prefs: {},
          consent_private_signals: false,
        }),
      );

    await updateCreatorMemory({
      scope: "creator_defaults",
      key: "caption_position",
      value: "lower_third",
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
