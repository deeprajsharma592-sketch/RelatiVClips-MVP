import React from "react";
import type { CSSProperties } from "react";
import type { ResolvedMotionDesign } from "../tokens";
import { withAlpha } from "../tokens";
import { clamp01 } from "../motion-math";
import { MicroIcon } from "./MicroUI";
import { breatheScale, floatY, glassChipStyle, nfDisplay, nfText, nightfallPalette } from "./theme";

export interface PhonePromiseRow {
  label: string;
  time: string;
  done?: boolean;
}

const DEFAULT_ROWS: PhonePromiseRow[] = [
  { label: "Call Mom at 7", time: "19:00", done: true },
  { label: "Send the final draft", time: "21:00", done: false },
  { label: "Book the studio", time: "Tue", done: false },
];

/**
 * Glossy Nightfall phone mockup: metallic bezel, navy→indigo screen gradient,
 * real mini UI (YETA wordmark, status chip, "Remember the promise" tagline,
 * promise rows, progress ticks, streak chip). Pure CSS/SVG, no external assets.
 */
export const PhoneMockup: React.FC<{
  design: ResolvedMotionDesign;
  t: number;
  wordmark?: string;
  tagline?: string;
  rows?: PhonePromiseRow[];
  enter?: number;
  style?: CSSProperties;
}> = ({ design, t, wordmark = "YETA", tagline = "Remember the promise", rows, enter = 1, style }) => {
  const p = nightfallPalette(design);
  const time = Math.max(0, t);
  const rowList = rows && rows.length ? rows.slice(0, 3) : DEFAULT_ROWS;
  const float = floatY(time, 0.4, 9, 0.82);
  const tiltZ = Math.sin(time * 0.55) * 0.7;
  const glow = breatheScale(time, 0.6, 0.05, 0.62);
  const enterP = clamp01(enter);
  const screenPulse = 0.86 + 0.14 * Math.sin(time * 0.9 + 0.4);

  return (
    <div
      data-nightfall-phone
      style={{
        position: "relative",
        width: 424,
        height: 880,
        perspective: 1500,
        ...style,
      }}
    >
      {/* Soft blue halo behind device */}
      <div
        style={{
          position: "absolute",
          left: -120,
          top: 30,
          width: 664,
          height: 820,
          borderRadius: "50%",
          background: `radial-gradient(ellipse, ${withAlpha(p.accent2, 0.42)} 0%, ${withAlpha(
            p.accent2,
            0.14,
          )} 42%, rgba(111,139,255,0) 70%)`,
          transform: `scale(${glow.toFixed(4)})`,
          pointerEvents: "none",
        }}
      />
      {/* Floor shadow */}
      <div
        style={{
          position: "absolute",
          left: 30,
          right: 30,
          bottom: -18,
          height: 70,
          borderRadius: "50%",
          background: "radial-gradient(ellipse, rgba(0,0,0,0.6) 0%, rgba(0,0,0,0) 70%)",
          filter: "blur(8px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          transformStyle: "preserve-3d",
          transform: `translate3d(0, ${((1 - enterP) * 46 + float).toFixed(2)}px, 0) scale(${(
            0.93 +
            0.07 * enterP
          ).toFixed(4)}) rotateY(-12deg) rotateX(4deg) rotateZ(${(tiltZ + 1.2 - (1 - enterP) * 6).toFixed(
            2,
          )}deg)`,
          opacity: enterP,
        }}
      >
        {/* Side buttons */}
        <div
          style={{
            position: "absolute",
            right: -4,
            top: 226,
            width: 5,
            height: 96,
            borderRadius: 3,
            background: "linear-gradient(180deg, #3E4C86, #101833)",
            boxShadow: "inset 0 1px 0 rgba(255,255,255,0.3)",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: -4,
            top: 190,
            width: 5,
            height: 58,
            borderRadius: 3,
            background: "linear-gradient(180deg, #3E4C86, #101833)",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: -4,
            top: 264,
            width: 5,
            height: 58,
            borderRadius: 3,
            background: "linear-gradient(180deg, #3E4C86, #101833)",
          }}
        />

        {/* Metallic bezel */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: 68,
            padding: 11,
            boxSizing: "border-box",
            background:
              "linear-gradient(145deg, #4A5A98 0%, #19244E 20%, #070B1A 46%, #1D2A5A 72%, #05070F 100%)",
            boxShadow:
              "0 74px 140px rgba(0, 0, 0, 0.64), 0 0 0 1.5px rgba(255,255,255,0.2), 0 0 90px rgba(111,139,255,0.26), inset 0 1px 1px rgba(255,255,255,0.35)",
          }}
        >
          <div
            style={{
              position: "absolute",
              inset: 11,
              borderRadius: 57,
              overflow: "hidden",
              background:
                "linear-gradient(168deg, #1C2C68 0%, #101A45 40%, #24349A 74%, #4257E0 100%)",
            }}
          >
            {/* Screen glows */}
            <div
              style={{
                position: "absolute",
                left: -90,
                top: -110,
                width: 380,
                height: 380,
                borderRadius: "50%",
                background: `radial-gradient(circle, ${withAlpha(p.accent2, 0.6)} 0%, rgba(111,139,255,0) 68%)`,
                opacity: screenPulse,
              }}
            />
            <div
              style={{
                position: "absolute",
                right: -110,
                bottom: -60,
                width: 320,
                height: 320,
                borderRadius: "50%",
                background: `radial-gradient(circle, ${withAlpha(p.accent, 0.24)} 0%, rgba(255,200,87,0) 66%)`,
              }}
            />

            {/* Status bar */}
            <div
              style={{
                position: "absolute",
                top: 26,
                left: 32,
                right: 32,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                zIndex: 3,
              }}
            >
              <span style={{ ...nfText(design), fontSize: 16, color: "rgba(255,255,255,0.92)" }}>9:41</span>
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <div style={{ display: "flex", alignItems: "flex-end", gap: 2, height: 12 }}>
                  {[5, 7, 9, 12].map((h, i) => (
                    <span
                      key={`sig-${i}`}
                      style={{
                        width: 3,
                        height: h,
                        borderRadius: 1,
                        background: i < 3 ? "rgba(255,255,255,0.9)" : "rgba(255,255,255,0.35)",
                      }}
                    />
                  ))}
                </div>
                <span
                  style={{
                    width: 24,
                    height: 12,
                    borderRadius: 4,
                    border: "1.5px solid rgba(255,255,255,0.55)",
                    padding: 1.5,
                    boxSizing: "border-box",
                    display: "inline-flex",
                  }}
                >
                  <span
                    style={{
                      width: "72%",
                      height: "100%",
                      borderRadius: 2,
                      background: "#FFFFFF",
                      display: "block",
                    }}
                  />
                </span>
              </div>
            </div>

            {/* Dynamic island */}
            <div
              style={{
                position: "absolute",
                top: 20,
                left: "50%",
                width: 116,
                height: 33,
                marginLeft: -58,
                borderRadius: 999,
                background: "#03050C",
                boxShadow: "inset 0 0 0 1px rgba(255,255,255,0.07)",
                display: "flex",
                alignItems: "center",
                justifyContent: "flex-end",
                paddingRight: 11,
                boxSizing: "border-box",
                zIndex: 4,
              }}
            >
              <span
                style={{
                  width: 11,
                  height: 11,
                  borderRadius: 999,
                  background: "radial-gradient(circle at 34% 30%, #4E6BFF 0%, #101C4A 55%, #050814 100%)",
                  boxShadow: "0 0 0 1px rgba(255,255,255,0.08)",
                }}
              />
            </div>

            {/* App UI */}
            <div
              style={{
                position: "absolute",
                left: 26,
                right: 26,
                top: 72,
                bottom: 20,
                display: "flex",
                flexDirection: "column",
                zIndex: 2,
              }}
            >
              {/* Wordmark + status chip */}
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
                  <span
                    style={{
                      width: 32,
                      height: 32,
                      borderRadius: 10,
                      background: "linear-gradient(150deg, #8CA2FF 0%, #4759E8 100%)",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      color: "#FFFFFF",
                      boxShadow: "0 8px 18px rgba(71,89,232,0.45), inset 0 1px 0 rgba(255,255,255,0.4)",
                    }}
                  >
                    <MicroIcon name="spark" size={17} />
                  </span>
                  <span
                    style={{
                      ...nfDisplay(design),
                      fontSize: 25,
                      letterSpacing: "0.04em",
                      color: "#FFFFFF",
                    }}
                  >
                    {wordmark}
                  </span>
                </div>
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 11px",
                    borderRadius: 999,
                    background: "rgba(255,255,255,0.11)",
                    border: "1px solid rgba(255,255,255,0.16)",
                    ...nfText(design),
                    fontSize: 13.5,
                    color: "rgba(255,255,255,0.88)",
                  }}
                >
                  <span
                    style={{
                      width: 7,
                      height: 7,
                      borderRadius: 999,
                      background: "#6BF0A8",
                      boxShadow: "0 0 8px rgba(107,240,168,0.9)",
                    }}
                  />
                  Active
                </span>
              </div>

              {/* Tagline */}
              <div
                style={{
                  marginTop: 24,
                  ...nfDisplay(design),
                  fontSize: 31,
                  lineHeight: 1.08,
                  color: "#FFFFFF",
                  textShadow: "0 6px 20px rgba(4,8,24,0.35)",
                }}
              >
                {tagline}
              </div>
              <div
                style={{
                  marginTop: 8,
                  ...nfText(design),
                  fontSize: 14.5,
                  lineHeight: 1.3,
                  letterSpacing: "-0.005em",
                  color: "rgba(214,224,255,0.64)",
                }}
              >
                A quieter way to keep your word.
              </div>

              {/* Micro chips */}
              <div style={{ marginTop: 16, display: "flex", alignItems: "center", gap: 8 }}>
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 10px",
                    ...glassChipStyle(999),
                    ...nfText(design),
                    fontSize: 12,
                    color: "rgba(230,236,255,0.78)",
                    boxShadow: "none",
                  }}
                >
                  <MicroIcon name="clock" size={13} />
                  Today · 09:41
                </span>
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 10px",
                    borderRadius: 999,
                    background: withAlpha(p.accent, 0.15),
                    border: `1px solid ${withAlpha(p.accent, 0.32)}`,
                    ...nfText(design),
                    fontSize: 12,
                    color: p.accent,
                  }}
                >
                  3 kept
                </span>
              </div>

              {/* Progress ticks */}
              <div style={{ marginTop: 16, display: "flex", alignItems: "center", gap: 6 }}>
                {[0, 1, 2, 3, 4].map((i) => (
                  <span
                    key={`pt-${i}`}
                    style={{
                      flex: 1,
                      height: 6,
                      borderRadius: 999,
                      background:
                        i < 3
                          ? `linear-gradient(90deg, ${p.accent2}, #94A8FF)`
                          : "rgba(255,255,255,0.14)",
                      boxShadow: i < 3 ? `0 0 10px ${withAlpha(p.accent2, 0.55)}` : undefined,
                    }}
                  />
                ))}
              </div>

              {/* Promise rows */}
              <div
                style={{
                  marginTop: 18,
                  display: "flex",
                  flexDirection: "column",
                  gap: 9,
                }}
              >
                {rowList.map((row, idx) => (
                  <div
                    key={`promise-${idx}-${row.label}`}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 11,
                      padding: "11px 12px",
                      borderRadius: 17,
                      background: row.done ? "rgba(111,139,255,0.17)" : "rgba(255,255,255,0.075)",
                      border: `1px solid ${
                        row.done ? withAlpha(p.accent2, 0.38) : "rgba(255,255,255,0.09)"
                      }`,
                      boxShadow: "inset 0 1px 0 rgba(255,255,255,0.07)",
                    }}
                  >
                    <span
                      style={{
                        width: 34,
                        height: 34,
                        borderRadius: 11,
                        flex: "0 0 auto",
                        display: "inline-flex",
                        alignItems: "center",
                        justifyContent: "center",
                        background: row.done
                          ? "linear-gradient(150deg, #8CA2FF, #4759E8)"
                          : "rgba(255,255,255,0.07)",
                        border: row.done ? "none" : "1.5px solid rgba(255,255,255,0.22)",
                        color: row.done ? "#0B1030" : "rgba(255,255,255,0.5)",
                        boxShadow: row.done ? "0 6px 14px rgba(71,89,232,0.4)" : undefined,
                      }}
                    >
                      {row.done ? (
                        <MicroIcon name="check" size={17} />
                      ) : (
                        <span style={{ width: 8, height: 8, borderRadius: 999, background: "rgba(255,255,255,0.22)" }} />
                      )}
                    </span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div
                        style={{
                          ...nfText(design),
                          fontSize: 15.5,
                          lineHeight: 1.15,
                          color: row.done ? "#FFFFFF" : "rgba(255,255,255,0.86)",
                          whiteSpace: "nowrap",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                        }}
                      >
                        {row.label}
                      </div>
                      <div style={{ marginTop: 6, display: "flex", alignItems: "center", gap: 5 }}>
                        <span
                          style={{
                            width: row.done ? 56 : 92,
                            height: 5,
                            borderRadius: 999,
                            background: row.done ? withAlpha(p.accent2, 0.5) : "rgba(255,255,255,0.14)",
                          }}
                        />
                        <span
                          style={{
                            width: row.done ? 28 : 46,
                            height: 5,
                            borderRadius: 999,
                            background: "rgba(255,255,255,0.1)",
                          }}
                        />
                      </div>
                    </div>
                    <span
                      style={{
                        flex: "0 0 auto",
                        padding: "5px 8px",
                        borderRadius: 8,
                        background: "rgba(7,11,26,0.42)",
                        border: "1px solid rgba(255,255,255,0.09)",
                        ...nfText(design),
                        fontSize: 11.5,
                        color: "rgba(226,233,255,0.72)",
                        fontVariantNumeric: "tabular-nums",
                      }}
                    >
                      {row.time}
                    </span>
                  </div>
                ))}
              </div>

              {/* Skeleton rows */}
              <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 8, opacity: 0.55 }}>
                {[0.76, 0.58].map((w, i) => (
                  <div
                    key={`skel-${i}`}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      padding: "9px 12px",
                      borderRadius: 15,
                      background: "rgba(255,255,255,0.04)",
                      border: "1px dashed rgba(255,255,255,0.1)",
                    }}
                  >
                    <span style={{ width: 22, height: 22, borderRadius: 7, background: "rgba(255,255,255,0.1)" }} />
                    <span
                      style={{
                        width: `${w * 100}%`,
                        height: 7,
                        borderRadius: 999,
                        background: "rgba(255,255,255,0.12)",
                      }}
                    />
                  </div>
                ))}
              </div>

              <div style={{ flex: 1 }} />

              {/* Bottom streak chip */}
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "11px 14px",
                  borderRadius: 16,
                  background: "rgba(7,11,26,0.44)",
                  border: "1px solid rgba(255,255,255,0.09)",
                  backdropFilter: "blur(10px)",
                }}
              >
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 8,
                    ...nfText(design),
                    fontSize: 13,
                    color: "rgba(232,238,255,0.84)",
                  }}
                >
                  <span
                    style={{
                      width: 24,
                      height: 24,
                      borderRadius: 8,
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      background: withAlpha(p.accent, 0.2),
                      color: p.accent,
                    }}
                  >
                    <MicroIcon name="bolt" size={13} />
                  </span>
                  12 day streak
                </span>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  {[0, 1, 2, 3, 4, 5, 6].map((i) => (
                    <span
                      key={`sd-${i}`}
                      style={{
                        width: 5,
                        height: 5,
                        borderRadius: 999,
                        background: i < 5 ? p.accent : "rgba(255,255,255,0.18)",
                      }}
                    />
                  ))}
                </span>
              </div>
              <div
                style={{
                  width: 124,
                  height: 5,
                  borderRadius: 999,
                  background: "rgba(255,255,255,0.46)",
                  margin: "12px auto 0",
                }}
              />
            </div>

            {/* Glass reflection / sheen */}
            <div
              style={{
                position: "absolute",
                inset: 0,
                pointerEvents: "none",
                background:
                  "linear-gradient(122deg, rgba(255,255,255,0.18) 0%, rgba(255,255,255,0.04) 21%, rgba(255,255,255,0) 42%, rgba(255,255,255,0) 72%, rgba(255,255,255,0.06) 88%, rgba(255,255,255,0) 100%)",
                mixBlendMode: "screen",
                opacity: 0.9,
              }}
            />
          </div>
        </div>
      </div>
    </div>
  );
};
