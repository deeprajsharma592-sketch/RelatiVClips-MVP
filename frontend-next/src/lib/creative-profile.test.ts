import { afterEach, describe, expect, it, vi } from "vitest";
import { defaults, reviseCue, savedProfile, searchReferences, type Cue } from "./creative-profile";
import { readEditDocument } from "./edit-document";
import { idempotencyKeyFor } from "./edit-api";
import sprite from "./edit-motion-index.json";
import library from "../../../shared/edit-library.json";

const cues: Cue[] = [0, 3, 6].map((start) => ({
  id: "trend-trace", start, end: start + 2, color: "#334455", text: "growth", sound: "rise",
}));

afterEach(() => vi.unstubAllGlobals());

describe("private creative controls", () => {
  it("matches every reference to a unique thumbnail", () => {
    expect(Object.keys(sprite)).toEqual(library.map((item) => item.id));
    expect(Object.values(sprite)).toEqual(library.map((_, i) => i));
  });

  it("searches multiple words across movement and subject in any case", () => {
    expect(searchReferences(library, "  Growth  trace ")).toContainEqual(library[0]);
    expect(searchReferences(library, "crecimiento")).toContainEqual(library[0]);
    expect(searchReferences(library, "  ")).toHaveLength(100);
    expect(searchReferences(library, "missingxyz")).toEqual([]);
  });

  it("restores the current account's valid choices without saving revision consent", () => {
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => key === "riv:look:owner"
        ? JSON.stringify({ font: "display", motion: "trend-trace", sound: "invalid", color: "#oops", revisions: true })
        : null,
    });
    expect(savedProfile("owner", library)).toEqual({ ...defaults, font: "display", motion: "trend-trace" });
    expect(savedProfile("other", library)).toEqual(defaults);
    expect(savedProfile("owner", [])).toEqual({ ...defaults, font: "display" });
  });

  it("falls back when browser storage is unavailable", () => {
    vi.stubGlobal("localStorage", { getItem() { throw Error("blocked"); } });
    expect(savedProfile("owner", library)).toEqual(defaults);
  });

  it("changes a single animation and retains the original document for undo", () => {
    const next = reviseCue(cues, 1, -0.3, 9, "#ff0000", library[3]);
    expect(next[1]).toEqual({
      ...cues[1], start: 2.7, end: 4.7, color: "#ff0000", id: library[3].id, sound: library[3].sound,
    });
    expect(cues[1].start).toBe(3);
    expect(next[0]).toBe(cues[0]);
    expect(next[2]).toBe(cues[2]);
    const doc = (library_cues: Cue[]) => readEditDocument({
      duration: 9, meta: { style_overrides: { creative: defaults, library_cues } },
    }).doc;
    expect(doc(next).meta?.style_overrides?.library_cues).toEqual(next);
    expect(idempotencyKeyFor("clip", doc(next))).not.toBe(idempotencyKeyFor("clip", doc(cues)));
  });

  it("keeps muted cues silent on replacement", () => {
    const silent = [{ ...cues[0], sound: "none" }];
    expect(reviseCue(silent, 0, 0, 2, "#aaaabb", library[7])[0].sound).toBe("none");
  });

  it.each([[0, -0.1], [1, -1.1], [1, 1.1], [2, 1.1], [2, NaN]])(
    "rejects a move beyond a cue boundary (%i, %f)", (index, delta) => {
      expect(() => reviseCue(cues, index, delta, 9, "#123456", library[1])).toThrow(/overlap/);
    },
  );
});
