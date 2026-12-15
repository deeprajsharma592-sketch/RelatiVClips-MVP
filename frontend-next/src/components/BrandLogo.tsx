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
  const width = Math.round(iconWidth * 1.12 * (438 / 120));
  return (
    <span className={`inline-flex min-w-0 max-w-full items-center align-middle ${className}`}>
      <Image
        src={onDark ? "/brand/relativ-logo-dark.svg" : "/brand/relativ-logo-light.svg"}
        alt="RelatiV"
        width={438}
        height={120}
        unoptimized
        style={{ width, height: "auto" }}
        className="block max-w-full"
      />
    </span>
  );
}
