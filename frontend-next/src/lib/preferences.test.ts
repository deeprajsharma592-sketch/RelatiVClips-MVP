import { describe, expect, it } from "vitest";
import { appendPreference, dropDelivered, type PreferenceSignal } from "./preferences";

function signal(id: string): PreferenceSignal {
  return {
    id,
    clip_id: "clip_1",
    kind: "layer_toggle",
    target: "captions",
    enabled: false,
    at: 1,
    source: "editor",
  };
}

describe("preference queue", () => {
  it("appends one signal per toggle", () => {
    const queue = appendPreference([], signal("a"));
    expect(queue).toHaveLength(1);
    expect(queue[0].target).toBe("captions");
  });

  it("replaces a retried signal with the same id instead of duplicating it", () => {
    const queue = appendPreference([signal("a")], signal("a"));
    expect(queue).toHaveLength(1);
  });

  it("drops delivered signals and keeps the rest", () => {
    const queue = [signal("a"), signal("b"), signal("c")];
    expect(dropDelivered(queue, ["a", "c"]).map((item) => item.id)).toEqual(["b"]);
  });
});
