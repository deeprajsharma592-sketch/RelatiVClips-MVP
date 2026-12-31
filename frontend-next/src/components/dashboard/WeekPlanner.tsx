import { Fragment, useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Film,
  GripVertical,
  Plus,
} from "lucide-react";
import {
  postState,
  POST_STATE_META,
  type HeldClipCalendarItem,
} from "@/lib/calendarPostState";
import type { ScheduledPost } from "@/lib/socials";
import type { CalendarClipOption } from "./CalendarView";
import ClipThumbnail from "./ClipThumbnail";
import css from "./WeekPlanner.module.css";

export function weekOf(date: Date) {
  return Array.from(
    { length: 7 },
    (_, i) =>
      new Date(
        date.getFullYear(),
        date.getMonth(),
        date.getDate() - date.getDay() + i,
      ),
  );
}

export function unposted(clips: CalendarClipOption[], posts: ScheduledPost[]) {
  const published = new Set<string>();
  const scheduled = new Set<string>();
  for (const p of posts) {
    const posted =
      p.status === "published" ||
      p.status === "partial" ||
      p.published_at ||
      Object.values(p.publish_results ?? {}).some(
        (result) => result.status === "published",
      );
    const bucket = posted
      ? published
      : ["youtube_scheduled", "scheduled", "queued", "publishing"].includes(p.status)
        ? scheduled
        : null;
    if (p.clip_id) bucket?.add(p.clip_id);
    else if (p.video_url) bucket?.add(p.video_url);
  }
  return Array.from(new Map(clips.map((c) => [c.id, c])).values())
    .filter((c) => c.id && !published.has(c.id) && !published.has(c.videoUrl))
    .sort((a, b) => (b.createdAt ?? 0) - (a.createdAt ?? 0))
    .map((clip) => ({
      clip,
      planned: scheduled.has(clip.id) || scheduled.has(clip.videoUrl),
    }));
}

const dragType = "application/x-relativ-clip";
const hours = Array.from({ length: 24 }, (_, i) => i);
const clock = (hour: number) => String(hour).padStart(2, "0") + ":00";

