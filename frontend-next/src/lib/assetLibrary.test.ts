import { afterEach, expect, it, vi } from "vitest";
import { submitYouTubeUrl, uploadClipAssets } from "./api";

vi.mock("./supabase/client", () => ({
  getSupabaseBrowserClient: () => ({
    auth: { getSession: async () => ({ data: { session: { access_token: "test-token" } } }) },
  }),
}));

afterEach(() => vi.unstubAllGlobals());

it("uploads selected files in order and sends their IDs to the generation job", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ uploadUrl: "https://api.example.test/upload" }))
    .mockResolvedValueOnce(Response.json({ asset_id: "image-id" }))
    .mockResolvedValueOnce(Response.json({ asset_id: "sound-id" }))
    .mockResolvedValueOnce(Response.json({ task_id: "new-job" }));
  vi.stubGlobal("fetch", fetch);
  const files = [new File(["a"], "a.png"), new File(["b"], "b.wav")];
  const assetIds = await uploadClipAssets(files, vi.fn());
  expect(fetch.mock.calls[1][0]).toBe("https://api.example.test/upload/clip-asset");
  expect(fetch.mock.calls[1][1].body.get("file").name).toBe("a.png");
  expect(fetch.mock.calls[2][1].body.get("file").name).toBe("b.wav");
  await submitYouTubeUrl("https://youtu.be/abcdefghijk", { assetIds });
  expect(JSON.parse(fetch.mock.calls[3][1].body).asset_ids).toEqual(["image-id", "sound-id"]);
});

it("reports the file that failed instead of silently dropping it", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ uploadUrl: "/api/proxy/upload" }))
    .mockResolvedValueOnce(Response.json({ detail: "Unsupported format" }, { status: 422 }));
  vi.stubGlobal("fetch", fetch);
  await expect(uploadClipAssets([new File(["bad"], "broken.png")], vi.fn()))
    .rejects.toThrow("broken.png: Unsupported format");
});

it("leaves ordinary generation requests unchanged", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ task_id: "new-job" }));
  vi.stubGlobal("fetch", fetch);
  await submitYouTubeUrl("https://youtu.be/abcdefghijk");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).not.toHaveProperty("asset_ids");
});
