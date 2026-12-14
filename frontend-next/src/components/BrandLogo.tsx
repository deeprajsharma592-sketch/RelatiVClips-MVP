import Image from "next/image";
import type { CSSProperties } from "react";

interface BrandLogoProps {
  iconWidth?: number;
  wordmarkClassName?: string;
  wordmarkStyle?: CSSProperties;
  className?: string;
  /** Use the lockup cut for dark surfaces (ivory wordmark). */
  onDark?: boolean;
}

/**
 * RelatiV's outlined R mark paired with the supplied geometric wordmark.
 *
 * The lockup is rendered as a self-contained SVG so the wordmark keeps its
 * exact letterforms instead of being retyped in a fallback font.
 */
export default function BrandLogo({
  iconWidth = 42,
  className = "drop-shadow-[0_1px_1px_rgba(20,21,25,0.18)]",
  onDark = false,
}: BrandLogoProps) {
  const height = Math.max(15, Math.round(iconWidth * 0.79));
  return (
    <span className={`inline-flex items-center ${className}`}>
      <Image
        src={onDark ? "/brand/relativ-logo-dark.svg" : "/brand/relativ-logo-light.svg"}
        alt="RelatiV"
        width={664}
        height={156}
        unoptimized
        style={{ height, width: "auto" }}
        className="block"
      />
    </span>
  );
}
