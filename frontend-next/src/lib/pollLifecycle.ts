/**
 * Visibility-aware polling helpers.
 *
 * Browsers throttle background timers aggressively (down to once a minute),
 * which can delay a status poll long after a clip has been published. Pause
 * hidden-tab polling and refresh immediately when the page is visible, focused,
 * reconnected, or restored from the back/forward cache.
 */

type Listener = () => void;

export function isPageHidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

export function onPageResume(callback: Listener): () => void {
  if (typeof window === "undefined") return () => {};
  const onVisibility = () => {
    if (!isPageHidden()) callback();
  };
  const onResume = () => {
    if (!isPageHidden()) callback();
  };
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("focus", onResume);
  window.addEventListener("online", onResume);
  window.addEventListener("pageshow", onResume);
  return () => {
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("focus", onResume);
    window.removeEventListener("online", onResume);
    window.removeEventListener("pageshow", onResume);
  };
}

/**
 * Resolve after `intervalMs` while the page stays visible, or immediately when
 * it resumes. Hidden pages arm no timer, so background throttling cannot delay
 * the next poll after the user returns.
 */
export function waitForNextPoll(intervalMs: number, signal?: AbortSignal): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  return new Promise((resolve) => {
    let timer: number | undefined;
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      if (timer !== undefined) window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("focus", onResume);
      window.removeEventListener("online", onResume);
      window.removeEventListener("pageshow", onResume);
      signal?.removeEventListener("abort", finish);
      resolve();
    };
    const onVisibility = () => {
      if (!isPageHidden()) finish();
    };
    const onResume = () => {
      if (!isPageHidden()) finish();
    };
    if (signal?.aborted) {
      finish();
      return;
    }
    signal?.addEventListener("abort", finish, { once: true });
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("focus", onResume);
    window.addEventListener("online", onResume);
    window.addEventListener("pageshow", onResume);
    if (!isPageHidden()) {
      timer = window.setTimeout(finish, Math.max(0, intervalMs));
    }
  });
}
