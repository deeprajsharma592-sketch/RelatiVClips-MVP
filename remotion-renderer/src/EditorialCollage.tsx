import React from "react";
import { AbsoluteFill, staticFile } from "remotion";
import type { FacelessRun } from "./FacelessComposition";

const ink = "#151725",
  yellow = "#ffdf23",
  red = "#eb452c",
  paper = "#f6f1df";
const range = (n: number) => Array.from({ length: n }, (_, i) => i);
export function illustration(text: string, kind: string) {
  const percent = text.match(/(?:^|\s)(\d{1,3}(?:\.\d+)?)\s*%(?!\d)/);
  if (percent && +percent[1] <= 100)
    return { type: "share", value: +percent[1] };
  if (
    /\b(time|hours?|minutes?|seconds?|days?|years?|clock|deadline|tiempo|temps)\b|समय|घंटे/i.test(
      text,
    )
  )
    return { type: "clock" };
  if (
    /[$₹£€]|\b(cost|price|profits?|revenue|money|income|cash|savings?|dinero|argent)\b|पैसे/i.test(
      text,
    )
  )
    return { type: "coins" };
  return { type: kind === "highlighter_quote" ? "quote" : "eye" };
}

export function EditorialCollage({
  run,
  text,
  p,
  index,
}: {
  run: FacelessRun;
  text: string;
  p: number;
  index: number;
}) {
  const art = illustration(text, run.scene_kind);
  const side = index % 2 ? 1 : -1;
  const elapsed = p * (run.t1 - run.t0);
  const step = Math.floor(elapsed * 12) / 12;
  const enter = 1 - Math.pow(1 - Math.min(1, step / 0.42), 4);
  const swipe = Math.min(1, elapsed * 3.5);
  const label = run.hero_label.trim() || text.split(" ").slice(0, 3).join(" ");
  return (
    <AbsoluteFill style={{ background: paper, color: ink, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          backgroundImage: "radial-gradient(#16172a35 1.6px, transparent 2px)",
          backgroundSize: "12px 12px",
          transform: "scale(1.1) translateY(" + p * 56 + "px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          top: 260,
          left: -200,
          width: 1500,
          height: 830,
          background: ink,
          transform: "rotate(" + side * (6 - p * 4) + "deg)",
          clipPath:
            "polygon(0 3%,20% 2%,21% 3%,48% 1%,55% 2%,74% 0,100% 2%,100% 97%,75% 99%,66% 98%,44% 100%,35% 98%,18% 99%,0 97%)",
        }}
      />
      <svg
        viewBox="0 0 1080 1200"
        style={{
          position: "absolute",
          width: 1080,
          top: 46,
          transform:
            "translateX(" +
            side * (1 - enter) * 205 +
            "px) rotate(" +
            side * (9 - 8 * p) +
            "deg) scale(" +
            (0.92 + p * 0.09) +
            ")",
        }}
      >
        <circle cx="540" cy="530" r="366" fill={red} />
        {range(48).map((i) => (
          <path
            key={i}
            d="M540 120v48"
            transform={`rotate(${i * 7.5 + p * 16} 540 530)`}
            stroke={paper}
            strokeWidth={i % 4 ? 2 : 8}
          />
        ))}
        <g
          transform="translate(540 530)"
          style={{ filter: "drop-shadow(12px 22px 0px #0004)" }}
        >
          {art.type === "eye" ? (
            <>
              <path
                d="M-449 0Q0 -472 449 0Q0 472 -449 0"
                fill={paper}
                stroke={ink}
                strokeWidth="16"
              />
              <g transform={`translate(${side * (60 - 115 * p)} 0)`}>
                <circle r="205" fill={ink} />
                <circle
                  r="157"
                  stroke={yellow}
                  strokeWidth="53"
                  strokeDasharray="4 5"
                />
                <circle cx="-65" cy="-69" r="41" fill="white" />
              </g>
            </>
          ) : art.type === "coins" ? (
            range(5).map((i) => (
              <g
                key={i}
                transform={`translate(${Math.sin(i * 3) * 65} ${184 - i * 98 - (1 - Math.min(1, (step * 3.5) / (1 + i * 0.32))) * 470})`}
              >
                <rect x="-266" y="0" width="532" height="85" fill={ink} />
                {range(32).map((j) => (
                  <path
                    key={j}
                    d={`M${j * 16 - 248} 0v82`}
                    stroke={yellow}
                    strokeWidth="6"
                  />
                ))}
                <ellipse
                  rx="266"
                  ry="89"
                  fill={yellow}
                  stroke={ink}
                  strokeWidth="10"
                />
                <ellipse
                  rx="215"
                  ry="58"
                  stroke={ink}
                  strokeWidth="5"
                  fill="none"
                />
              </g>
            ))
          ) : art.type === "quote" ? (
            <text
              x="0"
              y="275"
              textAnchor="middle"
              fontFamily="Georgia,serif"
              fontSize="920"
              fill={yellow}
            >
              “
            </text>
          ) : (
            <>
              <circle r="294" fill={paper} stroke={ink} strokeWidth="16" />
              {art.type === "share" ? (
                <>
                  <circle r="203" fill="none" stroke={ink} strokeWidth="126" />
                  <circle
                    r="203"
                    fill="none"
                    stroke={yellow}
                    strokeWidth="126"
                    pathLength="100"
                    strokeDasharray={`${(art.value ?? 0) * swipe} 100`}
                    transform="rotate(-90)"
                  />
                </>
              ) : (
                <>
                  {range(60).map((i) => (
                    <path
                      key={i}
                      d={i % 5 ? "M0 -262v18" : "M0 -262v52"}
                      stroke={ink}
                      strokeWidth={i % 5 ? 4 : 14}
                      transform={`rotate(${i * 6})`}
                    />
                  ))}
                  <path d="M-122 -74L0 0" stroke={ink} strokeWidth="32" />
                  <path
                    d="M0 36V-226"
                    stroke={red}
                    strokeWidth="19"
                    transform={`rotate(${step * 100})`}
                  />
                  <circle r="20" fill={ink} />
                </>
              )}
            </>
          )}
        </g>
      </svg>
      <div
        style={{
          position: "absolute",
          top: 882,
          left: 66,
          right: 66,
          height: 365,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: `rotate(${side * 3}deg) translateY(${(1 - enter) * 68}px)`,
        }}
      >
        <div
          data-riv-title=""
          dir="auto"
          style={{
            position: "relative",
            background: paper,
            padding: "18px 32px",
            fontWeight: 800,
            fontSize: Math.min(
              178,
              1360 / Math.max(8, Array.from(label).length),
            ),
            textAlign: "center",
            lineHeight: 1.08,
            overflowWrap: "anywhere",
            boxShadow: "11px 16px 0 #151725",
          }}
        >
          <div
            style={{
              position: "absolute",
              inset: "44% -10px 6%",
              background: yellow,
              transformOrigin: "left",
              transform: `scaleX(${swipe}) rotate(-2deg)`,
            }}
          />
          <span style={{ position: "relative" }}>{label}</span>
        </div>
      </div>
      <AbsoluteFill
        style={{
          backgroundImage:
            'url("' +
            staticFile("assets/motion/textures/grain_noise_256.png") +
            '")',
          opacity: 0.78,
        }}
      />
    </AbsoluteFill>
  );
}
