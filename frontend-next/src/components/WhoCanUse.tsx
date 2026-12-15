"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Briefcase,
  Compass,
  Layers,
  Mic,
  Radio,
  Scissors,
  Video,
  type LucideIcon,
} from "lucide-react";
import SectionHeading from "./HomeSectionHeading";
import styles from "./WhoCanUse.module.css";

interface AudienceRole {
  id: string;
  label: string;
  icon: LucideIcon;
  summary: string;
  input: string;
  focus: string;
  output: string;
  href: string;
  cta: string;
}

const AUDIENCES: AudienceRole[] = [
  {
    id: "creators",
    label: "Creators",
    icon: Video,
    summary:
      "Turn weekly uploads into Shorts and Reels that keep your pacing, punchlines, and voice.",
    input: "YouTube videos & vlogs",
    focus: "Your cut rhythm & reactions",
    output: "Ready-to-post 9:16 clips",
    href: "/use-cases/creators",
    cta: "See creator workflow",
  },
  {
    id: "podcasters",
    label: "Podcasters",
    icon: Mic,
    summary:
      "Pull complete guest takes with active-speaker framing and clean captions—never cut mid-thought.",
    input: "Multi-cam episodes",
    focus: "Full arguments & speaker switches",
    output: "Shorts, Reels & LinkedIn clips",
    href: "/use-cases/podcasters",
    cta: "See podcaster workflow",
  },
  {
    id: "streamers",
    label: "Streamers",
    icon: Radio,
    summary:
      "Surface peak reactions and chat-worthy moments from hours of VODs without manual scrubbing.",
    input: "Twitch & Kick VODs",
    focus: "Energy spikes & clutch moments",
    output: "Facecam + gameplay highlights",
    href: "/use-cases/livestreamers",
    cta: "See streamer workflow",
  },
  {
    id: "educators",
    label: "Educators",
    icon: BookOpen,
    summary:
      "Break one lecture or workshop into clear, self-contained explainers viewers can follow on mute.",
    input: "Courses & workshops",
    focus: "Clean concept boundaries",
    output: "Word-synced lesson clips",
    href: "/use-cases",
    cta: "Explore use cases",
  },
  {
    id: "founders",
    label: "Founders",
    icon: Compass,
    summary:
      "Turn one keynote, demo, or fireside chat into weeks of sharp clips for LinkedIn and X.",
    input: "Interviews & keynotes",
    focus: "Clear thesis & proof points",
    output: "Editorial founder clips",
    href: "/use-cases",
    cta: "Explore use cases",
  },
  {
    id: "brands",
    label: "Brands",
    icon: Briefcase,
    summary:
      "Repurpose product launches and customer stories into consistent vertical assets across channels.",
    input: "Launch films & Q&As",
    focus: "Product reveals & brand voice",
    output: "Scheduled social clips",
    href: "/brands",
    cta: "RelatiV for brands",
  },
  {
    id: "agencies",
    label: "Agencies",
    icon: Layers,
    summary:
      "Run separate taste profiles, caption styles, and publishing calendars for every client roster.",
    input: "Multi-client video batches",
    focus: "Per-client taste memory",
    output: "Review-ready client queues",
    href: "/use-cases/agencies",
    cta: "See agency workflow",
  },
  {
    id: "clippers",
    label: "Clippers",
    icon: Scissors,
    summary:
      "Spot breakout moments fast, auto-reframe with crisp captions, and publish while the clip is hot.",
    input: "Creator streams & drops",
    focus: "Fast hooks & retention",
    output: "High-volume Shorts & Reels",
    href: "/clippers",
    cta: "See clipper tools",
  },
];

export default function WhoCanUse() {
  const sectionRef = useRef<HTMLElement>(null);
  const [activeId, setActiveId] = useState<string>(AUDIENCES[0].id);
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReducedMotion(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    const node = sectionRef.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      ([entry]) => setVisible(entry.isIntersecting),
      { threshold: 0.25 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible || paused || reducedMotion) return;
    const timer = window.setInterval(() => {
      setActiveId((current) => {
        const idx = AUDIENCES.findIndex((item) => item.id === current);
        return AUDIENCES[(idx + 1) % AUDIENCES.length].id;
      });
    }, 4500);
    return () => window.clearInterval(timer);
  }, [visible, paused, reducedMotion]);

  const active = AUDIENCES.find((item) => item.id === activeId) ?? AUDIENCES[0];

  return (
    <section
      ref={sectionRef}
      id="who-can-use"
      className={styles.section}
      aria-labelledby="who-can-use-heading"
    >
      <header className={styles.header} data-reveal>
        <SectionHeading
          id="who-can-use-heading"
          lead="Who really uses"
          accent="RelatiV"
        />
        <p>Anyone turning long footage into short clips with a point of view.</p>
      </header>

      <div
        className={styles.shell}
        onMouseEnter={() => setPaused(true)}
        onMouseLeave={() => setPaused(false)}
        onFocusCapture={() => setPaused(true)}
        onBlurCapture={() => setPaused(false)}
      >
        <div
          className={styles.pills}
          role="tablist"
          aria-label="Choose who uses RelatiV"
        >
          {AUDIENCES.map((role) => {
            const Icon = role.icon;
            const isActive = role.id === active.id;
            return (
              <button
                key={role.id}
                type="button"
                role="tab"
                id={`audience-tab-${role.id}`}
                aria-selected={isActive}
                aria-controls={`audience-panel-${role.id}`}
                onClick={() => setActiveId(role.id)}
                className={`${styles.pill} ${isActive ? styles.pillActive : ""}`}
              >
                <Icon size={15} strokeWidth={2} aria-hidden="true" />
                <span>{role.label}</span>
              </button>
            );
          })}
        </div>

        <div
          id={`audience-panel-${active.id}`}
          role="tabpanel"
          aria-labelledby={`audience-tab-${active.id}`}
          className={styles.panel}
        >
          <div className={styles.copyCol}>
            <h3 className={styles.roleTitle}>{active.label}</h3>
            <p className={styles.summary}>{active.summary}</p>
            <Link href={active.href} className={styles.link}>
              {active.cta}
              <ArrowUpRight size={14} strokeWidth={2} aria-hidden="true" />
            </Link>
          </div>

          <dl className={styles.metaList}>
            <div className={styles.metaRow}>
              <dt>Source</dt>
              <dd>{active.input}</dd>
            </div>
            <div className={styles.metaRow}>
              <dt>Focus</dt>
              <dd>{active.focus}</dd>
            </div>
            <div className={styles.metaRow}>
              <dt>Output</dt>
              <dd>{active.output}</dd>
            </div>
          </dl>
        </div>
      </div>
    </section>
  );
}
