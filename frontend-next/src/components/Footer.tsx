"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Rewind } from "lucide-react";
import BrandLogo from "@/components/BrandLogo";

const sections = {
  Product: [
    ["How it works", "/services"],
    ["Creator taste", "/features/creator-taste"],
    ["Use cases", "/use-cases"],
    ["For streamers", "/use-cases/livestreamers"],
    ["Plans & pricing", "/plans"],
    ["Sign up", "/signup"],
  ],
  Marketplace: [
    ["For creators", "/creators"],
    ["For clippers", "/clippers"],
    ["For brands", "/brands"],
    ["Browse campaigns", "/campaigns"],
  ],
  Resources: [
    ["Help center", "/help-center"],
    ["Learning center", "/learning-center"],
    ["Personalization", "/personalization"],
    ["Blog", "/blog"],
  ],
  Company: [
    ["About RelatiV", "/about"],
    ["What’s new", "/changelog"],
    ["Press", "/press"],
    ["Contact us", "/contact"],
  ],
};

const TIMELINE_WIDTH = 1200;
const MIN_CLIP_WIDTH = 60;
const HANDLE_HIT_RADIUS = 12;

const waveform = Array.from({ length: 200 }, (_, index) => {
  const height = 3 + Math.round(22 * Math.abs(Math.sin(index * 0.13) * Math.cos(index * 2.6)));
  return `M${index * 6 + 3} ${32 - height}v${height * 2}`;
});

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

type DragState = {
  mode: "move" | "resize-left" | "resize-right";
  pointerStartX: number;
  initialStart: number;
  initialWidth: number;
};

function ClipTimeline() {
  const svgRef = useRef<SVGSVGElement>(null);
  const dragRef = useRef<DragState | null>(null);
  const [range, setRange] = useState({ start: 756, width: 222 });

  const toSvgX = (clientX: number) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return 0;
    return ((clientX - rect.left) / rect.width) * TIMELINE_WIDTH;
  };

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      const isHorizontal = Math.abs(e.deltaX) > Math.abs(e.deltaY) || e.shiftKey;
      if (!isHorizontal) return;
      e.preventDefault();
      const delta = Math.abs(e.deltaX) > 0 ? e.deltaX : e.deltaY;
      setRange((prev) => ({
        ...prev,
        start: clamp(prev.start + delta * 0.8, 0, TIMELINE_WIDTH - prev.width),
      }));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const handlePointerDown = (e: PointerEvent<SVGSVGElement>) => {
    const x = toSvgX(e.clientX);
    const end = range.start + range.width;
    let mode: DragState["mode"] = "move";
    let initialStart = range.start;

    if (Math.abs(x - range.start) <= HANDLE_HIT_RADIUS) {
      mode = "resize-left";
    } else if (Math.abs(x - end) <= HANDLE_HIT_RADIUS) {
      mode = "resize-right";
    } else if (x < range.start || x > end) {
      initialStart = clamp(x - range.width / 2, 0, TIMELINE_WIDTH - range.width);
      setRange((prev) => ({ ...prev, start: initialStart }));
    }

    dragRef.current = {
      mode,
      pointerStartX: x,
      initialStart,
      initialWidth: range.width,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: PointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = toSvgX(e.clientX) - drag.pointerStartX;

    if (drag.mode === "move") {
      setRange({
        start: clamp(drag.initialStart + dx, 0, TIMELINE_WIDTH - drag.initialWidth),
        width: drag.initialWidth,
      });
    } else if (drag.mode === "resize-left") {
      const maxStart = drag.initialStart + drag.initialWidth - MIN_CLIP_WIDTH;
      const newStart = clamp(drag.initialStart + dx, 0, maxStart);
      setRange({
        start: newStart,
        width: drag.initialStart + drag.initialWidth - newStart,
      });
    } else {
      const newWidth = clamp(drag.initialWidth + dx, MIN_CLIP_WIDTH, TIMELINE_WIDTH - drag.initialStart);
      setRange({
        start: drag.initialStart,
        width: newWidth,
      });
    }
  };

  const handlePointerEnd = () => {
    dragRef.current = null;
    // Pointer interaction should not leave a focus ring around the timeline.
    // Blur the document's active element instead of the SVG (SVGElement
    // focus/blur support differs across browsers).
    const active = document.activeElement as HTMLElement | null;
    active?.blur();
  };

  const handleKeyDown = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = (e.metaKey || e.ctrlKey ? 54 : 18) * (e.key === "ArrowLeft" ? -1 : 1);
    setRange((prev) => {
      if (e.shiftKey) {
        return {
          ...prev,
          width: clamp(prev.width + step, MIN_CLIP_WIDTH, TIMELINE_WIDTH - prev.start),
        };
      }
      return {
        ...prev,
        start: clamp(prev.start + step, 0, TIMELINE_WIDTH - prev.width),
      };
    });
  };

  const startBar = Math.max(0, Math.ceil((range.start - 3) / 6));
  const endBar = Math.min(waveform.length, Math.floor((range.start + range.width - 3) / 6) + 1);
  const endX = range.start + range.width;

  return (
    <svg
      ref={svgRef}
      role="slider"
      tabIndex={0}
      aria-label="Interactive clip timeline selection"
      aria-valuemin={0}
      aria-valuemax={Math.round(TIMELINE_WIDTH - range.width)}
      aria-valuenow={Math.round(range.start)}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onClick={(event) => event.currentTarget.blur()}
      onKeyDown={handleKeyDown}
      className="h-10 w-full cursor-pointer touch-none select-none rounded focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white sm:h-16"
      viewBox="0 0 1200 64"
      preserveAspectRatio="none"
      fill="none"
      strokeLinecap="round"
      strokeWidth="3"
    >
      <path stroke="#50535e" d={waveform.join("")} />
      <rect
        x={range.start}
        y="2"
        width={range.width}
        height="60"
        rx="6"
        fill="#ffcc00"
        fillOpacity=".09"
        stroke="#ffcc00"
        strokeWidth="2"
        className="cursor-grab active:cursor-grabbing"
      />
      <path stroke="#ffcc00" className="pointer-events-none" d={waveform.slice(startBar, endBar).join("")} />
      <path stroke="#ffcc00" strokeWidth="6" className="pointer-events-none" d={`M${range.start + 1} 22v20M${endX - 1} 22v20`} />
      <rect x={range.start - HANDLE_HIT_RADIUS} y="2" width={HANDLE_HIT_RADIUS * 2} height="60" fill="transparent" className="cursor-ew-resize" />
      <rect x={endX - HANDLE_HIT_RADIUS} y="2" width={HANDLE_HIT_RADIUS * 2} height="60" fill="transparent" className="cursor-ew-resize" />
    </svg>
  );
}

