import { expect, it } from "vitest";
import { clipLaunchUrl } from "./clip-launch";
import type { RecipeConfig } from "@/components/dashboard/PreGenConfigModal";

it("passes only a canonical video link and structured clip settings", () => {
  const config = {
    clipCount: 3,
    aspectRatio: "9:16",
    template: "general",
    folderTaskId: "folder",
    sourceRange: { start: 5, end: 45 },
    chat: "SENTINEL",
  } as unknown as RecipeConfig;
  const href = clipLaunchUrl(
    "https://youtu.be/abcdefghijk?note=SENTINEL",
    config,
  );
  expect(href).not.toContain("SENTINEL");
  expect(
    Object.fromEntries(new URL(href, "https://example.com").searchParams),
  ).toMatchObject({
    url: "https://www.youtube.com/watch?v=abcdefghijk",
    clipCount: "3",
    folder: "folder",
    startSec: "5",
    endSec: "45",
  });
  expect(() =>
    clipLaunchUrl("extra https://youtu.be/abcdefghijk", config),
  ).toThrow();
});
