import React from "react";

export const families = [
  "trend",
  "bars",
  "donut",
  "pulse",
  "clock",
  "calendar",
  "target",
  "orbit",
  "network",
  "route",
  "stack",
  "split",
  "chat",
  "ticket",
  "folder",
  "search",
  "shield",
  "idea",
  "quote",
  "chapter",
] as const;

export type Family = (typeof families)[number];

const unit = (n: number) => Math.max(0, Math.min(1, n));
const radians = (deg: number) => (Math.PI * deg) / 180;
const point = (deg: number, r: number) => [
  60 + r * Math.cos(radians(deg)),
  50 + r * Math.sin(radians(deg)),
];

/** Local, illustrative marks. No axes, measurements or numbers are inferred. */
export function Graphic({
  family,
  label,
  accent,
  p,
  time,
}: {
  family: Family;
  label: string;
  accent: string;
  p: number;
  time: number;
}) {
  const descending =
    /\b(fell|decrease[ds]?|decline[ds]?|drop(?:ped)?|down|falling|lost|shr[ai]nk|lower|loss)\b/i.test(
      label,
    );
  const percentage = label.match(/(?:^|[^\d.,])(\d{1,3}(?:[.,]\d+)?)\s*%/u);
  const value = Number(percentage?.[1].replace(",", "."));
  const share = value <= 100 ? value / 100 : 0.62;
  const ink = "currentColor";
  const beat = Math.sin(time * 4);
  const step = (i: number) => unit(p * 1.7 - i * 0.16);
  const pen = { pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - p };
  const dot = (x: number, y: number, r: number, key: number) => (
    <circle key={key} cx={x} cy={y} r={r} fill={accent} stroke="none" />
  );
  const paths = (): React.ReactNode => {
    switch (family) {
      case "trend":
        return (
          <>
            <path
              opacity=".25"
              d="M12 18V83H110 M12 55H110 M12 29H110"
              strokeWidth={2}
            />
            <g
              transform={descending ? "translate(0 95) scale(1 -1)" : undefined}
            >
              <path
                d="M15 72L38 50L55 60L99 19"
                strokeWidth={8}
                stroke={accent}
                {...pen}
              />
              <path
                opacity={step(4)}
                d="M77 18H101V42"
                transform={`translate(${beat * 2} ${-beat * 2})`}
              />
            </g>
          </>
        );
      case "bars":
        return (
          <>
            {(descending ? [71, 41, 51, 32] : [32, 51, 41, 71]).map((h, i) => (
              <rect
                key={i}
                x={14 + i * 25}
                y={85 - h * step(i)}
                width={17}
                height={h * step(i)}
                rx={4}
                stroke="none"
                fill={i === 3 ? accent : ink}
                opacity={0.5 + i * 0.16}
              />
            ))}
            <path d="M10 92H110" strokeWidth={2} {...pen} />
          </>
        );
      case "donut":
        return (
          <>
            <circle cx="60" cy="50" r="33" opacity=".2" strokeWidth="18" />
            <circle
              cx="60"
              cy="50"
              r="33"
              stroke={accent}
              strokeWidth="18"
              pathLength="1"
              strokeDasharray={`${share * p} 1`}
              strokeLinecap="butt"
              transform={`rotate(${-90 + beat * 5} 60 50)`}
            />
            <path d="M60 37V63M47 50H73" strokeWidth="4" {...pen} />
          </>
        );
      case "pulse":
        return (
          <>
            <path
              d="M7 54H33L41 29L55 86L71 14L82 54H111"
              stroke={accent}
              strokeWidth={7}
              {...pen}
            />
            {[26, 54, 80].map((y) => (
              <path d={`M7 ${y}h104`} opacity={0.2} key={y} strokeWidth="1.5" />
            ))}
            <path
              d={`M${8 + 104 * (time % 1)} 9v82`}
              strokeWidth="2"
              opacity={0.45}
            />
          </>
        );
      case "clock":
        return (
          <>
            <circle cx="60" cy="50" r="40" {...pen} />
            {[0, 90, 180, 270].map((a) => (
              <path
                key={a}
                d="M60 18v4"
                transform={`rotate(${a} 60 50)`}
                strokeWidth={3}
              />
            ))}
            <path
              d="M60 31V50L78 56"
              stroke={accent}
              strokeWidth={7}
              {...pen}
            />
            <path
              d="M60 51V20"
              strokeWidth="2"
              transform={`rotate(${p * 130 + time * 52} 60 50)`}
            />
          </>
        );
      case "calendar":
        return (
          <>
            <rect x="19" y="20" width="82" height="68" rx="10" {...pen} />
            <path d="M38 11v17M81 11v17M21 39h78" />
            <path
              d="M43 62l12 11 22-20"
              stroke={accent}
              strokeWidth="8"
              {...pen}
            />
          </>
        );
      case "target":
        return (
          <>
            {[38, 25, 12].map((r, i) => (
              <circle
                key={r}
                cx="53"
                cy="55"
                r={r * step(i)}
                stroke={i === 2 ? accent : ink}
                opacity={0.45 + i * 0.26}
              />
            ))}
            <path
              stroke={accent}
              strokeWidth={6}
              d="M53 55L94 14M81 27V12M81 27H98"
              transform={`translate(${24 * (1 - p)} ${-24 * (1 - p)})`}
            />
          </>
        );
      case "orbit":
        return (
          <>
            <circle cx="60" cy="50" r={19 * p} fill={accent} stroke="none" />
            <g transform={`rotate(${-24 + beat * 5} 60 50)`}>
              <ellipse
                cx="60"
                cy="50"
                rx="52"
                ry="23"
                strokeWidth={3}
                {...pen}
              />
              <circle
                cx={60 + 52 * Math.cos(time * 3)}
                cy={50 + 23 * Math.sin(time * 3)}
                r="7"
                stroke="none"
                fill={ink}
              />
            </g>
          </>
        );
      case "network":
        return (
          <>
            {[0, 72, 144, 216, 288].map((a, i) => {
              const [x, y] = point(a + time * 9, 39);
              return (
                <g key={a}>
                  <path d={`M60 50L${x} ${y}`} strokeWidth={3} {...pen} />
                  {dot(x, y, 8 * step(i), i)}
                </g>
              );
            })}
            <circle cx="60" cy="50" r="9" stroke="none" fill={ink} />
          </>
        );
      case "route":
        return (
          <>
            <path
              d="M20 73C30 9 96 93 99 21"
              stroke={accent}
              strokeWidth={6}
              {...pen}
            />
            <circle cx="20" cy="73" r="8" />
            <circle cx="99" cy="21" r={9 + beat * 2} opacity={step(4)} />
          </>
        );
      case "stack":
        return (
          <>
            {[2, 1, 0].map((i) => (
              <path
                key={i}
                d="M12 29L60 10L108 29L60 49Z"
                fill={i === 0 ? accent : "none"}
                stroke={i === 0 ? accent : ink}
                opacity={step(2 - i)}
                transform={`translate(0 ${i * (19 + beat * 2) + (1 - step(2 - i)) * 23})`}
              />
            ))}
          </>
        );
      case "split":
        return (
          <>
            <path
              d="M14 21H38Q60 21 60 50T84 79H107M14 79H38Q60 79 60 50T84 21H107"
              {...pen}
            />
            <path
              stroke={accent}
              strokeWidth={7}
              d="M94 9L107 21L94 33M94 67L107 79L94 91"
              opacity={step(4)}
            />
          </>
        );
      case "chat":
        return (
          <>
            <path
              d="M27 16H93Q105 16 105 28V59Q105 71 93 71H56L31 88V71H27Q15 71 15 59V28Q15 16 27 16Z"
              {...pen}
            />
            {[0, 1, 2].map((i) =>
              dot(39 + i * 21, 45 - 4 * Math.sin(time * 6 - i), 6 * step(i), i),
            )}
          </>
        );
      case "ticket":
        return (
          <>
            <g transform={`rotate(${-9 + beat * 2} 60 50)`}>
              <path
                d="M12 20H108V41A9 9 0 0 0 108 59V80H12V59A9 9 0 0 0 12 41Z"
                {...pen}
              />
              <path d="M77 22V78" strokeDasharray="6 8" strokeWidth="3" />
              <path
                d="M32 51L43 62L61 40"
                stroke={accent}
                strokeWidth="7"
                {...pen}
              />
            </g>
          </>
        );
      case "folder":
        return (
          <>
            <path
              d="M14 75V24Q14 17 21 17H44L55 29H94Q101 29 101 36V53"
              {...pen}
            />
            <path
              strokeWidth="3"
              d="M34 55V27H82V55"
              transform={`translate(0 ${-11 * p + beat * 3})`}
            />
            <path
              d="M14 80L23 43H110L101 80Z"
              stroke={accent}
              fill={accent}
              opacity={step(2)}
            />
          </>
        );
      case "search":
        return (
          <>
            <g transform={`translate(${beat * 6} 0)`}>
              <circle cx="50" cy="40" r="30" {...pen} />
              <path
                d="M72 62L100 89"
                strokeWidth="10"
                stroke={accent}
                {...pen}
              />
              <path d="M34 38Q35 27 47 24" opacity=".48" strokeWidth="3" />
            </g>
          </>
        );
      case "shield":
        return (
          <>
            <path d="M60 8L96 21V41Q96 74 60 92Q24 74 24 41V21Z" {...pen} />
            <path
              d="M42 49L56 62L79 36"
              stroke={accent}
              strokeWidth="8"
              {...pen}
            />
          </>
        );
      case "idea":
        return (
          <>
            <path
              d="M46 71C46 57 33 56 33 39A27 27 0 1 1 87 39C87 56 74 57 74 71ZM49 81H71M54 90H66"
              {...pen}
            />
            <path
              d="M53 40L60 48L67 40M60 48V68M11 40H20M100 40H109M17 16L24 22M96 22L103 16"
              stroke={accent}
              opacity={0.8 + beat * 0.2}
            />
          </>
        );
      case "quote":
        return (
          <>
            {[0, 1].map((i) => (
              <path
                key={i}
                transform={`translate(${i * 47} ${(1 - step(i)) * 24})`}
                d="M15 77V52Q15 22 48 17L50 30Q32 35 32 47H51V77Z"
                fill={i ? accent : ink}
                stroke="none"
                opacity={step(i)}
              />
            ))}
          </>
        );
      case "chapter":
        return (
          <>
            <path
              d="M60 84Q37 68 12 74V19Q37 14 60 29Q83 14 108 19V74Q83 68 60 84V29"
              {...pen}
            />
            <path
              d="M77 18V52L85 46L93 52V16"
              stroke={accent}
              fill={accent}
              transform={`translate(0 ${(1 - p) * -14})`}
            />
          </>
        );
    }
  };
  return (
    <svg
      width="130"
      height="108"
      viewBox="0 0 120 100"
      fill="none"
      stroke={ink}
      strokeWidth={5}
      strokeLinecap="round"
      strokeLinejoin="round"
      style={{ flexShrink: 0 }}
    >
      {paths()}
    </svg>
  );
}
