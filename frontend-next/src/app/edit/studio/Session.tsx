import { useEffect, useState } from "react";
import { Check, Sparkles, TrendingUp } from "lucide-react";
import type { AnalyticsVideoItem } from "@/lib/socials";
import Wave from "./Wave";
import css from "./studio.module.css";
export type Post = Pick<
  AnalyticsVideoItem,
  "title" | "views" | "platform" | "visibility"
>;
export function estimateTime(
  projects: { firstCut?: { ms: number; at: number } }[],
) {
  const timings = projects
    .flatMap((d) => (d.firstCut && d.firstCut.ms > 0 ? [d.firstCut] : []))
    .sort((a, b) => b.at - a.at)
    .slice(0, 8)
    .map((d) => d.ms)
    .sort((a, b) => a - b);
  const mid = Math.floor(timings.length / 2);
  return timings.length < 3
    ? null
    : (timings[mid] + timings[timings.length - mid - 1]) / 2;
}
export function topPost(posts: Post[]) {
  return posts
    .filter(
      (p) =>
        p.title &&
        (p.platform === "youtube" || p.platform === "instagram") &&
        (p.views ?? 0) > 0 &&
        (!p.visibility || p.visibility === "public"),
    )
    .sort((a, b) => Number(b.views) - Number(a.views))[0];
}
export function History({ posts }: { posts: Post[] }) {
  const best = topPost(posts);
  if (!best) return null;
  return (
    <div className={css.insight}>
      <strong>
        <TrendingUp size={15} /> Try{" "}
        {best.platform === "youtube"
          ? "YouTube"
          : best.platform === "instagram"
            ? "Instagram"
            : best.platform}{" "}
        first
      </strong>
      <p>
        “{best.title}” leads your tracked posts with{" "}
        {best.views?.toLocaleString()} {best.views === 1 ? "view" : "views"}.
      </p>
    </div>
  );
}
function elapsed(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}
export function Receipt({ ms, count }: { ms: number; count: number }) {
  return (
    <div className={css.receipt}>
      <strong>
        <Check size={16} />
        {ms < 1000 ? "Edited in under a second" : "Edited in " + elapsed(ms)}
        <small>
          {count} {count === 1 ? "scene" : "scenes"}
        </small>
      </strong>
      <div aria-hidden="true">
        {Array.from({ length: Math.min(count, 18) }, (_, i) => (
          <i key={i} />
        ))}
      </div>
    </div>
  );
}
export function Working({
  started,
  estimate,
  phase,
  brief,
  posts,
  exit,
}: {
  started: number;
  estimate: number | null;
  phase: string;
  brief: string;
  posts: Post[];
  exit: () => void;
}) {
  const [now, tick] = useState(started);
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const remaining = estimate
    ? Math.ceil((estimate - (now - started)) / 1000)
    : 0;
  return (
    <>
      <main className={css.work}>
        <Wave started={started} estimate={estimate} phase={phase} />
      </main>
      <section className={css.chat}>
        <header>
          <Sparkles /> Riv GO
        </header>
        <div className={css.feed}>
          <p data-user="true">{brief}</p>
          <div className={css.receipt}>
            <strong role="status">
              {phase}
              <small>{elapsed(now - started)}</small>
            </strong>
            <div className={css.activity} aria-hidden="true">
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <i key={n} />
              ))}
            </div>
            {remaining > 0 && (
              <p>About {remaining}s left based on recent edits</p>
            )}
          </div>
          <History posts={posts} />
        </div>
        <button className={css.cancel} onClick={exit}>
          Cancel edit
        </button>
      </section>
    </>
  );
}
