import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Clapperboard,
  Layers,
  Mic,
  Scissors,
  Sparkles,
  Video,
} from "lucide-react";
import BrandLogo from "@/components/BrandLogo";
import styles from "./edit-hub.module.css";

const WAVEFORM_BARS: ReadonlyArray<{ height: number; trimmed?: boolean }> = [
  { height: 11 },
  { height: 22 },
  { height: 28 },
  { height: 17 },
  { height: 26 },
  { height: 14 },
  { height: 6, trimmed: true },
  { height: 5, trimmed: true },
  { height: 19 },
  { height: 30 },
  { height: 24 },
  { height: 16 },
  { height: 27 },
  { height: 21 },
  { height: 6, trimmed: true },
  { height: 18 },
  { height: 29 },
  { height: 23 },
  { height: 14 },
  { height: 20 },
  { height: 12 },
];

export default function EditModeHub() {
  return (
    <div className={styles.shell}>
      <header className={styles.top}>
        <div className={styles.brandGroup}>
          <Link href="/dashboard" className={styles.backLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            <span>Dashboard</span>
          </Link>
          <span className={styles.divider} aria-hidden="true" />
          <Link href="/edit" className={styles.brand} aria-label="RelatiV Edit">
            <BrandLogo onDark iconWidth={26} />
            <span className={styles.badge}>Edit</span>
          </Link>
        </div>
      </header>

      <main className={styles.main}>
        <div className={styles.header}>
          <h1 className={styles.title}>Choose what you want to create</h1>
          <p className={styles.subtitle}>
            Talking Head Edits and Faceless Videos run on separate workflows so
            each pipeline stays fast, clean, and focused.
          </p>
        </div>

        <section
          className={styles.grid}
          aria-label="RelatiV Edit video modes"
        >
          <Link
            href="/edit/talking-head"
            className={styles.card}
            data-mode="talking-head"
          >
            <div className={styles.visualBay} aria-hidden="true">
              <div className={styles.bayChrome}>
                <span className={styles.bayChannel}>
                  <span className={styles.recDot} />
                  <span>CAM A 9:16</span>
                </span>
                <span className={styles.bayMetaRight}>
                  <span>00:18:14</span>
                  <span className={styles.directionChips}>
                    <span className={styles.dirChipActive}>TH1</span>
                    <span className={styles.dirChip}>TH2</span>
                    <span className={styles.dirChip}>TH3</span>
                  </span>
                </span>
              </div>

              <div className={styles.thStage}>
                <div className={styles.viewfinder}>
                  <span className={styles.cropCornerTL} />
                  <span className={styles.cropCornerBR} />
                  <svg
                    viewBox="0 0 24 34"
                    fill="none"
                    className={styles.viewfinderSilhouette}
                  >
                    <circle
                      cx="12"
                      cy="11"
                      r="4.5"
                      stroke="currentColor"
                      strokeWidth="1.4"
                    />
                    <path
                      d="M4.5 29c.6-5.2 3.5-8 7.5-8s6.9 2.8 7.5 8"
                      stroke="currentColor"
                      strokeWidth="1.4"
                      strokeLinecap="round"
                    />
                  </svg>
                </div>

                <div className={styles.timelineRack}>
                  <svg
                    viewBox="0 0 210 34"
                    preserveAspectRatio="none"
                    className={styles.waveformSvg}
                  >
                    {WAVEFORM_BARS.map((bar, index) => {
                      const x = index * 10 + 2;
                      const y = (34 - bar.height) / 2;
                      return (
                        <rect
                          key={index}
                          x={x}
                          y={y}
                          width={6}
                          height={bar.height}
                          rx={2}
                          className={
                            bar.trimmed ? styles.waveTrimmed : styles.waveBar
                          }
                        />
                      );
                    })}
                  </svg>

                  <div className={styles.captionTrack}>
                    <span
                      className={styles.captionBlockActive}
                      style={{ width: "30%" }}
                    />
                    <span
                      className={styles.captionBlock}
                      style={{ width: "18%" }}
                    />
                    <span
                      className={styles.captionBlockActive}
                      style={{ width: "26%" }}
                    />
                    <span
                      className={styles.captionBlock}
                      style={{ width: "16%" }}
                    />
                  </div>

                  <span className={styles.playhead} />
                </div>
              </div>
            </div>

            <div className={styles.cardTop}>
              <span className={styles.iconBox}>
                <Video size={20} aria-hidden="true" />
              </span>
              <span className={styles.modeTag}>Camera footage</span>
            </div>

            <div className={styles.cardBody}>
              <h2 className={styles.cardTitle}>Talking Head Edits</h2>
              <p className={styles.cardDesc}>
                Upload a speaker recording. Get an instant pause-trimmed base
                cut, three personalized creative directions, and a publish-ready
                vertical reel.
              </p>
            </div>

            <ul className={styles.features}>
              <li>
                <Scissors size={14} aria-hidden="true" />
                <span>Local pause cleanup &amp; base cut</span>
              </li>
              <li>
                <Sparkles size={14} aria-hidden="true" />
                <span>Taste-ranked creative directions (TH1 / TH2 / TH3)</span>
              </li>
              <li>
                <Mic size={14} aria-hidden="true" />
                <span>Captions, pacing &amp; clean MP4 export</span>
              </li>
            </ul>

            <span className={styles.cta}>
              <span>Open Talking Head Edits</span>
              <ArrowRight
                size={16}
                aria-hidden="true"
                className={styles.ctaArrow}
              />
            </span>
          </Link>

          <Link
            href="/edit/faceless"
            className={styles.card}
            data-mode="faceless"
          >
            <div className={styles.visualBay} aria-hidden="true">
              <div className={styles.bayChrome}>
                <span className={styles.bayChannel}>
                  <span className={styles.seqDot} />
                  <span>SEQ 01</span>
                </span>
                <span className={styles.bayMetaRight}>
                  <span>03 SCENES / 00:42</span>
                </span>
              </div>

              <div className={styles.flStage}>
                <div className={styles.storyboardRow}>
                  <div className={styles.storyFrame}>
                    <span className={styles.frameNum}>01 HOOK</span>
                    <svg viewBox="0 0 84 24" fill="none" className={styles.frameArtSvg}>
                      <path
                        d="M4 20L22 9L38 15L58 5L80 18"
                        stroke="rgba(242,239,233,0.28)"
                        strokeWidth="1.4"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                      <circle cx="58" cy="5" r="2.2" fill="rgba(242,239,233,0.42)" />
                    </svg>
                  </div>

                  <div className={styles.storyFrameActive}>
                    <span className={styles.frameNum}>02 TURN</span>
                    <svg viewBox="0 0 84 24" fill="none" className={styles.frameArtSvg}>
                      <rect
                        x="10"
                        y="3"
                        width="44"
                        height="16"
                        rx="3"
                        stroke="#7c9bff"
                        strokeWidth="1.3"
                      />
                      <path
                        d="M58 11H74M70 7L74 11L70 15"
                        stroke="#b7c8ff"
                        strokeWidth="1.4"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    </svg>
                  </div>

                  <div className={styles.storyFrame}>
                    <span className={styles.frameNum}>03 PAYOFF</span>
                    <svg viewBox="0 0 84 24" fill="none" className={styles.frameArtSvg}>
                      <rect
                        x="6"
                        y="13"
                        width="72"
                        height="6"
                        rx="2"
                        fill="rgba(242,239,233,0.12)"
                      />
                      <rect
                        x="16"
                        y="5"
                        width="52"
                        height="4"
                        rx="2"
                        fill="rgba(242,239,233,0.26)"
                      />
                    </svg>
                  </div>
                </div>

                <div className={styles.audioRails}>
                  <div className={styles.audioRail}>
                    <span className={styles.railVo} style={{ width: "42%" }} />
                    <span className={styles.railVo} style={{ width: "36%" }} />
                    <span className={styles.railCue} style={{ width: "16%" }} />
                  </div>
                  <div className={styles.audioRail}>
                    <span className={styles.railSfx} style={{ width: "68%" }} />
                    <span className={styles.railSfx} style={{ width: "26%" }} />
                  </div>
                </div>
              </div>
            </div>

            <div className={styles.cardTop}>
              <span className={styles.iconBox}>
                <Clapperboard size={20} aria-hidden="true" />
              </span>
              <span className={styles.modeTag}>2D story engine</span>
            </div>

            <div className={styles.cardBody}>
              <h2 className={styles.cardTitle}>Faceless Videos</h2>
              <p className={styles.cardDesc}>
                Start from a one-line idea or script. Build a high-retention 2D
                story reel with consistent visuals, voiceover, sound design, and
                captions for Reels &amp; Shorts.
              </p>
            </div>

            <ul className={styles.features}>
              <li>
                <Sparkles size={14} aria-hidden="true" />
                <span>Viral story hooks &amp; series cliffhangers</span>
              </li>
              <li>
                <Layers size={14} aria-hidden="true" />
                <span>2D illustrated frames, overlays &amp; camera motion</span>
              </li>
              <li>
                <Mic size={14} aria-hidden="true" />
                <span>Narration, ambient score, SFX &amp; MP4 export</span>
              </li>
            </ul>

            <span className={styles.cta}>
              <span>Open Faceless Videos</span>
              <ArrowRight
                size={16}
                aria-hidden="true"
                className={styles.ctaArrow}
              />
            </span>
          </Link>
        </section>
      </main>
    </div>
  );
}
