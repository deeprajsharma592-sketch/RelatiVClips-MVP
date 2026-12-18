import { afterEach, it, expect, vi } from "vitest";
import { readFinishing, saveFinishing } from "./finishing";

afterEach(() => { vi.unstubAllGlobals(); });

it("remembers both states independently across forms and accounts", () => {
  const store = new Map();
  vi.stubGlobal("localStorage", { getItem: store.get.bind(store), setItem: store.set.bind(store) });
  saveFinishing("a", "copyright", true);
  saveFinishing("a", "outro", false);
  saveFinishing("a", "tail", false);
  saveFinishing(undefined, "copyright", false);
  expect(readFinishing(undefined, "copyright", false)).toBe(false);
  expect(readFinishing("a", "copyright", false)).toBe(true);
  expect(readFinishing("a", "outro", true)).toBe(false);
  expect(readFinishing("a", "tail", true)).toBe(false);
  expect(readFinishing("b", "copyright", false)).toBe(false);
  saveFinishing("a", "copyright", false);
  expect(readFinishing("a", "copyright", true)).toBe(false);
});

it("keeps defaults when storage is unavailable", () => {
  vi.stubGlobal("localStorage", undefined);
  saveFinishing("a", "copyright", true);
  expect(readFinishing("a", "copyright", false)).toBe(false);
});
