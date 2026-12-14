import { expect, it } from "vitest";
import { clipPostCopy } from "./clipPostCopy";

it("uses the generated description independently of the overlay", () => {
  expect(clipPostCopy({ viral_title: "TITLE", caption: "HOOK", description: "A specific takeaway.", hashtags: "#Audio #RoomTone" }))
    .toEqual({ description: "A specific takeaway.", hashtags: "#Audio #RoomTone" });
});

it("uses older captions without adding generic tags or repeating the title", () => {
  const old = { viral_title: "TITLE", caption: "Older copy", hashtags: "#shorts #reels #Coffee" };
  expect(clipPostCopy(old)).toEqual({ description: "Older copy", hashtags: "#Coffee" });
  expect(clipPostCopy({ ...old, caption: "TITLE" }).description).toBe("");
});
