import { afterEach, describe, expect, it, vi } from "vitest";
import {
  editRenderDownloadUrl,
  exportEditRender,
  fetchEditDocument,
  fetchEditRenderStatus,
  isBrowserPlayableSourceUrl,
  isEditRenderComplete,
  isEditRenderFailed,
  normalizeEditMediaUrl,
  resolveEditCleanSource,
  watchEditRender,
} from "./edit-api";
import { DEMO_SINGLE_FACE } from "./demo-edits";
import type { Clip } from "@/types";

const sampleClip: Clip = {
  clip_id: "clip_remotion_1",
  start: 0,
  end: 5.04,
  duration_s: 5.04,
  caption: "Test",
  viral_title: "Test clip",
  hashtags: "",
  file_path: "/tmp/clip.mp4",
  file_size_mb: 1,
  created_at: "2026-12-27T00:00:00Z",
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("edit-api media and render helpers", () => {
  it("requests a strict Remotion export for the approval card", async () => {
    const request = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: "job" })));
    vi.stubGlobal("fetch", request);
    await exportEditRender(sampleClip, DEMO_SINGLE_FACE, { idempotencyKey: "abc", requireRemotion: true });
    expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({
      require_remotion: true, idempotency_key: "abc",
    });
  });

  it("stops status requests after completion and on unmount", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("window", { setTimeout, clearTimeout });
    const request = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: "running" })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: "done" })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: "queued" })));
    vi.stubGlobal("fetch", request);
    const update = vi.fn();
    const stop = watchEditRender("job", update);
    await vi.advanceTimersByTimeAsync(10000);
    expect(update.mock.calls.map(([job]) => job.status)).toEqual(["running", "done"]);
    expect(request).toHaveBeenCalledTimes(2);
    stop();
    const unmount = watchEditRender("next", update);
    unmount();
    await vi.advanceTimersByTimeAsync(10000);
    expect(update).toHaveBeenCalledTimes(2);
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("normalizes browser-playable media URLs and ignores local filesystem paths", () => {
    vi.stubGlobal("window", { location: { origin: "https://relativclips.com" } });
    expect(normalizeEditMediaUrl("/tmp/source.mp4")).toBeNull();
    expect(normalizeEditMediaUrl("/srv/relativ/video.mp4")).toBeNull();
    expect(isBrowserPlayableSourceUrl("/tmp/source.mp4")).toBe(false);

    expect(normalizeEditMediaUrl("/api/v1/edit/c1/source")).toBe("/api/proxy/api/v1/edit/c1/source");
    expect(normalizeEditMediaUrl("https://cdn.example.com/clean.mp4")).toBe("https://cdn.example.com/clean.mp4");
    expect(normalizeEditMediaUrl("/videos/audience-network.mp4")).toBe("/videos/audience-network.mp4");
  });

  it("extracts source_url from GET /api/v1/edit/{clip_id}", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            clip_id: "clip_remotion_1",
            edit: DEMO_SINGLE_FACE,
            source_url: "/api/v1/edit/clip_remotion_1/source",
            sfx_urls: { impact: "/api/v1/edit/sfx/impact" },
            stages: [{ name: "preview_ready" }],
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    const res = await fetchEditDocument("clip_remotion_1");
    expect(res.ok).toBe(true);
    expect(res.sfxUrls?.impact).toContain("/api/v1/edit/sfx/impact");
    expect(res.sourceUrl).toBe("/api/v1/edit/clip_remotion_1/source");
  });

  it("resolves clean source via sourceUrl, playable proxy_path, or authenticated /source probe", async () => {
    vi.stubGlobal("window", { location: { origin: "https://relativclips.com" } });
    expect(
      await resolveEditCleanSource("c1", { ok: true, sourceUrl: "/api/v1/edit/c1/source" }, null),
    ).toBe("/api/proxy/api/v1/edit/c1/source");

    expect(
      await resolveEditCleanSource(
        "c1",
        { ok: true },
        { source: { path: "/tmp/a.mp4", sha256: "x", proxy_path: "https://cdn.example.com/clean.mp4" } },
      ),
    ).toBe("https://cdn.example.com/clean.mp4");

    expect(await resolveEditCleanSource("c1", {
      ok: true, sourceAvailable: false, sourceUrl: "/api/v1/edit/c1/source",
    })).toBeNull();

    const fetchMock = vi.fn().mockResolvedValueOnce(new Response(null, { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await resolveEditCleanSource("c1", { ok: true }, null)).toBe(
      "/api/proxy/api/v1/edit/c1/source",
    );
    expect(fetchMock.mock.calls[0][0]).toBe("/api/proxy/api/v1/edit/c1/source");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "HEAD" });
  });

  it("computes Remotion render download URLs and status predicates", () => {
    vi.stubGlobal("window", { location: { origin: "https://relativclips.com" } });
    expect(editRenderDownloadUrl("job_1")).toBe("/api/proxy/api/v1/edit/renders/job_1/download");
    expect(editRenderDownloadUrl("job_1", "/api/v1/edit/renders/job_1")).toBe(
      "/api/proxy/api/v1/edit/renders/job_1/download",
    );
    expect(editRenderDownloadUrl("job_1", "/api/v1/edit/renders/job_1/download")).toBe(
      "/api/proxy/api/v1/edit/renders/job_1/download",
    );
    expect(editRenderDownloadUrl("job_1", "https://r2.example.com/out.mp4")).toBe(
      "https://r2.example.com/out.mp4",
    );

    expect(isEditRenderComplete("complete")).toBe(true);
    expect(isEditRenderComplete("completed")).toBe(true);
    expect(isEditRenderComplete("done")).toBe(true);
    expect(isEditRenderComplete("running")).toBe(false);
    expect(isEditRenderFailed("failed")).toBe(true);
    expect(isEditRenderFailed("queued")).toBe(false);
  });

  it("fetches render status and refuses legacy remake fallback when allowFallback is false", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            job_id: "job_9",
            status: "complete",
            download_url: "/api/v1/edit/renders/job_9",
            download_mp4_url: "/api/v1/edit/renders/job_9/download",
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      ),
    );
    const status = await fetchEditRenderStatus("job_9");
    expect(status.status).toBe("complete");
    expect(status.download_url).toBe("/api/v1/edit/renders/job_9/download");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Render route missing" }), {
          status: 404,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    await expect(
      exportEditRender(sampleClip, DEMO_SINGLE_FACE, {
        idempotencyKey: "k1",
        allowFallback: false,
      }),
    ).rejects.toThrow("Render route missing");
  });
});
