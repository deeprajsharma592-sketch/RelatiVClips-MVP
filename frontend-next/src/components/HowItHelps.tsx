"use client";
import Image from "next/image";
import Link from "next/link";
import { Clock, SlidersHorizontal, TrendingUp } from "lucide-react";
import { useEffect, useState, useRef } from "react";
import s from "./HowItHelps.module.css";

const steps = [
  {
    icon: SlidersHorizontal,
    head: "Hyper-personalized",
    end: "content.",
    sub: "Same video. Different audiences.",
    copy: "Tell RelatiV who you create for, what they ask in the comments, and which posts they love. Along with trends in your niche, these details help RelatiV pick clips that fit your audience.",
    labels: ["Students", "Office workers", "Vintage fans"],
    title: "Choose an audience",
  },
  {
    icon: Clock,
    head: "Less manual",
    end: "editing.",
    sub: "More time behind the camera.",
    copy: "RelatiV finds the highlight, crops it for a phone screen, and syncs the captions. You review the finished clip and spend the time you saved planning your next shoot.",
    labels: ["1. Trim", "2. Reframe", "3. Caption"],
    title: "From recording to clip",
  },
  {
    icon: TrendingUp,
    head: "The clipping",
    end: "economy.",
    sub: "Give new viewers a way in.",
    copy: "One recording can reach different audiences. RelatiV turns its best moments into Shorts and Reels, each with a different opening line. Use each clip to invite new viewers back to the full video.",
    labels: ["Campus style", "Workwear", "Vintage looks"],
    title: "One video, three ways in",
  },
];
const samples = [
  [
    "“What can I wear to class at 8 AM?”",
    "The hoodie look takes just two pieces to put together.",
    "Easy campus outfit",
    66,
    28,
  ],
  [
    "“Can I wear bright colours to work?”",
    "The blazer segment shows how to pair two bold colours for the office.",
    "Colour at work",
    221,
    42,
  ],
  [
    "“How do I style a vintage hat?”",
    "The close-up shows how the hat and earrings work together.",
    "Retro accessories",
    398,
    19,
  ],
] as const;
const edits = [
  [
    "Keep the best 42 seconds",
    "RelatiV finds the blazer tip at 3:41 in your eight-minute video.",
    "42 seconds selected",
  ],
  [
    "Fit the phone screen",
    "The crop narrows to a vertical frame, keeping the speaker in view.",
    "9:16 vertical",
  ],
  [
    "Sync the words",
    "Captions follow the speaker so viewers can watch on mute.",
    "Ready for review",
  ],
];
const hooks = [
  [
    "“Late for class? Grab these two pieces.”",
    "Students looking for quick outfits.",
  ],
  [
    "“Can you wear lime green to work?”",
    "Office workers looking for a bolder look.",
  ],
  [
    "“This hat changes the whole outfit.”",
    "Vintage fans looking for styling ideas.",
  ],
];
const photos = ["purple-hoodie", "lime-blazer", "orange-visor"].map(
  (id) => `/hero-wheel/${id}-4x5.jpg`,
);
const stamp = (t: number) =>
  Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0");

