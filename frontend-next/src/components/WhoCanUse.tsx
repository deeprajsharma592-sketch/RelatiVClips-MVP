"use client";
import SectionHeading from "./HomeSectionHeading";

import { useEffect, useRef, useState } from "react";
import {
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
import BrandLogo from "./BrandLogo";
import styles from "./WhoCanUse.module.css";

interface AudienceRole {
  id: string;
  label: string;
  icon: LucideIcon;
  angleDeg: number;
}

const CX = 500;
const CY = 230;
const RX = 340;
const RY = 170;
const INNER_RX = 187;
const INNER_RY = 93.5;

const AUDIENCES: AudienceRole[] = [
  { id: "creators", label: "Creators", icon: Video, angleDeg: -90 },
  { id: "podcasters", label: "Podcasters", icon: Mic, angleDeg: -45 },
  { id: "streamers", label: "Streamers", icon: Radio, angleDeg: 0 },
  { id: "educators", label: "Educators", icon: BookOpen, angleDeg: 45 },
  { id: "founders", label: "Founders", icon: Compass, angleDeg: 90 },
  { id: "brands", label: "Brands", icon: Briefcase, angleDeg: 135 },
  { id: "agencies", label: "Agencies", icon: Layers, angleDeg: 180 },
  { id: "clippers", label: "Clippers", icon: Scissors, angleDeg: 225 },
];

function pointOnEllipse(angleDeg: number, rx: number, ry: number) {
  const rad = (angleDeg * Math.PI) / 180;
  return {
    x: Number((CX + rx * Math.cos(rad)).toFixed(2)),
    y: Number((CY + ry * Math.sin(rad)).toFixed(2)),
  };
}

export default function WhoCanUse() {
  const sectionRef = useRef<HTMLElement>(null);
  const travelGlowRef = useRef<SVGCircleElement>(null);
  const travelBeadRef = useRef<SVGCircleElement>(null);

  const [visible, setVisible] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [activeId, setActiveId] = useState<string>(AUDIENCES[0].id);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [isPaused, setIsPaused] = useState(false);
  const [pulseKey, setPulseKey] = useState(0);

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

  const activeIndex = AUDIENCES.findIndex((item) => item.id === activeId);
  const activeRole = AUDIENCES[activeIndex] ?? AUDIENCES[0];

  const selectRole = (id: string) => {
    setActiveId(id);
    setPulseKey((prev) => prev + 1);
  };

  const cycleRole = () => {
    const next = AUDIENCES[(activeIndex + 1) % AUDIENCES.length];
    selectRole(next.id);
  };

  useEffect(() => {
    if (!visible || isPaused || reducedMotion) return;
    let intervalId: number | undefined;
    const kickId = window.setTimeout(() => {
      setActiveId((current) => {
        const idx = AUDIENCES.findIndex((item) => item.id === current);
        return AUDIENCES[(idx + 1) % AUDIENCES.length].id;
      });
      setPulseKey((prev) => prev + 1);
      intervalId = window.setInterval(() => {
        setActiveId((current) => {
          const idx = AUDIENCES.findIndex((item) => item.id === current);
          return AUDIENCES[(idx + 1) % AUDIENCES.length].id;
        });
        setPulseKey((prev) => prev + 1);
      }, 1650);
    }, 650);

    return () => {
      window.clearTimeout(kickId);
      if (intervalId !== undefined) window.clearInterval(intervalId);
    };
  }, [visible, isPaused, reducedMotion]);

  useEffect(() => {
    const glow = travelGlowRef.current;
    const bead = travelBeadRef.current;
    if (!glow || !bead || !visible || reducedMotion || pulseKey === 0) return;

    const target = pointOnEllipse(activeRole.angleDeg, RX, RY);
    const start = performance.now();
    const duration = 380;
    let frame = 0;

    const tick = (now: number) => {
      const raw = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - raw, 3);
      const t = 0.14 + eased * 0.78;
      const x = (CX + (target.x - CX) * t).toFixed(2);
      const y = (CY + (target.y - CY) * t).toFixed(2);
      const fade = raw < 0.78 ? 1 : Math.max(0, 1 - (raw - 0.78) / 0.22);

      glow.setAttribute("cx", x);
      glow.setAttribute("cy", y);
      glow.style.opacity = String(fade);

      bead.setAttribute("cx", x);
      bead.setAttribute("cy", y);
      bead.style.opacity = String(fade);

      if (raw < 1) {
        frame = requestAnimationFrame(tick);
      } else {
        glow.style.opacity = "0";
        bead.style.opacity = "0";
      }
    };

    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [pulseKey, activeRole.angleDeg, visible, reducedMotion]);

  const activeEnd = pointOnEllipse(activeRole.angleDeg, RX, RY);
  const innerDot = pointOnEllipse(activeRole.angleDeg, INNER_RX, INNER_RY);

  return (
    <section
      ref={sectionRef}
      id="who-can-use"
      className={styles.section}
      data-visible={visible}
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

      {/* Desktop & tablet minimalist constellation */}
      <div className={styles.constellationWrap}>
        <svg
          className={styles.webSvg}
          viewBox="0 0 1000 460"
          fill="none"
          aria-hidden="true"
        >
          <ellipse className={styles.ringOuter} cx={CX} cy={CY} rx={RX} ry={RY} />
          <ellipse className={styles.ringInner} cx={CX} cy={CY} rx={INNER_RX} ry={INNER_RY} />

          {AUDIENCES.map((role, index) => {
            if (role.id === activeId) return null;
            const end = pointOnEllipse(role.angleDeg, RX, RY);
            const isHovered = hoveredId === role.id;
            return (
              <line
                key={role.id}
                x1={CX}
                y1={CY}
                x2={end.x}
                y2={end.y}
                pathLength={1}
                className={`${styles.spoke} ${isHovered ? styles.spokeHovered : ""}`}
                style={{ transitionDelay: `${index * 30}ms` }}
              />
            );
          })}

          <g key={`${activeRole.id}-${pulseKey}`}>
            <line
              x1={CX}
              y1={CY}
              x2={activeEnd.x}
              y2={activeEnd.y}
              pathLength={1}
              className={`${styles.spokeActive} ${pulseKey > 0 ? styles.spokeActiveAnimating : ""}`}
            />
            <circle
              cx={innerDot.x}
              cy={innerDot.y}
              r={3.5}
              className={`${styles.dotPulse} ${pulseKey > 0 ? styles.dotPulseActive : ""}`}
            />
            <circle
              cx={innerDot.x}
              cy={innerDot.y}
              r={3.5}
              className={styles.activeDot}
            />
          </g>

          <circle ref={travelGlowRef} r={7} className={styles.travelGlow} />
          <circle ref={travelBeadRef} r={3.4} className={styles.travelBead} />
        </svg>

        <div className={styles.hubWrap}>
          {pulseKey > 0 && (
            <span key={pulseKey} className={styles.hubRipple} aria-hidden="true" />
          )}
          <button
            type="button"
            className={styles.hubButton}
            onClick={cycleRole}
            aria-label={`RelatiV hub. Highlighting ${activeRole.label}. Click to highlight next role.`}
          >
            <BrandLogo
              iconWidth={34}
              wordmarkClassName="font-display text-[20px] font-bold tracking-[-0.03em] text-[#141519]"
            />
          </button>
        </div>

        {AUDIENCES.map((role) => {
          const Icon = role.icon;
          const pos = pointOnEllipse(role.angleDeg, RX, RY);
          const isActive = role.id === activeId;
          return (
            <button
              key={role.id}
              type="button"
              aria-pressed={isActive}
              onClick={() => selectRole(role.id)}
              onMouseEnter={() => {
                setHoveredId(role.id);
                setIsPaused(true);
                selectRole(role.id);
              }}
              onMouseLeave={() => {
                setHoveredId(null);
                setIsPaused(false);
              }}
              onFocus={() => setIsPaused(true)}
              onBlur={() => setIsPaused(false)}
              className={`${styles.nodePill} ${isActive ? styles.nodePillActive : ""} ${
                isActive && pulseKey > 0 ? styles.nodePillArrived : ""
              }`}
              style={{
                left: `${(pos.x / 1000) * 100}%`,
                top: `${(pos.y / 460) * 100}%`,
              }}
            >
              <Icon size={18} strokeWidth={2} aria-hidden="true" />
              <span>{role.label}</span>
            </button>
          );
        })}
      </div>

      {/* Mobile compact hub & role selector */}
      <div className={styles.mobileWrap}>
        <div className={styles.mobileHubRow}>
          <button
            type="button"
            className={styles.mobileHubButton}
            onClick={cycleRole}
            aria-label={`RelatiV hub. Highlighting ${activeRole.label}. Tap to highlight next role.`}
          >
            <BrandLogo
              iconWidth={24}
              wordmarkClassName="font-display text-[15px] font-bold tracking-[-0.03em] text-[#141519]"
            />
          </button>
          <span className={styles.mobileStem} aria-hidden="true" />
        </div>

        <div className={styles.mobileMarquee} role="group" aria-label="Who uses RelatiV">
          <div className={styles.mobileTrack}>
            {[...AUDIENCES, ...AUDIENCES].map((role, index) => {
              const Icon = role.icon;
              const isActive = role.id === activeId;
              const isDuplicate = index >= AUDIENCES.length;
              return (
                <button
                  key={`${role.id}-${index}`}
                  type="button"
                  aria-pressed={isActive}
                  aria-hidden={isDuplicate || undefined}
                  tabIndex={isDuplicate ? -1 : undefined}
                  onClick={() => selectRole(role.id)}
                  className={`${styles.mobilePill} ${isActive ? styles.nodePillActive : ""}`}
                >
                  <Icon size={15} strokeWidth={2} aria-hidden="true" />
                  <span>{role.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
