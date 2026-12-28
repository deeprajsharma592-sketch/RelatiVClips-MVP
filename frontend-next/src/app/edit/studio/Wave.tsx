"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./Wave.module.css";

type Props = {
  started: number;
  estimate: number | null;
  phase: string;
};

function elapsed(started: number) {
  const seconds = Math.max(0, Math.floor((Date.now() - started) / 1000));
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

export default function Wave({ started, estimate, phase }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [time, setTime] = useState("0:00");

  useEffect(() => {
    const timer = window.setInterval(() => setTime(elapsed(started)), 500);
    return () => window.clearInterval(timer);
  }, [started]);

  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const { width, height } = ctx.canvas;
    const tiles = ctx.createLinearGradient(0, 0, 0, height);
    tiles.addColorStop(0, "#343438");
    tiles.addColorStop(1, "#1c1d21");
    const crest = ctx.createLinearGradient(0, 0, width, 0);
    crest.addColorStop(0, "#f27c9c");
    crest.addColorStop(0.31, "#e790da");
    crest.addColorStop(0.57, "#b094fa");
    crest.addColorStop(0.82, "#83c9f4");
    crest.addColorStop(1, "#69ebbe");

    let frame = 0;
    let last = -100;
    function draw(now: number) {
      if (!ctx) return;
      if (!motion.matches) frame = requestAnimationFrame(draw);
      if (now - last < 32) return;
      last = now;
      // Decorative activity, never a claim of completed work.
      const age = Math.max(0, Date.now() - started);
      const t = motion.matches ? 0 : age / 1000;
      const rise = motion.matches
        ? 0.38
        : 0.14 +
          0.77 *
            (1 - Math.exp(-age / Math.max(2000, (estimate || 30000) * 0.6)));
      ctx.clearRect(0, 0, width, height);
      for (let x = 0; x < width; x += 15) {
        const a = (x / width) * Math.PI * 2;
        const wave =
          1.55 * Math.sin(a * 1.45 - t * 1.44) +
          0.95 * Math.sin(a * 2.3 + t * 1.16) +
          0.44 * Math.cos(a * 3.2 - t * 1.91);
        const top = Math.round((1 - rise) * 64 + wave) * 15;
        ctx.fillStyle = tiles;
        for (let y = top + 30; y < height; y += 15)
          ctx.fillRect(x + 1, y + 1, 12, 12);
        ctx.fillStyle = crest;
        ctx.globalAlpha = 0.52;
        ctx.fillRect(x + 1, top + 16, 12, 12);
        ctx.globalAlpha = 1;
        ctx.fillRect(x + 1, top + 1, 12, 12);
      }
    }
    function start() {
      cancelAnimationFrame(frame);
      last = -100;
      draw(performance.now());
    }
    start();
    motion.addEventListener("change", start);
    return () => {
      cancelAnimationFrame(frame);
      motion.removeEventListener("change", start);
    };
  }, [started, estimate]);

  return (
    <div className={styles.wave}>
      <div className={styles.frame}>
        <canvas aria-hidden="true" width={540} height={960} ref={canvas} />
      </div>
      <div className={styles.caption}>
        <span role="status">{phase}</span>
        <time>Working for {time}</time>
      </div>
    </div>
  );
}
