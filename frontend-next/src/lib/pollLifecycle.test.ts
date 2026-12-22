import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isPageHidden, onPageResume, waitForNextPoll } from "./pollLifecycle";

type Listener = () => void;

function makeTarget() {
  const listeners = new Map<string, Set<Listener>>();
  return {
    listeners,
    addEventListener(type: string, callback: Listener) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type)!.add(callback);
    },
    removeEventListener(type: string, callback: Listener) {
      listeners.get(type)?.delete(callback);
    },
    dispatch(type: string) {
      for (const callback of [...(listeners.get(type) ?? [])]) callback();
    },
  };
}

function installPage(initialVisibility: "visible" | "hidden" = "visible") {
  let visibility: DocumentVisibilityState = initialVisibility;
  const doc = { ...makeTarget(), get visibilityState() { return visibility; } };
  const win = {
    ...makeTarget(),
    setTimeout: (callback: () => void, ms?: number) => globalThis.setTimeout(callback, ms),
    clearTimeout: (id?: ReturnType<typeof globalThis.setTimeout>) => {
      if (id !== undefined) globalThis.clearTimeout(id);
    },
  };
  vi.stubGlobal("document", doc);
  vi.stubGlobal("window", win);
  return {
    doc,
    win,
    hide() {
      visibility = "hidden";
      doc.dispatch("visibilitychange");
    },
    show() {
      visibility = "visible";
      doc.dispatch("visibilitychange");
    },
    listenerCount(type: string) {
      return (doc.listeners.get(type)?.size ?? 0) + (win.listeners.get(type)?.size ?? 0);
    },
  };
}

describe("pollLifecycle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("reports hidden state from document.visibilityState", () => {
    const page = installPage("visible");
    expect(isPageHidden()).toBe(false);
    page.hide();
    expect(isPageHidden()).toBe(true);
  });

  it("waits the interval while the page stays visible", async () => {
    installPage("visible");
    let settled = false;
    void waitForNextPoll(2000).then(() => {
      settled = true;
    });
    await vi.advanceTimersByTimeAsync(1999);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(settled).toBe(true);
  });

  it("does not arm a timer while hidden and refreshes on visibility return", async () => {
    const page = installPage("hidden");
    let settled = false;
    void waitForNextPoll(2000).then(() => {
      settled = true;
    });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(settled).toBe(false);
    page.show();
    await Promise.resolve();
    await Promise.resolve();
    expect(settled).toBe(true);
  });

  it("refreshes an armed wait immediately on focus, online, and pageshow", async () => {
    for (const event of ["focus", "online", "pageshow"] as const) {
      const page = installPage("visible");
      let settled = false;
      void waitForNextPoll(30_000).then(() => {
        settled = true;
      });
      page.win.dispatch(event);
      await Promise.resolve();
      await Promise.resolve();
      expect(settled, event).toBe(true);
      expect(page.listenerCount("focus")).toBe(0);
      expect(page.listenerCount("online")).toBe(0);
      expect(page.listenerCount("pageshow")).toBe(0);
    }
  });

  it("supports aborting a pending wait and removes listeners", async () => {
    const page = installPage("visible");
    const abort = new AbortController();
    let settled = false;
    void waitForNextPoll(30_000, abort.signal).then(() => {
      settled = true;
    });
    abort.abort();
    await Promise.resolve();
    await Promise.resolve();
    expect(settled).toBe(true);
    expect(page.listenerCount("visibilitychange")).toBe(0);
    expect(page.listenerCount("focus")).toBe(0);
  });

  it("onPageResume fires only while the page is visible and unsubscribes cleanly", () => {
    const page = installPage("hidden");
    const callback = vi.fn();
    const unsubscribe = onPageResume(callback);
    page.hide();
    page.win.dispatch("focus");
    expect(callback).not.toHaveBeenCalled();
    page.show();
    expect(callback).toHaveBeenCalledTimes(1);
    page.win.dispatch("online");
    expect(callback).toHaveBeenCalledTimes(2);
    page.win.dispatch("pageshow");
    expect(callback).toHaveBeenCalledTimes(3);
    page.win.dispatch("focus");
    expect(callback).toHaveBeenCalledTimes(4);
    unsubscribe();
    page.win.dispatch("focus");
    page.show();
    expect(callback).toHaveBeenCalledTimes(4);
  });
});
