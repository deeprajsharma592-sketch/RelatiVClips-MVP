"use client";

/**
 * StatCard — single big-number dashboard widget in the Dark Creative Studio
 * palette (#15171C deck, #F2EFE9 ink, #4D74FF cobalt, #E8A849 amber signal).
 *
 * Shared by /brands/dashboard and /clippers/dashboard.
 *
 * Variants:
 *  - default   → neutral studio deck
 *  - accent    → cobalt highlight
 *  - violet    → slate-cobalt secondary highlight
 *  - success   → emerald positive highlight
 *  - warning   → warm tungsten amber signal
 */

import { motion, useReducedMotion } from "framer-motion";

export interface StatCardProps {
  label: string;
  value: string;
  unit?: string;
  delta?: { value: string; positive?: boolean; label?: string };
  variant?: "default" | "accent" | "violet" | "success" | "warning";
  sparkline?: number[];
  icon?: string;
  caption?: string;
}

const BORDER: Record<NonNullable<StatCardProps["variant"]>, string> = {
  default: "rgba(242, 239, 233, 0.08)",
  accent: "rgba(77, 116, 255, 0.36)",
  violet: "rgba(124, 155, 255, 0.32)",
  success: "rgba(52, 211, 153, 0.32)",
  warning: "rgba(232, 168, 73, 0.38)",
};

const VALUE_COLOR: Record<NonNullable<StatCardProps["variant"]>, string> = {
  default: "#F2EFE9",
  accent: "#7C9BFF",
  violet: "#9CB3FF",
  success: "#34D399",
  warning: "#E8A849",
};

const SPARK_COLOR: Record<NonNullable<StatCardProps["variant"]>, string> = {
  default: "rgba(242, 239, 233, 0.38)",
  accent: "#4D74FF",
  violet: "#7C9BFF",
  success: "#34D399",
  warning: "#E8A849",
};

export default function StatCard({
  label,
  value,
  unit,
  delta,
  variant = "default",
  sparkline,
  icon,
  caption,
}: StatCardProps) {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div
      className="group relative overflow-hidden rounded-2xl bg-[#15171C] p-5 text-[#F2EFE9] shadow-[0_8px_24px_rgba(0,0,0,0.36)] transition-[transform,border-color,background-color] duration-200 hover:-translate-y-0.5 hover:bg-[#191C23] motion-reduce:transform-none motion-reduce:transition-none"
      style={{
        border: `1px solid ${BORDER[variant]}`,
      }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="text-xs font-medium text-[#F2EFE9]/[0.62]">
          {label}
        </div>
        {icon && (
          <span
            aria-hidden="true"
            className="text-sm text-[#F2EFE9]/45"
          >
            {icon}
          </span>
        )}
      </div>

      <div className="mt-3 flex items-baseline gap-1.5">
        <div
          className="font-display text-3xl font-semibold tracking-tight tabular-nums md:text-4xl"
          style={{ color: VALUE_COLOR[variant] }}
        >
          {value}
        </div>
        {unit && (
          <div className="text-sm font-medium text-[#F2EFE9]/[0.58]">
            {unit}
          </div>
        )}
      </div>

      {delta && (
        <div className="mt-2 flex items-center gap-1.5 text-xs">
          <span
            className="font-mono font-medium tabular-nums"
            style={{ color: delta.positive ? "#34D399" : "#F87171" }}
          >
            {delta.positive ? "▲" : "▼"} {delta.value}
          </span>
          {delta.label && (
            <span className="text-[#F2EFE9]/[0.58]">{delta.label}</span>
          )}
        </div>
      )}

      {caption && (
        <div className="mt-2 text-xs text-[#F2EFE9]/48">
          {caption}
        </div>
      )}

      {sparkline && sparkline.length > 0 && (
        <div className="mt-4 flex h-8 items-end gap-0.5">
          {sparkline.map((v, i) => {
            const max = Math.max(...sparkline, 1);
            const h = Math.max(8, (v / max) * 100);
            return (
              <motion.div
                key={i}
                className="flex-1 rounded-sm opacity-75 transition-opacity group-hover:opacity-100 motion-reduce:transition-none"
                style={{
                  height: `${h}%`,
                  background: SPARK_COLOR[variant],
                }}
                initial={prefersReducedMotion ? false : { height: 0 }}
                animate={{ height: `${h}%` }}
                transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.45, delay: i * 0.03 }}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}
