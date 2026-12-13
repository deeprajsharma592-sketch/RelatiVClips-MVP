"use client";

import { useEffect } from "react";

/**
 * Reveal-once micro animation for [data-reveal] elements.
 *
 * Behaviour
 * - opacity 0 → 1, translateY(22px) → 0, 1150ms soft ease-out
 * - staggers siblings inside [data-reveal-group] by 110ms (max 5 steps)
 * - reveals each element once, when 8% visible +10% pre-roll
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
      { threshold: 0.08, rootMargin: "0px 0px 10% 0px" },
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
            const index = Math.min(peers.indexOf(el), 5);
            el.style.setProperty("--reveal-delay", `${index * 110}ms`);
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
