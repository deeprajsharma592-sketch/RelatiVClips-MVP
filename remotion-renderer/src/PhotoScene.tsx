import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";

export type PhotoStyleMode =
  | "noir_thriller"
  | "cutaway_explainer"
  | "editorial_collage";

export type PhotoFocus = "center" | "top" | "bottom" | "left" | "right";

export interface PhotoCrop {
  x: number;
  y: number;
  scale: number;
}

export interface PhotoOverlay {
  kind: "stamp" | "stat" | "pointer" | "quote";
  label: string;
  detail?: string;
  targetX?: number;
  targetY?: number;
}

export interface PhotoChoiceCard {
  prompt: string;
  optionA: string;
  optionB: string;
  cta?: string;
}

const RAW_URL_PATTERN = /^(?:https?:|data:|blob:|file:|\/\/)/i;

export function stagedPhoto(
  asset: string | undefined,
  urls?: Record<string, string>,
) {
  if (!asset || typeof asset !== "string" || !urls || typeof urls !== "object") {
    return undefined;
  }
  const trimmed = asset.trim();
  if (!trimmed || RAW_URL_PATTERN.test(trimmed)) return undefined;
  if (!Object.hasOwn(urls, asset)) return undefined;
  const resolved = urls[asset];
  return typeof resolved === "string" && resolved.length > 0
    ? resolved
    : undefined;
}

