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
 * RelatiV's Split Frame mark paired with the supplied geometric wordmark.
 *
 * The lockup is rendered as a self-contained SVG so the wordmark keeps its
 * exact letterforms instead of being retyped in a fallback font.
 */
export default function BrandLogo({
  iconWidth = 42,
  className = "",
  onDark = false,
}: BrandLogoProps) {
  const height = Math.max(15, Math.round(iconWidth * 0.94));
  return (
    <span className={`inline-flex items-center ${className}`}>
      <Image
        src={onDark ? "/brand/relativ-logo-dark.svg" : "/brand/relativ-logo-light.svg"}
        alt="RelatiV"
        width={438}
        height={120}
        unoptimized
        style={{ height, width: "auto" }}
        className="block"
      />
    </span>
  );
}
