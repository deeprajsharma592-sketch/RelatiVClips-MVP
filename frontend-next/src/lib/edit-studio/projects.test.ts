import { afterEach, describe, expect, it, vi } from "vitest";
import { defaultSettings, draftDocument, lookDocument, openStudioProject, projectLinks, RecordingUnavailable, revisionDocument, studioLibrary, type StudioProject } from "./projects";
import { loadFixture12s } from "./fixtures/fixture-12s";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("Studio drafts", () => {
  it("polls the run before reading its document", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({status: "running"}))
      .mockResolvedValueOnce(Response.json({status: "done"}))
      .mockResolvedValueOnce(Response.json({clip_id: "recording"}));
    vi.stubGlobal("fetch", fetch);
    const doc = draftDocument("abc", new AbortController().signal);
    await vi.advanceTimersByTimeAsync(1500);
    expect(await doc).toEqual({clip_id: "recording"});
    expect(fetch.mock.calls[2][0]).toMatch(/edit\/runs\/abc\/document$/);
  });

  it("stops polling when cancelled", async () => {
    vi.useFakeTimers();
    const controller = new AbortController();
    const fetch = vi.fn().mockResolvedValue(Response.json({status: "running"}));
    vi.stubGlobal("fetch", fetch);
    const result = expect(draftDocument("abc", controller.signal)).rejects.toMatchObject({name: "AbortError"});
    await vi.advanceTimersByTimeAsync(1);
    controller.abort();
    expect(vi.getTimerCount()).toBe(0);
    await result;
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("surfaces a failed run without requesting a document", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({status: "failed", error: "No audio"}));
    vi.stubGlobal("fetch", fetch);
    await expect(draftDocument("abc", new AbortController().signal)).rejects.toThrow("No audio");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("applies Looks from the same source without destroying the illustrated draft", () => {
    const {doc} = loadFixture12s().props;
    const before = structuredClone(doc);
    const original = lookDocument(doc, "original", false);
    const quiet = lookDocument(doc, "quiet", true);
    const illustrated = lookDocument(doc, "illustrated", false);
    expect(original.captions).toEqual([]);
    expect(quiet.captions).toEqual(before.captions);
    expect(quiet.style).toBe("p3");
    expect(quiet.sfx).toEqual([]);
    expect(quiet.meta?.style_overrides?.low_motion).toBe(true);
    expect(illustrated.hero_text).toEqual(before.hero_text);
    expect(illustrated.source).toEqual(before.source);
    expect(doc).toEqual(before);
  });
});

it("resolves staged preview assets through Edit without exposing local file paths", async () => {
  const {draftPreview} = await import("./projects");
  const {doc} = loadFixture12s().props;
  const proxy = "/api/v1/edit/matte/" + "a".repeat(64) + "/cutout_1_proxy.webm";
  const props = draftPreview({
    ...doc,
    matte_ranges: [proxy, "/tmp/private.webm"].map(proxy_path => ({enabled: true, t0: 0, t1: 2, proxy_path})),
    meta: {style_overrides: {broll_cutaways: ["proof.mp4", "../private"].map(src => ({src, t0: 1, t1: 2}))}},
  }, "blob:video");
  expect(Object.keys(props.matteUrls!)).toEqual([proxy]);
  expect(Object.keys(props.brollUrls!)).toEqual(["proof.mp4"]);
  expect(props.brollUrls!["proof.mp4"]).toMatch(/\/edit\/broll\/proof.mp4$/);
});