function clampUnit(value: number, min = 0, max = 1) {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

function focusPoint(focus?: PhotoFocus): { x: number; y: number } {
  switch (focus) {
    case "top":
      return { x: 0.5, y: 0.28 };
    case "bottom":
      return { x: 0.5, y: 0.72 };
    case "left":
      return { x: 0.3, y: 0.5 };
    case "right":
      return { x: 0.7, y: 0.5 };
    case "center":
    default:
      return { x: 0.5, y: 0.5 };
  }
}

export function computePhotoCamera(
  p: number,
  crop?: PhotoCrop,
  focus?: PhotoFocus,
  cameraMove?: string,
): { scale: number; originX: number; originY: number } {
  const progress = clampUnit(p);
  const smooth = progress * progress * (3 - 2 * progress);
  const eased = 0.2 * progress + 0.8 * smooth;
  const anchor = focusPoint(focus);
  const fx = crop ? clampUnit(crop.x) : anchor.x;
  const fy = crop ? clampUnit(crop.y) : anchor.y;
  const baseScale = crop ? clampUnit(crop.scale, 1, 2.5) : 1.05;

  let scale = baseScale + 0.07 * eased;
  let originX = fx;
  let originY = fy;

  switch (cameraMove) {
    case "push_in":
      scale = baseScale + 0.09 * eased;
      break;
    case "pull_out":
    case "crane_pull":
      scale = baseScale + 0.09 * (1 - eased);
      break;
    case "pan_left":
      scale = Math.max(baseScale, 1.16) + 0.03 * eased;
      originX = clampUnit(fx + 0.18 - 0.36 * eased, 0.05, 0.95);
      break;
    case "pan_right":
    case "pan_track":
      scale = Math.max(baseScale, 1.16) + 0.03 * eased;
      originX = clampUnit(fx - 0.18 + 0.36 * eased, 0.05, 0.95);
      break;
    case "drift_up":
      scale = Math.max(baseScale, 1.16) + 0.04 * eased;
      originY = clampUnit(fy + 0.18 - 0.36 * eased, 0.05, 0.95);
      break;
    case "punch_in": {
      const punch = 1 - Math.pow(1 - Math.min(1, progress * 2.5), 3);
      scale = Math.max(baseScale, 1.24) + 0.08 * punch;
      break;
    }
    default:
      break;
  }

  return { scale, originX, originY };
}

export function SceneOverlayBadge({
  overlay,
  p,
  accentColor,
  highlightColor,
  paper = false,
}: {
  overlay: PhotoOverlay;
  p: number;
  accentColor: string;
  highlightColor: string;
  paper?: boolean;
}) {
  const enter = 1 - Math.pow(1 - Math.min(1, clampUnit(p) * 4.5), 4);
  const ink = "#141519";
  const cream = "#FAF8F3";
  const surface = paper ? cream : "rgba(9, 13, 22, 0.86)";
  const textColor = paper ? ink : "#FFFFFF";
  const subColor = paper ? "rgba(20, 21, 25, 0.72)" : "rgba(255, 255, 255, 0.78)";

  if (overlay.kind === "pointer") {
    const tx = Math.round(clampUnit(overlay.targetX ?? 0.5, 0.14, 0.86) * 1080);
    const ty = Math.round(clampUnit(overlay.targetY ?? 0.44, 0.16, 0.62) * 1920);
    const placeLeft = tx > 540;
    const placeAbove = ty > 720;
    const elbowX = placeLeft ? Math.max(250, tx - 170) : Math.min(830, tx + 170);
    const elbowY = placeAbove ? Math.max(220, ty - 150) : Math.min(1040, ty + 140);
    const cardLeft = placeLeft ? Math.max(64, elbowX - 310) : Math.min(620, elbowX - 24);
    const cardTop = Math.max(120, Math.min(1020, elbowY - 52));
    const lineLen = Math.hypot(elbowX - tx, elbowY - ty) + 120;

    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        <svg
          viewBox="0 0 1080 1920"
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
          }}
        >
          <circle
            cx={tx}
            cy={ty}
            r={18 + 20 * (1 - enter)}
            fill="none"
            stroke={highlightColor}
            strokeWidth={5}
            opacity={enter * 0.95}
          />
          <circle cx={tx} cy={ty} r={8} fill={accentColor} stroke="#FFFFFF" strokeWidth={3} />
          <path
            d={`M ${tx} ${ty} L ${elbowX} ${elbowY} L ${placeLeft ? elbowX - 42 : elbowX + 42} ${elbowY}`}
            fill="none"
            stroke={highlightColor}
            strokeWidth={5}
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={lineLen}
            strokeDashoffset={lineLen * (1 - enter)}
          />
        </svg>
        <div
          dir="auto"
          data-riv-title=""
          style={{
            position: "absolute",
            left: cardLeft,
            top: cardTop,
            maxWidth: 400,
            padding: "14px 20px",
            borderRadius: 10,
            border: `2.5px solid ${highlightColor}`,
            background: surface,
            color: textColor,
            boxShadow: "0 16px 36px rgba(0,0,0,0.48)",
            opacity: enter,
            transform: `translateY(${(1 - enter) * 18}px)`,
          }}
        >
          <div
            style={{
              fontSize: 32,
              fontWeight: 900,
              lineHeight: 1.1,
              letterSpacing: "-0.01em",
            }}
          >
            {overlay.label}
          </div>
          {overlay.detail && (
            <div
              style={{
                marginTop: 6,
                fontSize: 22,
                fontWeight: 600,
                lineHeight: 1.25,
                color: subColor,
              }}
            >
              {overlay.detail}
            </div>
          )}
        </div>
      </AbsoluteFill>
    );
  }

  if (overlay.kind === "stat") {
    return (
      <div
        dir="auto"
        style={{
          position: "absolute",
          top: 104,
          left: 68,
          maxWidth: 944,
          padding: "20px 28px",
          borderRadius: 14,
          background: surface,
          borderLeft: `10px solid ${highlightColor}`,
          boxShadow: "0 20px 48px rgba(0,0,0,0.45)",
          color: textColor,
          opacity: enter,
          transform: `translateY(${(1 - enter) * -28}px) scale(${0.94 + 0.06 * enter})`,
        }}
      >
        <div
          data-riv-title=""
          style={{
            fontSize: 64,
            fontWeight: 900,
            lineHeight: 1.0,
            fontVariantNumeric: "tabular-nums",
            color: paper ? ink : highlightColor,
          }}
        >
          {overlay.label}
        </div>
        {overlay.detail && (
          <div
            style={{
              marginTop: 8,
              fontSize: 28,
              fontWeight: 700,
              lineHeight: 1.2,
              color: subColor,
              textTransform: "uppercase",
              letterSpacing: "0.06em",
            }}
          >
            {overlay.detail}
          </div>
        )}
      </div>
    );
  }

  if (overlay.kind === "quote") {
    return (
      <div
        dir="auto"
        style={{
          position: "absolute",
          top: 136,
          left: 68,
          right: 68,
          padding: "26px 32px",
          borderRadius: 14,
          background: surface,
          borderTop: `6px solid ${accentColor}`,
          boxShadow: "0 22px 54px rgba(0,0,0,0.48)",
          color: textColor,
          opacity: enter,
          transform: `translateY(${(1 - enter) * 28}px)`,
        }}
      >
        <div
          aria-hidden
          style={{
            fontSize: 72,
            lineHeight: 0.65,
            fontFamily: "Georgia, serif",
            color: accentColor,
            marginBottom: 10,
          }}
        >
          “
        </div>
        <div
          data-riv-title=""
          style={{
            fontSize: 40,
            fontWeight: 800,
            lineHeight: 1.22,
          }}
        >
          {overlay.label}
        </div>
        {overlay.detail && (
          <div
            style={{
              marginTop: 12,
              fontSize: 24,
              fontWeight: 700,
              color: subColor,
              letterSpacing: "0.04em",
            }}
          >
            — {overlay.detail}
          </div>
        )}
      </div>
    );
  }

  // Default: "stamp" (location / timestamp dossier badge)
  return (
    <div
      dir="auto"
      style={{
        position: "absolute",
        top: 96,
        left: 68,
        maxWidth: 880,
        padding: "14px 24px",
        borderRadius: 6,
        background: surface,
        borderTop: paper ? `2.5px solid ${ink}` : "1px solid rgba(255,255,255,0.22)",
        borderRight: paper ? `2.5px solid ${ink}` : "1px solid rgba(255,255,255,0.22)",
        borderBottom: paper ? `2.5px solid ${ink}` : "1px solid rgba(255,255,255,0.22)",
        borderLeft: `8px solid ${accentColor}`,
        boxShadow: "0 16px 36px rgba(0,0,0,0.45)",
        color: textColor,
        opacity: enter,
        transform: `translateX(${(1 - enter) * -32}px)`,
      }}
    >
      <div
        data-riv-title=""
        style={{
          fontSize: 30,
          fontWeight: 900,
          letterSpacing: "0.1em",
          textTransform: "uppercase",
          lineHeight: 1.12,
          fontVariantNumeric: "tabular-nums",
        }}
      >
        {overlay.label}
      </div>
      {overlay.detail && (
        <div
          style={{
            marginTop: 4,
            fontSize: 22,
            fontWeight: 600,
            color: subColor,
            letterSpacing: "0.05em",
            textTransform: "uppercase",
          }}
        >
          {overlay.detail}
        </div>
      )}
    </div>
  );
}