function Demo({ index, active = true }: { index: number; active?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [choice, select] = useState(0);
  const [playing, play] = useState(false);
  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => play(!motion.matches);
    sync();
    motion.addEventListener("change", sync);
    const observer = new IntersectionObserver(
      ([e]) => setVisible(e.isIntersecting),
      { threshold: 0.3 },
    );
    observer.observe(ref.current!);
    return () => {
      observer.disconnect();
      motion.removeEventListener("change", sync);
    };
  }, []);
  const running = playing && active && visible;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(
      () => select((x) => (x + 1) % steps[index].labels.length),
      index === 0 ? 7500 : 6500,
    );
    return () => clearInterval(timer);
  }, [running, index]);
  const { title, labels } = steps[index];
  const editing = index === 1,
    reach = index === 2;
  const [comment, why, name, start, length] = samples[editing ? 1 : choice];
  const shot = (
    <div className={s.shot}>
      {photos.map((src, i) => (
        <Image
          key={src}
          src={src}
          width={320}
          height={400}
          alt=""
          className={s.look}
          data-show={choice === i}
        />
      ))}
      <span className={s.duration}>{stamp(length)}</span>
      <b>{name}</b>
    </div>
  );
  return (
    <div
      ref={ref}
      className={[
        s.demo,
        index !== 0 ? s.extra : "",
        editing ? s.editor : reach ? s.reach : "",
        running ? s.running : "",
      ].join(" ")}
      data-step={choice}
      role="group"
      aria-label={title}
    >
      <div className={s.topline}>
        {title}
        <button
          type="button"
          className={s.toggle}
          onClick={() => play(!playing)}
        >
          {playing ? "Ⅱ Pause" : "▶ Play"}
        </button>
      </div>
      <div className={s.choices}>
        {labels.map((label, i) => (
          <button
            type="button"
            key={label}
            aria-pressed={choice === i}
            onClick={() => {
              play(false);
              select(i);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {editing ? (
        <div className={s.work}>
          <div className={s.monitor}>
            <Image src={photos[1]} width={320} height={400} alt="" />
            <div className={s.subtitle}>
              Try blue with <mark>lime.</mark>
            </div>
          </div>
          <div className={s.notes}>
            <small>0{choice + 1} / 03</small>
            <b>{edits[choice][0]}</b>
            <p>{edits[choice][1]}</p>
          </div>
        </div>
      ) : (
        <div className={s.example}>
          {reach && shot}
          <div className={s.reason}>
            <small>{reach ? "Opening line" : "Viewer comment"}</small>
            <blockquote>{reach ? hooks[choice][0] : comment}</blockquote>
            <small>
              {reach ? "Who might stop scrolling?" : "Why this clip?"}
            </small>
            <div className={s.why}>{reach ? hooks[choice][1] : why}</div>
          </div>
          {!reach && shot}
        </div>
      )}
      <div className={s.sourcefilm}>
        {reach ? (
          <>
            <div>↓ Invite viewers to the full video</div>
            <div className={s.returnfilm}>
              ▶ 3 ways to style colour <span>08:00</span>
            </div>
          </>
        ) : (
          <>
            <div>
              3 ways to style colour <span>08:00</span>
            </div>
            <div className={s.track}>
              <i
                style={{
                  left: (start / 480) * 100 + "%",
                  width: (length / 480) * 100 + "%",
                }}
              />
            </div>
            <footer>
              {editing ? "03:41 – 04:23" : "Selected clip"}
              <strong>
                {editing
                  ? edits[choice][2]
                  : stamp(start) + " – " + stamp(start + length)}
              </strong>
            </footer>
          </>
        )}
      </div>
    </div>
  );
}

export default function HowItHelps() {
  const track = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);
  useEffect(() => {
    // Use the article closest to the viewport centre, even when their heights differ.
    const articles = Array.from(track.current!.children);
    const update = () => {
      const centre = window.innerHeight / 2;
      const i = articles.findIndex(
        (a) => a.getBoundingClientRect().bottom > centre,
      );
      setActive(i < 0 ? articles.length - 1 : i);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);
  return (
    <section
      className={s.section}
      id="how-it-helps"
      aria-labelledby="helps-title"
    >
      <h2 id="helps-title">How it helps</h2>
      <div className={s.layout}>
        <nav className={s.rail} aria-label="How it helps">
          {steps.map(({ icon: Icon, head, end }, i) => (
            <a
              key={head}
              href={`#helps-${i}`}
              aria-label={head + " " + end}
              aria-current={active === i ? "step" : undefined}
            >
              <Icon size={17} />
            </a>
          ))}
        </nav>
        <div ref={track}>
          {steps.map(({ icon: Icon, head, end, sub, copy }, i) => (
            <article key={head} className={s.step} id={`helps-${i}`}>
              <div className={s.label}>
                <Icon size={19} />0{i + 1} / 03
              </div>
              <h3>
                {head} <span>{end}</span>
              </h3>
              <h4>{sub}</h4>
              <p>{copy}</p>
              {i === 0 && (
                <p className={s.hint}>
                  Try switching audiences to see which part of the same fashion
                  video gets picked.
                </p>
              )}
              {i === 2 && (
                <a
                  className={s.source}
                  href="https://clippedin.co/insights/world-cup-clipping-campaign-case-study"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  ClippedIn reported 13M views across 160 clips in one paid 2026
                  campaign. Read the case study ↗
                </a>
              )}
              <Link href="/dashboard">Open Studio</Link>
              <div className={`${s.stage} ${s.mobile}`}>
                <Demo index={i} />
              </div>
            </article>
          ))}
        </div>
        <div className={s.desktop}>
          <div className={s.stage}>
            {steps.map(({ head }, i) => (
              <div
                key={head}
                className={s.scene}
                data-active={active === i}
                inert={active !== i}
              >
                <Demo index={i} active={active === i} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
