"use client";

import { useEffect } from "react";

/**
 * Reveal-once micro animation for [data-reveal] elements.
 *
 * Behaviour
 * - opacity 0 → 1, translateY(16px) → 0, 680ms expo-out
 * - staggers siblings inside [data-reveal-group] by 80ms (max 6 steps)
 * - reveals each element once, only when ≥15% visible
 * - honours prefers-reduced-motion and degrades to visible without JS
 */
export default function ScrollReveal() {
  useEffect(() => {
    const root = document.documentElement;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

    const revealAll = () => {
      root.classList.add("reveal-fallback");
      document.querySelectorAll<HTMLElement>("[data-reveal]").forEach((el) => {
        el.dataset.revealed = "true";
      });
    };

    if (reduced.matches || typeof IntersectionObserver === "undefined") {
      revealAll();
      return;
    }

    root.classList.add("reveal-ready");

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          (entry.target as HTMLElement).dataset.revealed = "true";
          observer.unobserve(entry.target);
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -6% 0px" },
    );

    const assign = (scope: ParentNode) => {
      scope.querySelectorAll<HTMLElement>("[data-reveal]").forEach((el) => {
        if (el.dataset.revealBound === "true") return;
        el.dataset.revealBound = "true";

        if (!el.style.getPropertyValue("--reveal-delay")) {
          const delay = el.dataset.revealDelay;
          const group = el.closest<HTMLElement>("[data-reveal-group]");
          if (delay) {
            el.style.setProperty("--reveal-delay", `${delay}ms`);
          } else if (group) {
            const peers = Array.from(group.querySelectorAll<HTMLElement>("[data-reveal]"));
            const index = Math.min(peers.indexOf(el), 6);
            el.style.setProperty("--reveal-delay", `${index * 80}ms`);
          }
        }

        // Already in view on first paint → reveal on the next frame so the
        // transition actually runs instead of being skipped.
        observer.observe(el);
      });
    };

    assign(document);

    const mutations = new MutationObserver((records) => {
      for (const record of records) {
        record.addedNodes.forEach((node) => {
          if (node instanceof HTMLElement) assign(node);
        });
      }
    });
    mutations.observe(document.body, { childList: true, subtree: true });

    const onPreferenceChange = () => {
      if (reduced.matches) revealAll();
    };
    reduced.addEventListener("change", onPreferenceChange);

    return () => {
      observer.disconnect();
      mutations.disconnect();
      reduced.removeEventListener("change", onPreferenceChange);
    };
  }, []);

  return null;
}