export function SceneChoiceCard({
  choiceCard,
  p,
  accentColor,
  highlightColor,
  paper = false,
}: {
  choiceCard: PhotoChoiceCard;
  p: number;
  accentColor: string;
  highlightColor: string;
  paper?: boolean;
}) {
  const enter = 1 - Math.pow(1 - Math.min(1, clampUnit(p) * 3.8), 4);
  const ink = "#141519";
  const bg = paper ? "rgba(250, 248, 243, 0.96)" : "rgba(8, 12, 22, 0.92)";
  const fg = paper ? ink : "#FFFFFF";

  return (
    <div
      dir="auto"
      data-riv-choice-card=""
      style={{
        position: "absolute",
        left: 64,
        right: 64,
        top: 905,
        padding: "24px 26px",
        borderRadius: 18,
        background: bg,
        border: paper ? `3px solid ${ink}` : "2px solid rgba(255,255,255,0.22)",
        boxShadow: paper ? `0 12px 0 ${ink}` : "0 24px 60px rgba(0,0,0,0.62)",
        color: fg,
        opacity: enter,
        transform: `translateY(${(1 - enter) * 44}px) scale(${0.96 + 0.04 * enter})`,
      }}
    >
      <div
        style={{
          fontSize: 30,
          fontWeight: 900,
          lineHeight: 1.18,
          textAlign: "center",
          marginBottom: 18,
        }}
      >
        {choiceCard.prompt}
      </div>
      <div style={{ display: "flex", gap: 16 }}>
        <div
          style={{
            flex: 1,
            padding: "16px 18px",
            borderRadius: 12,
            background: paper ? "#F0ECE0" : "rgba(255,255,255,0.08)",
            border: `2.5px solid ${accentColor}`,
            display: "flex",
            flexDirection: "column",
            gap: 6,
          }}
        >
          <span
            style={{
              alignSelf: "flex-start",
              padding: "3px 10px",
              borderRadius: 6,
              background: accentColor,
              color: "#FFFFFF",
              fontSize: 20,
              fontWeight: 900,
              letterSpacing: "0.06em",
            }}
          >
            A
          </span>
          <span style={{ fontSize: 26, fontWeight: 800, lineHeight: 1.18 }}>
            {choiceCard.optionA}
          </span>
        </div>
        <div
          style={{
            flex: 1,
            padding: "16px 18px",
            borderRadius: 12,
            background: paper ? "#F0ECE0" : "rgba(255,255,255,0.08)",
            border: `2.5px solid ${highlightColor}`,
            display: "flex",
            flexDirection: "column",
            gap: 6,
          }}
        >
          <span
            style={{
              alignSelf: "flex-start",
              padding: "3px 10px",
              borderRadius: 6,
              background: highlightColor,
              color: ink,
              fontSize: 20,
              fontWeight: 900,
              letterSpacing: "0.06em",
            }}
          >
            B
          </span>
          <span style={{ fontSize: 26, fontWeight: 800, lineHeight: 1.18 }}>
            {choiceCard.optionB}
          </span>
        </div>
      </div>
      {choiceCard.cta && (
        <div
          style={{
            marginTop: 14,
            textAlign: "center",
            fontSize: 22,
            fontWeight: 800,
            letterSpacing: "0.05em",
            textTransform: "uppercase",
            color: paper ? "#2546D8" : highlightColor,
          }}
        >
          {choiceCard.cta}
        </div>
      )}
    </div>
  );
}

