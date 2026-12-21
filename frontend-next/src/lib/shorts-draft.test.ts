import { describe, expect, it } from "vitest";
import { shortsDraftHref } from "./shorts-draft";
import { safeAuthDestination } from "./auth-destination";

describe("YouTube Shorts maker", () => {
  it.each([
    "https://youtu.be/xGoQcOIONVs?si=shared",
    "https://www.youtube.com/watch?list=example&v=xGoQcOIONVs",
    "https://m.youtube.com/shorts/xGoQcOIONVs",
  ])("opens a draft without submitting a job for %s", (source) => {
    const href = shortsDraftHref(source);
    expect(href).toBe("/dashboard?draftUrl=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DxGoQcOIONVs");
    expect(safeAuthDestination(href)).toBe(href);
  });

  it.each(["", "https://youtube.com/", "https://notyoutube.com/watch?v=xGoQcOIONVs",
    "https://youtube.com/watch?v=xGoQcOIONVsX", "https://youtube.com/?q=https://youtu.be/xGoQcOIONVs",
  ])("rejects invalid source %s", (source) => {
    expect(shortsDraftHref(source)).toBeNull();
  });
});
