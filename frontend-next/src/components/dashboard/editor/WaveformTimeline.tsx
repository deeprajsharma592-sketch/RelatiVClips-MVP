"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play, RotateCcw, RotateCw } from "lucide-react";
import type { EditorWord } from "@/types/editor";

function stamp(value: number, precise = false) {
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  return `${minutes.toString().padStart(2, "0")}:${seconds.toFixed(precise ? 2 : 0).padStart(precise ? 5 : 2, "0")}`;
}

export default function WaveformTimeline({
  videoUrl,
  duration,
  currentTime,
  trimStart,
  trimEnd,
  words,
  isPlaying,
  playbackRate,
  onSeek,
  onTrimChange,
  onTogglePlay,
  onPlaybackRate,
}: {
  videoUrl: string;
  duration: number;
  currentTime: number;
  trimStart: number;
  trimEnd: number;
  words: EditorWord[];
  isPlaying: boolean;
  playbackRate: number;
  onSeek: (time: number) => void;
  onTrimChange: (start: number, end: number) => void;
  onTogglePlay: () => void;
  onPlaybackRate: (rate: number) => void;
}) {
  const railRef = useRef<HTMLDivElement>(null);
  const [peaks, setPeaks] = useState<number[]>([]);
  const [wordSnap, setWordSnap] = useState(true);
  const [dragging, setDragging] = useState<"start" | "end" | "playhead" | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const build = async () => {
      let context: AudioContext | undefined;
      try {
        const response = await fetch(videoUrl, { signal: controller.signal });
        if (!response.ok) throw new Error("Audio unavailable");
        const buffer = await response.arrayBuffer();
        context = new AudioContext();
        const audio = await context.decodeAudioData(buffer.slice(0));
        const data = audio.getChannelData(0);
        const bars = 220;
        const step = Math.max(1, Math.floor(data.length / bars));
        const result = Array.from({ length: bars }, (_, index) => {
          let max = 0;
          const from = index * step;
          for (let i = from; i < Math.min(data.length, from + step); i += Math.max(1, Math.floor(step / 80))) max = Math.max(max, Math.abs(data[i]));
          return Math.max(0.05, max);
        });
        const ceiling = Math.max(...result, 0.1);
        if (!controller.signal.aborted) setPeaks(result.map((peak) => peak / ceiling));
      } catch {
        if (!controller.signal.aborted) setPeaks([]);
      } finally {
        void context?.close();
      }
    };
    void build();
    return () => controller.abort();
  }, [videoUrl]);

  const pct = (value: number) => `${Math.max(0, Math.min(100, (value / Math.max(duration, 0.1)) * 100))}%`;
  const snapPoints = useMemo(() => words.flatMap((word) => [word.start, word.end]), [words]);

  useEffect(() => {
    if (!dragging) return;
    const move = (event: PointerEvent) => {
      const rect = railRef.current?.getBoundingClientRect();
      if (!rect) return;
      let value = Math.max(0, Math.min(duration, ((event.clientX - rect.left) / rect.width) * duration));
      if (wordSnap && snapPoints.length && dragging !== "playhead") {
        const nearest = snapPoints.reduce((best, point) => Math.abs(point - value) < Math.abs(best - value) ? point : best);
        if (Math.abs(nearest - value) <= 0.3) value = nearest;
      }
      if (dragging === "start") onTrimChange(Math.min(value, trimEnd - 0.5), trimEnd);
      else if (dragging === "end") onTrimChange(trimStart, Math.max(value, trimStart + 0.5));
      else onSeek(value);
    };
    const up = () => setDragging(null);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up, { once: true });
    return () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
  }, [dragging, duration, onSeek, onTrimChange, snapPoints, trimEnd, trimStart, wordSnap]);

  return (
    <div className="border-t border-[#F2EFE9]/[0.08] bg-[#15171C] px-4 py-3 lg:px-6">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1.5">
          <button type="button" onClick={() => onSeek(Math.max(trimStart, currentTime - 1))} aria-label="Rewind 1 second" className="grid size-8 place-items-center rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] text-[#F2EFE9]/[0.62] transition hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]" title="J · rewind 1 second"><RotateCcw className="size-3.5" /></button>
          <button type="button" onClick={onTogglePlay} aria-label={isPlaying ? "Pause preview" : "Play preview"} className="grid size-9 place-items-center rounded-lg bg-[#4D74FF] text-[#F2EFE9] transition hover:bg-[#3D64F0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">{isPlaying ? <Pause className="size-4 fill-current" /> : <Play className="size-4 fill-current" />}</button>
          <button type="button" onClick={() => onSeek(Math.min(trimEnd, currentTime + 1))} aria-label="Forward 1 second" className="grid size-8 place-items-center rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] text-[#F2EFE9]/[0.62] transition hover:border-[#F2EFE9]/[0.16] hover:text-[#F2EFE9] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]" title="L · forward 1 second"><RotateCw className="size-3.5" /></button>
          <select aria-label="Playback speed" value={playbackRate} onChange={(event) => onPlaybackRate(Number(event.target.value))} className="ml-1 h-8 rounded-lg border border-[#F2EFE9]/[0.08] bg-[#1D2028] px-2 font-mono text-[10px] tabular-nums text-[#F2EFE9]/85 outline-none transition hover:border-[#F2EFE9]/[0.16] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]">
            <option value={1}>1.0×</option><option value={1.25}>1.25×</option><option value={1.5}>1.5×</option>
          </select>
        </div>
        <div className="flex items-center gap-4 font-mono text-[10px] tabular-nums text-[#F2EFE9]/50">
          <span>IN <b className="text-[#F2EFE9]">{stamp(trimStart, true)}</b></span>
          <span>OUT <b className="text-[#F2EFE9]">{stamp(trimEnd, true)}</b></span>
          <label className="flex cursor-pointer items-center gap-1.5 text-[#F2EFE9]/[0.62]"><input type="checkbox" checked={wordSnap} onChange={(event) => setWordSnap(event.target.checked)} className="accent-[#4D74FF]" /> Word snap</label>
        </div>
      </div>

      <div
        ref={railRef}
        className="relative h-24 touch-none select-none overflow-hidden rounded-lg border border-[#F2EFE9]/[0.08] bg-[#0E0F12]"
        onPointerUpCapture={() => {
          const active = document.activeElement;
          if (active instanceof HTMLElement) active.blur();
        }}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          const rect = event.currentTarget.getBoundingClientRect();
          onSeek(Math.max(0, Math.min(duration, ((event.clientX - rect.left) / rect.width) * duration)));
          setDragging("playhead");
        }}
      >
        <div className="absolute inset-0 flex items-center gap-px px-1">
          {peaks.map((peak, index) => <span key={index} className="min-w-px flex-1 rounded-full bg-[#F2EFE9]/25" style={{ height: `${Math.max(6, peak * 70)}%` }} />)}
        </div>
        <div className="absolute inset-y-0 bg-[#4D74FF]/[0.14]" style={{ left: pct(trimStart), right: `${100 - Number.parseFloat(pct(trimEnd))}%` }} />
        <div className="absolute inset-y-0 left-0 bg-[#0E0F12]/75" style={{ width: pct(trimStart) }} />
        <div className="absolute inset-y-0 right-0 bg-[#0E0F12]/75" style={{ width: `${100 - Number.parseFloat(pct(trimEnd))}%` }} />

        {(["start", "end"] as const).map((kind) => {
          const value = kind === "start" ? trimStart : trimEnd;
          return <button key={kind} type="button" aria-label={kind === "start" ? "Trim start" : "Trim end"} onPointerDown={(event) => { event.stopPropagation(); setDragging(kind); }} className="absolute inset-y-0 z-20 w-3 -translate-x-1/2 cursor-ew-resize bg-[#4D74FF] shadow-[0_0_16px_rgba(77,116,255,0.35)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F2EFE9]" style={{ left: pct(value) }}><span className="absolute top-1/2 left-1/2 h-5 w-px -translate-x-1/2 -translate-y-1/2 bg-[#F2EFE9]/80" /></button>;
        })}
        <button type="button" aria-label="Scrub playhead" onPointerDown={(event) => { event.stopPropagation(); setDragging("playhead"); }} className="absolute inset-y-0 z-30 w-px bg-[#F2EFE9] shadow-[0_0_10px_rgba(242,239,233,0.45)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4D74FF]" style={{ left: pct(currentTime) }}><span className={`absolute -top-0.5 left-1/2 size-2 -translate-x-1/2 rotate-45 ${isPlaying ? "bg-[#E8A849]" : "bg-[#F2EFE9]"}`} /></button>
        <span className="absolute bottom-1 left-2 font-mono text-[9px] tabular-nums text-[#F2EFE9]/40">00:00</span>
        <span className="absolute right-2 bottom-1 font-mono text-[9px] tabular-nums text-[#F2EFE9]/40">{stamp(duration)}</span>
      </div>
    </div>
  );
}
