"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Image from "next/image";
import { Figtree } from "next/font/google";
import { ArrowRight, Captions, Check, Download, Film, Pause, Play, Scissors } from "lucide-react";
import styles from "./FeatureSection.module.css";

const figtree = Figtree({ subsets: ["latin"], display: "swap" });
const media = "/feature-demos";
const clips = [
  { title: "A different perspective", time: "04:12", start: "14%", width: "12%", id: "perspective" },
  { title: "The turning point", time: "12:47", start: "40%", width: "14%", id: "turning-point" },
  { title: "One last thought", time: "23:06", start: "75%", width: "14%", id: "last-thought" },
];

function FeatureCard({ title, copy, children }: { title: string; copy: ReactNode; children: ReactNode }) {
  const card = useRef<HTMLElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (!card.current) return;
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { threshold: 0.3 });
    observer.observe(card.current);
    return () => observer.disconnect();
  }, []);

  return (
    <article ref={card} className={styles.card} data-visible={visible}>
      <div className={styles.scene}>{children}</div>
      <div className={styles.copy}>
        <h3>{title}</h3>
        <p>{copy}</p>
      </div>
    </article>
  );
}

function Timeline() {
  return (
    <div className={styles.discovery} aria-hidden="true">
      <div className={`${styles.panel} ${styles.timeline}`}>
        <div className={styles.toolbar}><span><Film size={13} /> Source timeline</span><span>32:00</span></div>
        <div className={styles.ruler}><span>00:00</span><span>08:00</span><span>16:00</span><span>24:00</span><span>32:00</span></div>
        <div className={styles.track}>
          <div className={styles.waveform}>
            {Array.from({ length: 76 }, (_, index) => (
              <i key={index} style={{ height: `${13 + Math.abs(Math.sin(index * 1.32) * Math.cos(index * 0.21)) * 78}%` }} />
            ))}
          </div>
          {clips.map((clip, index) => (
            <div key={clip.id} className={styles.range} style={{ left: clip.start, width: clip.width, animationDelay: `${0.4 + index * 0.65}s` }} />
          ))}
          <div className={styles.playhead} />
        </div>
      </div>
      <div className={styles.extracted}>
        {clips.map((clip, index) => (
          <div key={clip.id} className={`${styles.panel} ${styles.extractedClip}`} style={{ animationDelay: `${0.62 + index * 0.65}s` }}>
            <Image src={`${media}/${clip.id}.webp`} alt="" width={540} height={960} unoptimized />
            <span><Scissors size={10} /> {clip.time}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Framing() {
  const [speaker, setSpeaker] = useState<number | null>(null);

  return (
    <div className={styles.framing} data-speaker={speaker ?? "auto"}>
      <div className={`${styles.panel} ${styles.source}`}>
        <div className={styles.toolbar}><span>Original</span><span>16:9</span></div>
        <div className={styles.wideShot}>
          <Image src={`${media}/podcast.webp`} alt="Two podcast guests with microphones" width={1920} height={1080} unoptimized />
          <span className={styles.cropBox} aria-hidden="true"><i /><i /><i /><i /></span>
        </div>
        <div className={styles.speakerButtons} role="group" aria-label="Choose a speaker to frame">
          {[0, 1].map((index) => (
            <button key={index} type="button" aria-pressed={speaker === index} onClick={() => setSpeaker(index)}>
              Speaker {index + 1}
            </button>
          ))}
        </div>
      </div>
      <ArrowRight className={styles.frameArrow} size={16} aria-hidden="true" />
      <div className={`${styles.panel} ${styles.vertical}`}>
        <div className={styles.toolbar}><span>9:16</span><span className={styles.trackingDot} /></div>
        <div className={styles.verticalShot}>
          <Image src={`${media}/podcast.webp`} alt="Vertical crop following the selected speaker" width={1920} height={1080} unoptimized />
        </div>
      </div>
    </div>
  );
}

const captionWords = [
  { text: "And", start: 0.18 },
  { text: "it", start: 0.32 },
  { text: "looks", start: 0.36 },
  { text: "cool.", start: 0.62 },
];

function CaptionDemo() {
  const video = useRef<HTMLVideoElement>(null);
  const [style, setStyle] = useState("highlight");
  const [playing, setPlaying] = useState(false);
  const [word, setWord] = useState(0);

  useEffect(() => {
    const player = video.current;
    if (!player) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let attempted = false;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) {
        player.pause();
      } else if (!attempted && !motion.matches) {
        attempted = true;
        void player.play().catch(() => undefined);
      }
    }, { threshold: 0.65 });
    observer.observe(player);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const player = video.current;
    if (!playing || !player) return;
    let frame: number;
    const syncWord = () => {
      const index = captionWords.findLastIndex(({ start }) => player.currentTime >= start);
      setWord(index);
      frame = requestAnimationFrame(syncWord);
    };
    syncWord();
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  async function togglePlayback() {
    const player = video.current;
    if (!player) return;
    if (player.paused) {
      await player.play().catch(() => undefined);
    } else {
      player.pause();
    }
  }

  return (
    <div className={styles.captionDemo} data-caption-style={style}>
      <div className={styles.captionScreen}>
        <video
          ref={video}
          src={`${media}/caption.mp4`}
          poster={`${media}/caption.webp`}
          muted
          playsInline
          preload="none"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
        <button className={styles.playButton} type="button" onClick={togglePlayback} aria-label={playing ? "Pause caption demo" : "Play caption demo"}>
          {playing ? <Pause size={14} /> : <Play size={14} />}
        </button>
        <div className={styles.captionLine} aria-label={captionWords.map(({ text }) => text).join(" ")}>
          {captionWords.map(({ text }, index) => (
            <span key={text} data-active={index === word} aria-hidden="true">{text}</span>
          ))}
        </div>
      </div>
      <div className={`${styles.panel} ${styles.stylePicker}`} role="group" aria-label="Caption style">
        <Captions size={17} aria-hidden="true" />
        <button type="button" aria-pressed={style === "highlight"} onClick={() => setStyle("highlight")}><span aria-hidden="true">Aa</span> Highlight</button>
        <button type="button" aria-pressed={style === "outline"} onClick={() => setStyle("outline")}><span aria-hidden="true">Aa</span> Outline</button>
      </div>
    </div>
  );
}

function StudioDemo() {
  const [selected, setSelected] = useState(1);
  const [preview, setPreview] = useState(false);
  const clip = clips[selected];

  return (
    <div className={`${styles.panel} ${styles.studio}`}>
      <div className={styles.toolbar}><span><Film size={13} /> Studio</span><span>3 clips ready</span></div>
      <div className={styles.studioBody}>
        <div className={styles.clipList} role="group" aria-label="Select a sample clip">
          {clips.map((item, index) => (
            <button type="button" key={item.id} aria-pressed={selected === index} onClick={() => { setSelected(index); setPreview(false); }}>
              <Image src={`${media}/${item.id}.webp`} alt="" width={540} height={960} unoptimized />
              <span>{item.title}</span>
              {selected === index && <Check size={12} aria-hidden="true" />}
            </button>
          ))}
        </div>
        <div className={styles.studioPreview}>
          <div className={styles.previewMedia} key={clip.id}>
            {preview ? (
              <video src={`${media}/${clip.id}.mp4`} poster={`${media}/${clip.id}.webp`} aria-label={clip.title} autoPlay muted playsInline onEnded={() => setPreview(false)} />
            ) : (
              <Image src={`${media}/${clip.id}.webp`} alt="" width={540} height={960} unoptimized />
            )}
            <button type="button" className={styles.playButton} onClick={() => setPreview(!preview)} aria-label={preview ? "Stop clip preview" : `Preview ${clip.title}`}>
              {preview ? <Pause size={13} /> : <Play size={13} />}
            </button>
          </div>
          <a className={styles.download} href={`${media}/${clip.id}.mp4`} download aria-label={`Download sample clip: ${clip.title}`}><Download size={13} /> Download</a>
        </div>
      </div>
    </div>
  );
}

export default function FeatureSection() {
  return (
    <section id="features" className={`${styles.section} ${figtree.className}`} aria-labelledby="feature-heading">
      <h2 id="feature-heading">From long video to shareable clips</h2>
      <div className={styles.grid}>
        <FeatureCard
          title="Find the moments worth clipping"
          copy={<>Paste a YouTube link or upload a video. RelatiV finds <strong>moments that can stand on their own.</strong></>}
        >
          <Timeline />
        </FeatureCard>
        <FeatureCard
          title="Keep the speaker in frame"
          copy={<>Turn widescreen footage into <strong>vertical clips that follow the speaker.</strong></>}
        >
          <Framing />
        </FeatureCard>
        <FeatureCard
          title="Give every clip captions"
          copy={<>Add <strong>automatic captions</strong> and choose a style that fits your video.</>}
        >
          <CaptionDemo />
        </FeatureCard>
        <FeatureCard
          title="Review and share your clips"
          copy={<>Preview the cuts, <strong>pick your favorites,</strong> and download them to share.</>}
        >
          <StudioDemo />
        </FeatureCard>
      </div>
    </section>
  );
}