export default function WeekPlanner({
  cursor,
  navigate,
  clips,
  posts,
  byDay,
  held,
  dayKey,
  openDay,
  openPost,
  place,
  loading,
  highlight,
  pending,
}: {
  cursor: Date;
  navigate: (date: Date) => void;
  clips: CalendarClipOption[];
  posts: ScheduledPost[];
  byDay: Map<string, ScheduledPost[]>;
  held: Map<string, HeldClipCalendarItem[]>;
  dayKey: (day: Date) => string;
  openDay: (key: string) => void;
  openPost: (post: ScheduledPost) => void;
  place: (date: Date, clip?: CalendarClipOption) => void;
  loading: boolean;
  highlight: string | null;
  pending?: CalendarClipOption | null;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState("");
  const [hover, setHover] = useState("");
  const [now, setNow] = useState(() => new Date());
  const days = weekOf(cursor);
  const queue = unposted(clips, posts);
  const picked = queue.find((item) => item.clip.id === selected)?.clip;
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    const el = scroll.current;
    if (!el) return;
    const row = el.querySelector<HTMLElement>(
      '[data-hour="' + Math.max(0, cursor.getHours() - 2) + '"]',
    );
    el.scrollTop = (row?.offsetTop ?? 0) - 68;
    el.scrollLeft = Math.max(
      0,
      ((el.scrollWidth - 64) / 7) * (cursor.getDay() + 0.5) -
        el.clientWidth / 2,
    );
  }, [cursor]);
  function move(n: number) {
    const next = new Date(cursor);
    next.setDate(next.getDate() + 7 * n);
    navigate(next);
  }
  const range = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
  const columns = days.map((day) => {
    const key = dayKey(day);
    const events = byDay.get(key) ?? [];
    return {
      day,
      key,
      events,
      today: key === dayKey(now),
      heldCount: held.get(key)?.length ?? 0,
    };
  });
  return (
    <div className={css.layout}>
      <section className={css.calendar} aria-label="Weekly publishing calendar">
        <div className={css.toolbar}>
          <button aria-label="Previous week" onClick={() => move(-1)}>
            <ChevronLeft size={16} />
          </button>
          <button aria-label="Next week" onClick={() => move(1)}>
            <ChevronRight size={16} />
          </button>
          <strong aria-live="polite">
            {range.formatRange(days[0], days[6])}
          </strong>
          <button onClick={() => navigate(new Date())}>Today</button>
        </div>
        <div ref={scroll} className={css.scroll}>
          <div className={css.grid}>
            <span className={css.corner}>Local</span>
            {columns.map(({ day, key, today, heldCount, events }) => (
              <button
                key={key}
                className={css.day}
                data-current={today}
                data-highlight={highlight === key}
                aria-label={
                  day.toDateString() +
                  ", " +
                  events.length +
                  " posts, " +
                  heldCount +
                  " held"
                }
                onClick={() => openDay(key)}
              >
                {day.toLocaleDateString(undefined, { weekday: "short" })}
                <b>{day.getDate()}</b>
                {heldCount > 0 && <small>{heldCount} held</small>}
              </button>
            ))}
            {hours.map((hour) => (
              <Fragment key={hour}>
                <span className={css.hour} data-hour={hour}>
                  {clock(hour)}
                </span>
                {columns.map(({ day, key, today, events }) => {
                  const date = new Date(day);
                  date.setHours(hour, 0, 0, 0);
                  const slot = key + " " + clock(hour);
                  // Keep the remaining minutes of the current hour available.
                  if (today && hour === now.getHours()) {
                    date.setMinutes(Math.ceil((now.getMinutes() + 1) / 5) * 5);
                  }
                  const valid = date.getHours() === hour && date > now;
                  const items = events.filter(
                    (p) => new Date(p.scheduled_at).getHours() === hour,
                  );
                  return (
                    <div
                      key={key}
                      className={css.cell}
                      data-current={today}
                      data-hover={hover === slot}
                      onDragOver={(e) => {
                        if (!valid || !e.dataTransfer.types.includes(dragType))
                          return;
                        e.preventDefault();
                        e.dataTransfer.dropEffect = "copy";
                        setHover(slot);
                      }}
                      onDragLeave={(e) => {
                        if (
                          !e.currentTarget.contains(
                            e.relatedTarget instanceof Node ? e.relatedTarget : null,
                          )
                        )
                          setHover("");
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        setHover("");
                        const id = e.dataTransfer.getData(dragType);
                        const clip = queue.find(
                          (item) => item.clip.id === id,
                        )?.clip;
                        if (valid && clip) {
                          setSelected("");
                          place(date, clip);
                        }
                      }}
                    >
                      <button
                        className={css.target}
                        aria-label={(valid ? "Schedule " : "View ") + slot}
                        onClick={() => {
                          if (valid) {
                            place(date, picked ?? pending ?? undefined);
                            setSelected("");
                          } else openDay(key);
                        }}
                      >
                        {valid && <Plus size={15} />}
                      </button>
                      {today && now.getHours() === hour && (
                        <i
                          className={css.now}
                          style={{ top: (now.getMinutes() / 60) * 100 + "%" }}
                        />
                      )}
                      {items.map((post) => {
                        const meta = POST_STATE_META[postState(post)];
                        return (
                          <button
                            className={css.event}
                            key={post.id}
                            onClick={() => openPost(post)}
                            title={meta.label + " · " + post.title}
                          >
                            <span>
                              <i className={meta.dot} />
                              {new Date(post.scheduled_at)
                                .toTimeString()
                                .slice(0, 5)}
                              {post.youtube_publish_at && " · " + meta.label}
                            </span>
                            {post.title}
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </Fragment>
            ))}
          </div>
        </div>
      </section>
      <aside className={css.queue} aria-label="Unposted videos">
        <div className={css.heading}>
          <strong>Unposted videos</strong>
          <span>{loading ? "…" : queue.length}</span>
        </div>
        <p aria-live="polite">
          {picked
            ? "Select a future time for " + picked.title
            : "Drag to a time slot or select a video, then a time."}
        </p>
        <div className={css.list}>
          {loading ? (
            <p>Checking posts…</p>
          ) : !queue.length ? (
            <p>No unposted videos.</p>
          ) : (
            queue.map(({ clip, planned }) => (
              <button
                key={clip.id}
                draggable
                aria-pressed={picked?.id === clip.id}
                onClick={() =>
                  setSelected(picked?.id === clip.id ? "" : clip.id)
                }
                onDragStart={(e) => {
                  e.dataTransfer.effectAllowed = "copy";
                  e.dataTransfer.setData(dragType, clip.id);
                }}
                onDragEnd={() => setHover("")}
              >
                <span className={css.thumb}>
                  <Film size={16} />
                  <ClipThumbnail
                    clip={null}
                    sourceUrl={clip.thumb}
                    className="absolute inset-0 size-full object-cover"
                  />
                </span>
                <span>
                  <b>{clip.title}</b>
                  <small>
                    {planned
                      ? "Already scheduled"
                      : clip.createdAt
                        ? new Date(clip.createdAt).toLocaleDateString(
                            undefined,
                            { month: "short", day: "numeric" },
                          )
                        : "Rendered"}
                  </small>
                </span>
                <GripVertical size={15} />
              </button>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}
