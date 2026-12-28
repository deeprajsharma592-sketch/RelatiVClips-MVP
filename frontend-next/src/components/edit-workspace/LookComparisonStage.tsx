"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Columns2,
  Columns3,
  Eye,
  Lock,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  EDIT_LOOK_PRESETS,
  distinctLooks,
  followPlayhead,
  buildLookComparisonSet,
  visibleLooksForMode,
  type CompareViewMode,
  type EditLookId,
  type EditSceneSpec,
  type RelatiVEditProps,
  type StudioGuideOptions,
} from "@/lib/edit-studio";
import { resolveSceneAtFrame } from "@/lib/edit-studio/renderer/fixture-adapter";
import EditStudioPlayer, { type EditStudioPlayerHandle } from "./EditStudioPlayer";
import styles from "./edit-studio.module.css";

interface LookComparisonStageProps {
  baseProps: RelatiVEditProps;
  activeLook: EditLookId;
  onChangeLook: (look: EditLookId) => void;
  viewMode: CompareViewMode;
  onChangeViewMode: (mode: CompareViewMode) => void;
  lowMotion: boolean;
  sfxVolume?: number;
  sfxMuted?: boolean;
  brandAccent?: string;
  selectedGraphicId?: string | null;
  onSelectGraphic?: (id: string) => void;
  highlightedRange?: [number, number] | null;
  guides: StudioGuideOptions;
  onToggleGuide: (key: keyof StudioGuideOptions) => void;
  currentFrame: number;
  onFrameChange: (frame: number) => void;
}

