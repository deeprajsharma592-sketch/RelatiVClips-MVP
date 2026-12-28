import { expect, it } from "vitest";
import { revise } from "./cut";
import { footage } from "./motion";

const source = {} as CanvasImageSource;
function frame(
  effect: "cinematic" | "editorial",
  time: number,
  title = "Late light",
  width = 1080,
  height = 1920,
) {
  const [shot] = revise(
    [{ start: 3, end: 7, zoom: 1.2, muted: false, title }],
    0,
    { effect },
  );
  const calls: unknown[][] = [];
  const gradient = { addColorStop() {} };
  const ctx = new Proxy(
    {
      canvas: { width, height },
      createLinearGradient: () => gradient,
      createRadialGradient: () => gradient,
      measureText: (s: string) => ({ width: s.length * 88 }),
    },
    {
      get(target, name) {
        return (
          Reflect.get(target, name) ??
          ((...args: unknown[]) => calls.push([name, ...args]))
        );
      },
    },
  ) as unknown as CanvasRenderingContext2D;
  expect(footage(ctx, source, shot, time)).toBe(true);
  expect(calls.filter(([k]) => k === "save")).toHaveLength(
    calls.filter(([k]) => k === "restore").length,
  );
  return calls;
}

it("tracks across zoomed footage and handles its own optional title", () => {
  const first = frame("cinematic", 3, "");
  expect(first.find(([k]) => k === "drawImage")).toEqual([
    "drawImage",
    source,
    expect.any(Number),
    expect.any(Number),
    1080 * (1.2 * 1.05),
    1920 * (1.2 * 1.05),
  ]);
  expect(first.some(([k]) => k === "fillText")).toBe(false);
  expect(
    frame("cinematic", 5, "Light").filter(([k]) => k === "fillText"),
  ).toHaveLength(1);
});

it.each([
  [1080, 1920],
  [1920, 1080],
  [1080, 1080],
])("keeps editorial faceless at %i × %i", (w, h) => {
  for (const title of ["", "A".repeat(80), "One two three four five"]) {
    const calls = frame("editorial", 3, title, w, h);
    expect(calls[1]).toEqual(["fillRect", 0, 0, w, h]);
    expect(calls.some(([k]) => k === "drawImage")).toBe(false);
    expect(
      calls
        .filter(([k]) => k === "fillText")
        .map(([, line]) => line)
        .join(" "),
    ).toBe(title);
  }
});

it.each(["cinematic", "editorial"] as const)(
  "replays %s by shot time",
  (effect) => {
    const middle = frame(effect, 5);
    expect(frame(effect, 7)).not.toEqual(middle);
    expect(frame(effect, 5)).toEqual(middle);
    expect(frame(effect, 8)).toEqual(frame(effect, 7));
  },
);
