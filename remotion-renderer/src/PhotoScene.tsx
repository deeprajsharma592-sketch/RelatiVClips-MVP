import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";

export function stagedPhoto(
  asset: string | undefined,
  urls?: Record<string, string>,
) {
  return asset && urls && Object.hasOwn(urls, asset) ? urls[asset] : undefined;
}

type Props = {
  src: string;
  label: string;
  p: number;
  index: number;
  paper: boolean;
};
export function PhotoScene({ src, label, p, index, paper }: Props) {
  const layout = index % 3;
  const dark = "#0a101b",
    cream = "#f5efe0";
  const enter = 1 - (1 - Math.min(1, p * 5)) ** 4;
  const accent = paper ? "#ffe537" : "#ff6743";
  const image = (
    <Img
      src={src}
      style={{
        width: "100%",
        height: "100%",
        objectFit: "cover",
        transform: `scale(${1.04 + p * 0.09})`,
      }}
    />
  );
  return (
    <AbsoluteFill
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