function formatTimecode(frame: number, fps: number): string {
  const safeFps = Math.max(1, fps);
  const totalSec = Math.max(0, frame) / safeFps;
  const mins = Math.floor(totalSec / 60);
  const secs = Math.floor(totalSec % 60);
  const remFrames = Math.floor(Math.max(0, frame) % safeFps);
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}:${String(remFrames).padStart(2, "0")}`;
}

function findActiveWord(
  captions: RelatiVEditProps["doc"]["captions"],
  currentFrame: number,
  fps: number,
): { groupText: string; active: string | null } | null {
  const t = currentFrame / fps;
  for (const cap of captions || []) {
    if (t >= cap.t0 - 0.001 && t < cap.t1) {
      const words = cap.words || [];
      const hit = words.find((w) => t >= w.t0 - 0.01 && t <= w.t1 + 0.03);
      return { groupText: words.map((w) => w.w).join(" "), active: hit?.w || null };
    }
  }
  return null;
}

export default function LookComparisonStage({
  baseProps,
  activeLook,
  onChangeLook,
  viewMode: requestedMode,
  onChangeViewMode,
  lowMotion,
  sfxVolume = 1,
  sfxMuted = false,
  brandAccent,
  selectedGraphicId = null,
  onSelectGraphic,
  highlightedRange = null,
  guides,
  onToggleGuide,
  currentFrame,
  onFrameChange,
}: LookComparisonStageProps) {
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  const playerRefs = useRef<Partial<Record<EditLookId, EditStudioPlayerHandle | null>>>({});

  const fps = Math.max(1, Math.min(120, Math.round(baseProps.doc.fps || 30)));
  const frameCount = Math.max(1, Math.round((baseProps.doc.duration || 12) * fps));
  const scenes: EditSceneSpec[] = useMemo(
    () => baseProps.doc.scenes || [],
    [baseProps.doc.scenes],
  );
  const activeScene = useMemo(
    () => resolveSceneAtFrame(scenes, currentFrame),
    [scenes, currentFrame],
  );

  const choices = useMemo(() => distinctLooks(baseProps, activeLook), [baseProps, activeLook]);
  const viewMode = choices.length === 1 ? "single"
    : choices.length === 2 && requestedMode === "compare-3" ? "compare-2" : requestedMode;
  const visibleLooks = useMemo(
    () => choices.length === 2 && viewMode === "compare-2" ? choices : visibleLooksForMode(viewMode, activeLook),
    [viewMode, activeLook, choices],
  );

  const comparisonSet = useMemo(
    () =>
      buildLookComparisonSet(
        {
          ...baseProps,
          showGuides: guides,
          sfxVolume,
          sfxMuted,
          brandAccent,
          selectedGraphicId,
        },
        activeLook,
        muted,
        lowMotion,
      ),
    [baseProps, brandAccent, guides, activeLook, muted, lowMotion, selectedGraphicId, sfxMuted, sfxVolume],
  );

  const anchorTicks = useMemo(() => {
    const out: Array<{ id: string; label: string; frame: number }> = [];
    for (const graphic of baseProps.doc.graphics || []) {
      for (const anchor of graphic.anchors || []) {
        out.push({
          id: `${graphic.id}-${anchor.word_id}`,
          label: `${anchor.text} (f${anchor.frame})`,
          frame: anchor.frame,
        });
      }
    }
    return out.sort((a, b) => a.frame - b.frame);
  }, [baseProps.doc.graphics]);

  const activeWord = findActiveWord(baseProps.doc.captions, currentFrame, fps);

  const syncSeekAll = useCallback(
    (nextFrame: number) => {
      const clamped = Math.max(0, Math.min(frameCount - 1, Math.round(nextFrame)));
      onFrameChange(clamped);
      for (const lookId of visibleLooks) {
        playerRefs.current[lookId]?.seekFrame(clamped);
      }
    },
    [frameCount, onFrameChange, visibleLooks],
  );

  const syncPlayState = useCallback(
    (shouldPlay: boolean) => {
      setPlaying(shouldPlay);
      for (const lookId of visibleLooks) {
        const handle = playerRefs.current[lookId];
        if (!handle) continue;
        if (shouldPlay) handle.play();
        else handle.pause();
      }
    },
    [visibleLooks],
  );

  // Keep newly mounted comparison monitors locked to the master playhead.
  useEffect(() => {
    for (const lookId of visibleLooks) {
      const handle = playerRefs.current[lookId];
      if (!handle) continue;
      handle.seekFrame(currentFrame);
      if (playing) handle.play();
      else handle.pause();
    }
  }, [visibleLooks]); // eslint-disable-line react-hooks/exhaustive-deps

  const jumpScene = useCallback(
    (delta: -1 | 1) => {
      if (scenes.length === 0) return;
      const idx = scenes.findIndex((s) => s.id === activeScene?.id);
      const nextIdx =
        idx < 0
          ? 0
          : Math.max(0, Math.min(scenes.length - 1, idx + delta));
      syncSeekAll(scenes[nextIdx].frames[0]);
    },
    [activeScene?.id, scenes, syncSeekAll],
  );

  // Keyboard shortcuts (ignored while typing inside an input/textarea/select).
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === "button" || tag === "a" || tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;

      if (event.code === "Space") {
        event.preventDefault();
        syncPlayState(!playing);
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        syncSeekAll(currentFrame - (event.shiftKey ? 10 : 1));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        syncSeekAll(currentFrame + (event.shiftKey ? 10 : 1));
      } else if (event.key === "[") {
        event.preventDefault();
        jumpScene(-1);
      } else if (event.key === "]") {
        event.preventDefault();
        jumpScene(1);
      } else if (event.key.toLowerCase() === "c") {
        event.preventDefault();
        onChangeViewMode(viewMode === "single" ? "compare-2" : viewMode === "compare-2" && choices.length === 3 ? "compare-3" : "single");
      } else if (event.key.toLowerCase() === "m") {
        event.preventDefault();
        setMuted((prev) => !prev);
      } else if (event.key.toLowerCase() === "g") {
        event.preventDefault();
        onToggleGuide("safeZone");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [choices.length, currentFrame, jumpScene, onChangeViewMode, onToggleGuide, playing, syncPlayState, syncSeekAll, viewMode]);

  const audioLeaderLook = visibleLooks.includes(activeLook) ? activeLook : visibleLooks[0];
  const onLeaderFrame = useCallback((frame: number) => {
    followPlayhead(frame, audioLeaderLook, visibleLooks, playerRefs.current);
    onFrameChange(frame);
  }, [audioLeaderLook, visibleLooks, onFrameChange]);
  const maxWidthPx = viewMode === "compare-3" ? 210 : viewMode === "compare-2" ? 260 : 310;

  return (
    <section className={styles.stageCard} aria-label="Synchronized preview stage">
      {/* Stage toolbar */}
      <div className={styles.stageToolbar}>
        <div className={styles.stageMeta}>
          <span className={styles.timecode}>
            {formatTimecode(currentFrame, fps)}
          </span>
          <span className={styles.frameCounter}>
            Frame {currentFrame} / {frameCount - 1} · {fps} fps
          </span>
        </div>

        <div className={styles.stageModeGroup} role="group" aria-label="Comparison view mode">
          <button
            type="button"
            className={`${styles.modeBtn} ${viewMode === "single" ? styles.modeBtnActive : ""}`}
            onClick={() => onChangeViewMode("single")}
            aria-pressed={viewMode === "single"}
            title="Single monitor (C)"
          >
            <Square size={12} aria-hidden="true" />
            <span>Single</span>
          </button>
          <button
            type="button"
            className={`${styles.modeBtn} ${viewMode === "compare-2" ? styles.modeBtnActive : ""}`}
            disabled={choices.length < 2}
            onClick={() => onChangeViewMode("compare-2")}
            aria-pressed={viewMode === "compare-2"}
            title="Side-by-side comparison (C)"
          >
            <Columns2 size={12} aria-hidden="true" />
            <span>2-up</span>
          </button>
          <button
            type="button"
            className={`${styles.modeBtn} ${viewMode === "compare-3" ? styles.modeBtnActive : ""}`}
            disabled={choices.length < 3}
            onClick={() => onChangeViewMode("compare-3")}
            aria-pressed={viewMode === "compare-3"}
            title="All three Looks synchronized (C)"
          >
            <Columns3 size={12} aria-hidden="true" />
            <span>3-up</span>
          </button>
        </div>
      </div>

      {/* Synchronized monitor row */}
      <div
        className={`${styles.monitorGrid} ${
          viewMode === "compare-3"
            ? styles.monitorGrid3
            : viewMode === "compare-2"
              ? styles.monitorGrid2
              : styles.monitorGrid1
        }`}
      >
        {visibleLooks.map((lookId) => {
          const preset = EDIT_LOOK_PRESETS.find((item) => item.id === lookId);
          const isLeader = lookId === audioLeaderLook;
          const isActive = lookId === activeLook;
          return (
            <div
              key={lookId}
              className={`${styles.monitorSlot} ${isActive ? styles.monitorSlotActive : ""}`}
            >
              <button
                type="button"
                className={styles.monitorHeaderBtn}
                onClick={() => onChangeLook(lookId)}
                aria-pressed={isActive}
              >
                <span className={styles.monitorTitle}>{preset?.label || lookId}</span>
                <span className={styles.monitorAudioNote}>
                  {isLeader && !muted ? "Audio" : "Muted"}
                </span>
              </button>
              <EditStudioPlayer
                ref={(handle) => {
                  playerRefs.current[lookId] = handle;
                }}
                props={comparisonSet[lookId]}
                label={preset?.label || lookId}
                isAudioLeader={isLeader && !muted}
                maxWidthPx={maxWidthPx}
                onFrameChange={isLeader ? onLeaderFrame : undefined}
                onPlayingChange={isLeader ? setPlaying : undefined}
                onSelectGraphic={onSelectGraphic}
              />
            </div>
          );
        })}
      </div>

      {/* Active spoken words readout */}
      <div className={styles.transcriptBar} aria-live="polite">
        <span className={styles.transcriptScene}>
          {activeScene ? `${activeScene.label || activeScene.id}` : "Cut"}
        </span>
        <span className={styles.transcriptText}>
          {activeWord ? (
            activeWord.groupText.split(/\s+/).map((token, idx) => {
              const isHit =
                activeWord.active &&
                token.toLowerCase() === activeWord.active.toLowerCase();
              return (
                <span
                  key={`${token}-${idx}`}
                  className={isHit ? styles.transcriptWordActive : styles.transcriptWord}
                >
                  {token}{" "}
                </span>
              );
            })
          ) : (
            <span className={styles.transcriptSilence}>No spoken word on this frame</span>
          )}
        </span>
      </div>

      {/* Transport + Frame Scrubber */}
      <div className={styles.transportWrap}>
        <div className={styles.transportControls}>
          <button
            type="button"
            className={styles.iconControl}
            onClick={() => jumpScene(-1)}
            aria-label="Previous scene"
            title="Previous scene ([)"
          >
            <SkipBack size={14} />
          </button>
          <button
            type="button"
            className={styles.playControl}
            onClick={() => syncPlayState(!playing)}
            aria-label={playing ? "Pause preview" : "Play preview"}
            title="Play / pause (Space)"
          >
            {playing ? <Pause size={15} /> : <Play size={15} />}
          </button>
          <button
            type="button"
            className={styles.iconControl}
            onClick={() => jumpScene(1)}
            aria-label="Next scene"
            title="Next scene (])"
          >
            <SkipForward size={14} />
          </button>
          <button
            type="button"
            className={styles.iconControl}
            onClick={() => setMuted((prev) => !prev)}
            aria-label={muted ? "Unmute active Look" : "Mute audio"}
            aria-pressed={!muted}
            title="Mute / unmute (M)"
          >
            {muted ? <VolumeX size={14} /> : <Volume2 size={14} />}
          </button>
          <button
            type="button"
            className={`${styles.iconControl} ${guides.safeZone ? styles.iconControlActive : ""}`}
            onClick={() => onToggleGuide("safeZone")}
            aria-label="Toggle safe zone guides"
            aria-pressed={Boolean(guides.safeZone)}
            title="Toggle 6% / 22% platform safe zone (G)"
          >
            <Eye size={14} />
          </button>
        </div>

        {/* Interactive scene & reveal-anchor timeline bar */}
        <div className={styles.scrubberArea}>
          <div className={styles.sceneTrack} aria-label="Scene segments">
            {highlightedRange && (
              <div
                className={styles.trackHighlight}
                style={{
                  left: `${(highlightedRange[0] / frameCount) * 100}%`,
                  width: `${((highlightedRange[1] - highlightedRange[0]) / frameCount) * 100}%`,
                }}
                aria-hidden="true"
              />
            )}
            {scenes.map((scene) => {
              const leftPct = (scene.frames[0] / frameCount) * 100;
              const widthPct = ((scene.frames[1] - scene.frames[0]) / frameCount) * 100;
              const selected = activeScene?.id === scene.id;
              return (
                <button
                  key={scene.id}
                  type="button"
                  onClick={() => syncSeekAll(scene.frames[0])}
                  className={`${styles.sceneSegment} ${selected ? styles.sceneSegmentActive : ""}`}
                  style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                  title={`${scene.label || scene.id}: frames ${scene.frames[0]}–${scene.frames[1] - 1}${scene.locked ? " (locked)" : ""}`}
                >
                  <span className={styles.sceneSegLabel}>{scene.label || scene.id}</span>
                  {scene.locked && <Lock size={10} aria-hidden="true" />}
                </button>
              );
            })}
          </div>

          <div className={styles.anchorTrack} aria-hidden="true">
            {anchorTicks.map((tick) => (
              <span
                key={tick.id}
                className={styles.anchorTick}
                style={{ left: `${(tick.frame / Math.max(1, frameCount - 1)) * 100}%` }}
                title={tick.label}
              />
            ))}
          </div>

          <input
            type="range"
            min={0}
            max={Math.max(0, frameCount - 1)}
            step={1}
            value={Math.min(currentFrame, Math.max(0, frameCount - 1))}
            onChange={(event) => syncSeekAll(Number(event.target.value))}
            aria-label="Timeline frame scrubber"
            className={styles.rangeSlider}
          />
        </div>
      </div>

      <p className={styles.shortcutHint}>
        Shortcuts: Space play · Left/Right ±1 frame · Shift+Arrow ±10 · [ ] scene · C compare · M audio · G safe zone
      </p>
    </section>
  );
}