export default function Footer() {
  const pathname = usePathname();
  if (
    pathname.startsWith("/dashboard") || pathname.startsWith("/onboarding") || pathname.startsWith("/editor") ||
    ["/login", "/signup", "/forgot-password", "/reset-password"].includes(pathname)
  ) return null;

  return (
    <footer id="site-footer" className="relative z-[1] bg-[#141519] px-5 text-sm leading-relaxed text-[#bfc2cb] sm:px-10 [&_a:hover]:text-[#ffcc00] [&_a:focus-visible]:outline-2 [&_a:focus-visible]:outline-offset-4 [&_button:focus-visible]:outline-2 [&_button:focus-visible]:outline-offset-4 [&_button:focus-visible]:outline-white">
      <div className="mx-auto max-w-7xl pt-8 sm:pt-12">
        <ClipTimeline />
        <div className="grid gap-9 py-10 lg:grid-cols-[1fr_3fr] lg:py-14">
          <div>
            <Link href="/" aria-label="RelatiV home" className="inline-flex text-white">
              <BrandLogo iconWidth={54} onDark />
            </Link>
            <p className="mt-4 max-w-[32ch] text-base">Turn long videos into short clips that sound like you, with captions and framing to match.</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-4 gap-y-7 sm:grid-cols-4">
            {Object.entries(sections).map(([title, links]) => (
              <div key={title}>
                <h2 className="mb-3 text-base font-semibold text-white">{title}</h2>
                <ul>
                  {links.map(([label, href]) => (
                    <li key={href}><Link className="inline-block py-2" href={href}>{label}</Link></li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-4 py-7 text-[13px]">
          <p>© RelatiV by 80 Galaxy Media <span className="ml-4 hidden sm:inline">Built in Bengaluru</span></p>
          <nav aria-label="Legal" className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <Link href="/privacy">Privacy</Link>
            <Link href="/terms">Terms</Link>
            <Link href="/youtube-api-services">YouTube API Services</Link>
            <Link href="/contact">Contact</Link>
          </nav>
          <a href="#main-content" className="inline-flex items-center gap-2 py-2 text-white"><Rewind size={15} aria-hidden /> Back to top</a>
        </div>
      </div>
    </footer>
  );
}