describe("owner-scoped project restore", () => {
  const link: StudioProject = {
    id: "p", run: "old", revision: "r", title: "talk.mp4",
    look: "quiet", settings: defaultSettings, lowMotion: true,
  };
  const project = {id: "p", clip_id: "clip", latest_revision_id: "r"};
  const doc = {...loadFixture12s().props.doc, clip_id: "clip"};
  const open = () => openStudioProject(link, new AbortController().signal);
  const expired = () => vi.fn()
    .mockResolvedValueOnce(Response.json({project}))
    .mockResolvedValueOnce(Response.json({detail: "edit run not found"}, {status: 404}));

  it("checks accessible media without downloading it on a live run", async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({project}))
      .mockResolvedValueOnce(Response.json({status: "done"}))
      .mockResolvedValueOnce(Response.json(doc))
      .mockResolvedValueOnce(new Response(null));
    vi.stubGlobal("fetch", fetch);
    expect((await open()).project).toEqual(link);
    expect(fetch.mock.calls[3][0]).toMatch(/edit\/clip\/source$/);
    expect(fetch.mock.calls[3][1]).toMatchObject({method: "HEAD", credentials: "include"});
  });

  it("uses the owned clip after expiry and keeps the saved Look and revision", async () => {
    const publicDoc = {...doc, source: {sha256: "a".repeat(64)}};
    const fetch = expired().mockResolvedValueOnce(Response.json({
      edit: publicDoc, source_available: true, clip_id: "clip", run_id: "replacement",
      source_url: "https://untrusted.invalid/video",
    }));
    vi.stubGlobal("fetch", fetch);
    const result = await open();
    expect(result.project).toEqual({...link, run: "replacement"});
    expect(fetch.mock.calls[2][0]).toMatch(/edit\/clip$/);
    expect(result.src).toMatch(/edit\/clip\/source$/);
    expect(result.src).not.toContain("untrusted");
    expect(revisionDocument(result.doc).source?.path).toBe("/api/v1/edit/clip/source");
    expect(result.doc.source?.path).toBeUndefined();
  });

  it.each([401, 403, 500])("does not fall back on HTTP %i", async status => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({project}))
      .mockResolvedValueOnce(Response.json({detail: "request denied"}, {status}));
    vi.stubGlobal("fetch", fetch);
    await expect(open()).rejects.toThrow("request denied");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("stops before looking up any run for a stale project", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({project: {...project, latest_revision_id: "new"}}));
    vi.stubGlobal("fetch", fetch);
    await expect(open()).rejects.toThrow("newer revision");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("rejects mismatched documents even if the envelope matches", async () => {
    vi.stubGlobal("fetch", expired().mockResolvedValueOnce(Response.json({
      clip_id: "clip", source_available: true, edit: {...doc, clip_id: "other"},
    })));
    await expect(open()).rejects.toThrow("different recording");
  });

  it("offers re-link only for missing media or an expired clip", async () => {
    for (const response of [Response.json({}, {status: 404}), Response.json({
      clip_id: "clip", edit: doc, source_available: false,
    })]) {
      vi.stubGlobal("fetch", expired().mockResolvedValueOnce(response));
      await expect(open()).rejects.toThrow(RecordingUnavailable);
    }
  });

  it("does not request a fallback after the operation is cancelled", async () => {
    const controller = new AbortController();
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({project}))
      .mockImplementationOnce(() => {
        controller.abort();
        return Response.json({}, {status: 404});
      });
    vi.stubGlobal("fetch", fetch);
    await expect(openStudioProject(link, controller.signal)).rejects.toMatchObject({name: "AbortError"});
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("isolates accounts and writes only bookmark fields", () => {
    const data = new Map<string, string>();
    const storage = {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => data.set(key, value),
    };
    const first = studioLibrary("first", storage);
    const second = studioLibrary("second", storage);
    const unsafe = {...link, doc, file: "media", objectUrl: "blob:test", settings: {...defaultSettings, path: "/secret"}};
    first.saveProjects([unsafe]);
    expect(first.projects()).toEqual([link]);
    expect(second.projects()).toEqual([]);
    expect(JSON.parse(data.get("relativ.edit.projects.first")!)).toEqual([link]);
    expect(projectLinks([null, {}, {...link, run: "../bad"}, {...link, settings: undefined}])).toEqual([link]);
    data.set("relativ.edit.looks.first", JSON.stringify([{name: "Private", lookId: "quiet", id: "x"}]));
    expect(first.looks()).toHaveLength(1);
    expect(second.looks()).toEqual([]);
  });
});
