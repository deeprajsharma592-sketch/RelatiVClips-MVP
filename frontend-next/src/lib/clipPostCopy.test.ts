import { expect, it } from "vitest";
import {
  cleanClipTitle,
  clipPostCopy,
  clipSearchHashtags,
  formatPostDescription,
} from "./clipPostCopy";

it("uses the generated description independently of the overlay", () => {
  expect(clipPostCopy({ viral_title: "TITLE", caption: "HOOK", description: "A specific takeaway.", hashtags: "#Audio #RoomTone" }))
    .toEqual({ description: "A specific takeaway.", hashtags: "#Audio #RoomTone" });
});

it("uses older captions without adding generic tags or repeating the title", () => {
  const old = { viral_title: "TITLE", caption: "Older copy", hashtags: "#shorts #reels #Coffee" };
  expect(clipPostCopy(old)).toEqual({ description: "Older copy", hashtags: "#Coffee" });
  expect(clipPostCopy({ ...old, caption: "TITLE" }).description).toBe("");
});

it("replaces raw truncated transcript snippets with clean headlines", () => {
  expect(
    cleanClipTitle(
      {
        viral_title: "significant. Okay, here we go, boys. Her",
        description: "Why discipline beats motivation every morning.",
        caption: "DISCIPLINE BEATS MOTIVATION",
      },
      0,
    ),
  ).toBe("Why Discipline Beats Motivation Every Morning");
  expect(cleanClipTitle({ viral_title: "How Founder Speed Wins Deals", description: "", caption: "" })).toBe(
    "How Founder Speed Wins Deals",
  );
});

it("builds searchable hashtags and formatted auto-upload descriptions without duplicate tags", () => {
  const clip = {
    viral_title: "How Sound Design Holds Viewer Attention",
    caption: "LISTEN CLOSELY",
    description: "Layer subtle room tone under dialogue cuts so edits feel invisible.",
    hashtags: "",
  };
  const tags = clipSearchHashtags(clip);
  expect(tags).toContain("#Sound");
  expect(formatPostDescription(clip)).toContain("Layer subtle room tone under dialogue cuts");
  expect(formatPostDescription(clip)).toContain("#Sound");

  const withTags = {
    ...clip,
    description: "Use room tone #RoomTone for smooth cuts.",
    hashtags: "#RoomTone #AudioEditing",
  };
  expect(formatPostDescription(withTags)).toBe("Use room tone #RoomTone for smooth cuts.\n\n#AudioEditing");
});

it("keeps the selected Hindi title in Devanagari", () => {
  const title = "आज की पार्टी का सच";
  expect(cleanClipTitle({ viral_title: title, caption: "" })).toBe(title);
});