type Props = {
  src: string;
  label: string;
  p: number;
  index: number;
  paper: boolean;
  styleMode?: PhotoStyleMode;
  crop?: PhotoCrop;
  focus?: PhotoFocus;
  cameraMove?: string;
  overlay?: PhotoOverlay;
  choiceCard?: PhotoChoiceCard;
  accentColor?: string;
  highlightColor?: string;
};

export function PhotoScene({
  src,
  label,
  p,
  index,
  paper,
  styleMode,
  crop,
  focus,
  cameraMove,
  overlay,
  choiceCard,
  accentColor,
  highlightColor,
}: Props) {
  const effectiveMode: PhotoStyleMode = styleMode ?? "editorial_collage";
  const isFullBleed =
    effectiveMode === "noir_thriller" || effectiveMode === "cutaway_explainer";
  const defaultAccent = paper
    ? "#FFE537"
    : effectiveMode === "cutaway_explainer"
      ? "#38BDF8"
      : "#FF6743";
  const resolvedAccent = accentColor || defaultAccent;
  const resolvedHighlight = highlightColor || "#FFE537";

  if (isFullBleed) {
    const isNoir = effectiveMode === "noir_thriller";
    const camera = computePhotoCamera(p, crop, focus, cameraMove);
    const enter = 1 - Math.pow(1 - Math.min(1, clampUnit(p) * 4.5), 4);

    return (
      <AbsoluteFill
        data-photo-mode={effectiveMode}
        style={{
          background: isNoir
            ? "#06070B"
            : "linear-gradient(180deg, #101827 0%, #1B273A 55%, #0D1420 100%)",
          color: "#FFFFFF",
          overflow: "hidden",
        }}
      >
        {!isNoir && (
          <AbsoluteFill
            style={{
              backgroundImage:
                "linear-gradient(rgba(255,255,255,0.045) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.045) 1px, transparent 1px)",
              backgroundSize: "72px 72px",
            }}
          />
        )}

        <AbsoluteFill style={{ overflow: "hidden" }}>
          <Img
            src={src}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transformOrigin: `${(camera.originX * 100).toFixed(2)}% ${(camera.originY * 100).toFixed(2)}%`,
              transform: `scale(${camera.scale.toFixed(4)})`,
              filter: isNoir ? "contrast(1.06) saturate(0.95)" : undefined,
            }}
          />
        </AbsoluteFill>

        {/* Vignette & caption scrim */}
        <AbsoluteFill
          style={{
            background: isNoir
              ? "radial-gradient(ellipse at 50% 42%, transparent 38%, rgba(4,5,10,0.68) 84%, rgba(3,4,8,0.92) 100%)"
              : "radial-gradient(ellipse at 50% 46%, transparent 48%, rgba(10,16,28,0.48) 100%)",
          }}
        />
        <AbsoluteFill
          style={{
            background: isNoir
              ? "linear-gradient(to top, rgba(3,4,8,0.90) 0%, rgba(3,4,8,0.52) 26%, transparent 52%)"
              : "linear-gradient(to top, rgba(8,14,26,0.82) 0%, rgba(8,14,26,0.34) 24%, transparent 48%)",
          }}
        />

        {/* Film grain */}
        <AbsoluteFill
          style={{
            backgroundImage:
              'url("' +
              staticFile("assets/motion/textures/grain_noise_256.png") +
              '")',
            opacity: isNoir ? 0.24 : 0.16,
            mixBlendMode: "overlay",
          }}
        />

        {/* Overlay badge or compact anchor stamp */}
        {overlay ? (
          <SceneOverlayBadge
            overlay={overlay}
            p={p}
            accentColor={resolvedAccent}
            highlightColor={resolvedHighlight}
          />
        ) : label ? (
          <div
            dir="auto"
            style={{
              position: "absolute",
              top: 96,
              left: 68,
              maxWidth: 920,
              padding: "12px 22px",
              borderRadius: isNoir ? 6 : 12,
              background: isNoir
                ? "rgba(8, 10, 18, 0.78)"
                : "rgba(15, 23, 42, 0.76)",
              borderLeft: `6px solid ${resolvedAccent}`,
              opacity: enter,
              transform: `translateY(${(1 - enter) * -18}px)`,
            }}
          >
            <div
              data-riv-title=""
              style={{
                fontSize: 34,
                fontWeight: 900,
                letterSpacing: isNoir ? "0.06em" : "0.02em",
                textTransform: isNoir ? "uppercase" : "none",
                lineHeight: 1.12,
              }}
            >
              {label}
            </div>
          </div>
        ) : null}

        {choiceCard && (
          <SceneChoiceCard
            choiceCard={choiceCard}
            p={p}
            accentColor={resolvedAccent}
            highlightColor={resolvedHighlight}
          />
        )}
      </AbsoluteFill>
    );
  }

  // Legacy / editorial_collage polaroid, torn paper, and circle frame layouts
  const layout = index % 3;
  const dark = "#0a101b",
    cream = "#f5efe0";
  const enter = 1 - (1 - Math.min(1, p * 5)) ** 4;
  const accent = accentColor || (paper ? "#ffe537" : "#ff6743");
  const camera = crop || focus || cameraMove
    ? computePhotoCamera(p, crop, focus, cameraMove)
    : { scale: 1.04 + p * 0.09, originX: 0.5, originY: 0.5 };
  const image = (
    <Img
      src={src}
      style={{
        width: "100%",
        height: "100%",
        objectFit: "cover",
        transformOrigin: `${(camera.originX * 100).toFixed(2)}% ${(camera.originY * 100).toFixed(2)}%`,
        transform: `scale(${camera.scale.toFixed(4)})`,
      }}
    />
  );
  return (
    <AbsoluteFill
      data-photo-mode="editorial_collage"
      style={{ background: paper ? cream : dark, color: paper ? dark : cream }}
    >
      <div
        style={{
          position: "absolute",
          inset: "0 0 650px",
          overflow: "hidden",
          background: dark,
        }}
      >
        <Img
          src={src}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.4,
            filter: "blur(28px)",
            transform: `scale(1.2) translateX(${p * 4 - 2}%)`,
          }}
        />
        <AbsoluteFill
          style={{
            background: `linear-gradient(transparent 55%,${paper ? cream : dark})`,
          }}
        />
      </div>
      {layout === 0 ? (
        <div
          style={{
            position: "absolute",
            left: 74,
            top: 170,
            width: 932,
            height: 875,
            background: cream,
            padding: "24px 24px 65px",
            boxShadow: "0 32px 50px #0006",
            transform: `translateY(${(1 - enter) * 160}px) rotate(${-6 + 4 * p}deg)`,
          }}
        >
          <div style={{ overflow: "hidden", height: "100%" }}>{image}</div>
          <div
            style={{
              position: "absolute",
              left: 315,
              top: -34,
              width: 300,
              height: 83,
              background: "#ddcda9be",
              transform: "rotate(4deg)",
            }}
          />
        </div>
      ) : layout === 1 ? (
        <div
          style={{
            position: "absolute",
            left: -55,
            top: 45,
            width: 1190,
            height: 1060,
            overflow: "hidden",
            clipPath:
              "polygon(0 0,100% 0,100% 94%,80% 96%,65% 95%,49% 98%,39% 97%,20% 99%,0 96%)",
            transform: `translateX(${(1 - enter) * 125}px)`,
          }}
        >
          {image}
        </div>
      ) : (
        <div
          style={{
            position: "absolute",
            left: 98,
            top: 145,
            width: 884,
            height: 884,
            borderRadius: "50%",
            overflow: "hidden",
            boxShadow: `0 0 0 15px ${cream},0 0 0 20px ${dark},0 0 0 25px ${accent}`,
            transform: `scale(${0.84 + 0.16 * enter})`,
          }}
        >
          {image}
        </div>
      )}
      {!choiceCard && (
        <div
          style={{
            position: "absolute",
            top: 1010,
            height: 265,
            left: 64,
            right: 64,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <div
            dir="auto"
            data-riv-title=""
            style={{
              background: paper ? dark : cream,
              color: paper ? cream : dark,
              fontWeight: 800,
              lineHeight: 1.08,
              textAlign: "center",
              fontSize: Math.min(
                128,
                1330 / Math.max(10, Array.from(label).length),
              ),
              padding: "19px 35px",
              overflowWrap: "anywhere",
              boxShadow: `0 15px ${accent}`,
              transform: `rotate(${layout === 1 ? -2 : 2}deg) translateY(${(1 - enter) * 60}px)`,
            }}
          >
            {label}
          </div>
        </div>
      )}
      {overlay && (
        <SceneOverlayBadge
          overlay={overlay}
          p={p}
          accentColor={resolvedAccent}
          highlightColor={resolvedHighlight}
          paper={paper}
        />
      )}
      {choiceCard && (
        <SceneChoiceCard
          choiceCard={choiceCard}
          p={p}
          accentColor={resolvedAccent}
          highlightColor={resolvedHighlight}
          paper={paper}
        />
      )}
      <AbsoluteFill
        style={{
          backgroundImage:
            'url("' +
            staticFile("assets/motion/textures/grain_noise_256.png") +
            '")',
          opacity: 0.55,
        }}
      />
    </AbsoluteFill>
  );
}
