import { uploadParts } from "@/app/edit/playground/upload";
import { it, expect, vi, afterEach, beforeEach } from "vitest";
import { GET, POST } from "@/app/api/edit/playground/export/route";
import { exportDeadline } from "@/app/edit/playground/window";
const { getUser, from } = vi.hoisted(() => ({
  getUser: vi.fn(),
  from: vi.fn(),
}));
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser }, from }),
}));
const tester = {
  id: "owner",
  email: "siddharthc050505@gmail.com",
  email_confirmed_at: "2026-12-28",
};
const origin = "https://www.relativclips.com";
const spec = {
  style: "th1",
  format: "9:16",
  auto: true,
  band: "Lower",
  calm: false,
};
const req = (data: unknown) =>
  new Request(origin + "/api/edit/playground/export", {
    method: "POST",
    headers: { origin, "content-type": "application/json" },
    body: JSON.stringify(data),
  });
beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(exportDeadline - 50000);
  getUser.mockResolvedValue({ data: { user: tester } });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
it("expires the temporary route before any new job or lookup", async () => {
  vi.spyOn(Date, "now").mockReturnValue(exportDeadline);
  expect((await GET()).status).toBe(410);
  expect((await POST(req({ spec, bytes: 10 }))).status).toBe(410);
  expect(from).not.toHaveBeenCalled();
});
it("denies non-testers and ignores client-supplied identity", async () => {
  getUser.mockResolvedValue({
    data: { user: { ...tester, email: "another@example.org" } },
  });
  expect((await GET()).status).toBe(403);
  expect(
    (await POST(req({ spec, owner_id: tester.id, bytes: 10 }))).status,
  ).toBe(403);
  expect(from).not.toHaveBeenCalled();
});
it("rejects oversized or invalid plans", async () => {
  for (const data of [
    { spec, bytes: 268435457 },
    { spec: { ...spec, style: "other" }, bytes: 1 },
    { spec: { ...spec, auto: false, lines: [] }, bytes: 1 },
  ])
    expect((await POST(req(data))).status).toBe(400);
  expect(from).not.toHaveBeenCalled();
});
it("auto mode never stores sample text or untrusted job fields", async () => {
  const insert = vi.fn().mockReturnValue({
    select: () => ({ single: () => ({ data: { id: "job" } }) }),
  });
  from.mockReturnValue({ insert });
  expect(
    (
      await POST(
        req({
          spec: { ...spec, lines: [{ text: "sample" }] },
          bytes: 4,
          owner_id: "other",
          download: "external",
        }),
      )
    ).status,
  ).toBe(201);
  expect(insert).toHaveBeenCalledWith({
    bytes: 4,
    spec: { ...spec, lines: [], plan: null },
  });
});
it("binds a media part to the owner and exact job with no redirect", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({}));
  vi.stubGlobal("fetch", fetcher);
  const target =
    "https://fixture.r2.cloudflarestorage.com/bucket/playground-v1/job/0";
  const chain = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    maybeSingle: vi
      .fn()
      .mockResolvedValue({ data: { uploads: [target], bytes: 3 } }),
  };
  from.mockReturnValue(chain);
  const response = await POST(
    new Request(origin + "/api/edit/playground/export?id=job&part=0", {
      method: "POST",
      headers: { origin, "content-type": "application/octet-stream" },
      body: new Uint8Array(3),
    }),
  );
  expect(response.status).toBe(200);
  expect(chain.eq).toHaveBeenCalledWith("owner_id", "owner");
  expect(fetcher).toHaveBeenCalledWith(
    new URL(target),
    expect.objectContaining({ method: "PUT", redirect: "error" }),
  );
});

it.each([
  ["th1", "choose"],
  ["th3", "fixed"],
  ["map_explainer", "narrate"],
])("queues %s in the correct LOQ mode", async (style, riv) => {
  const insert = vi
    .fn()
    .mockReturnValue({
      select: () => ({ single: () => ({ data: { id: "job" } }) }),
    });
  from.mockReturnValue({ insert });
  expect(
    (await POST(req({ spec: { ...spec, style, riv }, bytes: 512 }))).status,
  ).toBe(201);
  expect(insert.mock.calls[0][0].spec.riv).toBe(riv);
});
it("blocks mismatched Riv GO jobs", async () => {
  for (const [style, riv] of [
    ["th1", "narrate"],
    ["map_explainer", "choose"],
    ["th1", "other"],
  ]) {
    expect(
      (await POST(req({ spec: { ...spec, style, riv }, bytes: 512 }))).status,
    ).toBe(400);
  }
  expect(from).not.toHaveBeenCalled();
});
it("forwards direction only for Riv GO auto style selection", async () => {
  const insert = vi.fn().mockReturnValue({
    select: () => ({ single: () => ({ data: { id: "job" } }) }),
  });
  from.mockReturnValue({ insert });
  expect(
    (
      await POST(
        req({
          spec: { ...spec, style: "th1", riv: "choose", direction: "punchy tech" },
          bytes: 512,
        }),
      )
    ).status,
  ).toBe(201);
  expect(insert.mock.calls[0][0].spec.direction).toBe("punchy tech");
});

it("delivers a 132348778-byte recording in 43 parts and recovers a failed binary request", async () => {
  const bytes = 132348778;
  const uploads = Array.from({ length: 43 }, (_, i) =>
    "https://fixture.r2.cloudflarestorage.com/bucket/playground-v1/job/" + i);
  from.mockReturnValue({
    select() { return this; },
    eq() { return this; },
    maybeSingle: async () => ({ data: { uploads, bytes } }),
  });
  const received = new Map<number, number>();
  vi.stubGlobal("fetch", async (url: URL, init: RequestInit) => {
    const i = uploads.indexOf(url.href);
    const part = new Uint8Array(init.body as ArrayBuffer);
    expect(part[0]).toBe(i);
    received.set(i, part.length);
    return Response.json({});
  });
  const media = new Uint8Array(bytes);
  for (let i = 0; i < 43; i++) media[i * 3145728] = i;
  const file = new File([media], "fixture.MOV");
  const progress = vi.fn();
  await uploadParts(file, "job", async (path, body) => {
    if (path.endsWith("part=1") && body instanceof Blob) throw Error("Interrupted");
    const binary = body instanceof Blob;
    const response = await POST(new Request(origin + "/api/edit/playground/export" + path, {
      method: "POST",
      headers: { origin, "content-type": binary ? "application/octet-stream" : "application/json" },
      body: binary ? body : JSON.stringify(body),
    }));
    expect(response.status).toBe(200);
  }, progress);
  expect(received.size).toBe(43);
  expect([...received.values()].reduce((a, b) => a + b, 0)).toBe(bytes);
  expect(progress).toHaveBeenLastCalledWith("Upload complete. Starting render…");
}, 15000);
