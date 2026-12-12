"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Image from "next/image";
import { Figtree } from "next/font/google";
import { ArrowRight, Captions, Check, Download, Film, Pause, Play, Scissors } from "lucide-react";
import styles from "./FeatureSection.module.css";

const figtree = Figtree({ subsets: ["latin"], display: "swap" });
const media = "/feature-demos";
const timelineClips = [
  { title: "The opening", time: "00:30", start: "1.2%", width: "10%", id: "togi-1" },
  { title: "The car confession", time: "12:00", start: "30%", width: "12%", id: "togi-2" },
  { title: "The closer", time: "38:00", start: "94.5%", width: "5%", id: "togi-3" },
];
const studioClips = [
  { title: "The arrival", time: "00:45", id: "togi-s1" },
  { title: "The reaction", time: "00:55", id: "togi-s2" },
  { title: "The last word", time: "40:00", id: "togi-s3" },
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
        <div className={styles.toolbar}><span><Film size={13} /> Source timeline</span><span>40:07</span></div>
        <div className={styles.ruler}><span>00:00</span><span>10:00</span><span>20:00</span><span>30:00</span><span>40:00</span></div>
        <div className={styles.track}>
          <div className={styles.waveform}>
            {Array.from({ length: 76 }, (_, index) => (
              <i key={index} style={{ height: `${13 + Math.abs(Math.sin(index * 1.32) * Math.cos(index * 0.21)) * 78}%` }} />
            ))}
          </div>
          {timelineClips.map((clip, index) => (
            <div key={clip.id} className={styles.range} style={{ left: clip.start, width: clip.width, animationDelay: `${0.4 + index * 0.65}s` }} />
          ))}
          <div className={styles.playhead} />
        </div>
      </div>
      <div className={styles.extracted}>
        {timelineClips.map((clip, index) => (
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
  return (
    <div className={styles.framing}>
      <div className={`${styles.panel} ${styles.source}`}>
        <div className={styles.toolbar}><span>Original</span><span>16:9</span></div>
        <div className={styles.wideShot}>
          <Image src={`${media}/togi-source.webp`} alt="Togi in a wide house-tour room, before vertical reframing" width={1280} height={720} unoptimized />
          <span className={styles.cropBox} aria-hidden="true"><i /><i /><i /><i /></span>
        </div>
        <p className={styles.frameStatus}>
          <span className={styles.trackingDot} aria-hidden="true" />
          Subject tracked · 9:16
        </p>
      </div>
      <ArrowRight className={styles.frameArrow} size={16} aria-hidden="true" />
      <div className={`${styles.panel} ${styles.vertical}`}>
        <div className={styles.toolbar}><span>9:16</span><span className={styles.trackingDot} /></div>
        <div className={styles.verticalShot}>
          <Image src={`${media}/togi-source.webp`} alt="Vertical crop following Togi through the house tour" width={1280} height={720} unoptimized />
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
          src={`${media}/togi-caption.mp4`}
          poster={`${media}/togi-caption.webp`}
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
  const clip = studioClips[selected];

  return (
    <div className={`${styles.panel} ${styles.studio}`}>
      <div className={styles.toolbar}><span><Film size={13} /> Studio</span><span>3 clips ready</span></div>
      <div className={styles.studioBody}>
        <div className={styles.clipList} role="group" aria-label="Select a sample clip">
          {studioClips.map((item, index) => (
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
