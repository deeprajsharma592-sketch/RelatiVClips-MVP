import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { TastePanel } from "./TastePanel";
import { vote } from "./taste";

it("shows only the current type's evidence and accessible editing controls", () => {
  const taste = vote(
    { note: "Quiet", votes: { lens: 5 } },
    "focus",
    1,
    "tutorial",
    "proposal",
  );
  const html = renderToStaticMarkup(
    <TastePanel
      taste={{ ...taste, enabled: false }}
      type="tutorial"
      brief="Close up"
      locked
      onType={() => {}}
      onBrief={() => {}}
      updateTaste={() => {}}
    />,
  );
  expect(html).toContain("Learning is paused");
  expect(html).toContain("Close up");
  expect(html).toContain("Focus pull preference");
  expect(html).toContain("1 accepted");
  expect(html).toContain("Forget Focus pull");
  expect(html).not.toContain("3D lens assembly");
});
