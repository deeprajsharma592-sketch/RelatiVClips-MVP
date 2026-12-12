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
    sub: "RelatiV learns your style.",
    copy: "The clips you make teach RelatiV which moments you like and how you cut them. If you keep trimming big reactions to 12 seconds, RelatiV looks for similar moments in your next upload.",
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
] as const;
const samples = [
  { name: "Easy campus outfit", length: 28 },
  { name: "Colour at work", length: 42 },
  { name: "Retro accessories", length: 19 },
];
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

function PersonalizationVideo() {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const video = ref.current!;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    const sync = () => {
      if (!visible || motion.matches) {
        video.pause();
      } else {
        // Native controls remain available if the browser blocks autoplay.
        void video.play().catch(() => {});
      }
    };
    const observer = new IntersectionObserver(
      ([entry]) => {
        visible = entry.intersectionRatio >= 0.3;
        sync();
      },
      { threshold: 0.3 },
    );
    observer.observe(video);
    motion.addEventListener("change", sync);
    return () => {
      observer.disconnect();
      motion.removeEventListener("change", sync);
      video.pause();
    };
  }, []);

  return (
    <video
      ref={ref}
      className={s.personalization}
      src="/videos/personalized.mp4"
      poster="/videos/personalized.jpg"
      aria-label="Over a year, RelatiV learns from three short reaction clips and picks a similar 12-second moment."
      muted
      playsInline
      loop
      controls
      preload="none"
    />
  );
}

function Demo({ index, active = true }: { index: number; active?: boolean }) {
  if (index === 0) return active ? <PersonalizationVideo /> : null;
  return <InteractiveDemo index={index === 1 ? 1 : 2} active={active} />;
}

function InteractiveDemo({ index, active }: { index: 1 | 2; active: boolean }) {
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
      6500,
    );
    return () => clearInterval(timer);
  }, [running, index]);
  const { title, labels } = steps[index];
  const editing = index === 1,
    reach = index === 2;
  const { name, length } = samples[choice];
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
        s.extra,
        editing ? s.editor : s.reach,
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
          {shot}
          <div className={s.reason}>
            <small>Opening line</small>
            <blockquote>{hooks[choice][0]}</blockquote>
            <small>Who might stop scrolling?</small>
            <div className={s.why}>{hooks[choice][1]}</div>
          </div>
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
              <i />
            </div>
            <footer>
              03:41 – 04:23
              <strong>{edits[choice][2]}</strong>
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
              <div
                className={`${s.stage} ${s.mobile}`}
                data-personalized={i === 0}
              >
                <Demo index={i} />
              </div>
            </article>
          ))}
        </div>
        <div className={s.desktop}>
          <div className={s.stage} data-personalized={active === 0}>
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
