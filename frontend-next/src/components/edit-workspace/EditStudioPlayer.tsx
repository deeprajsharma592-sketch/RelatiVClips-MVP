"use client";

import React, {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
} from "react";
import { Player, type CallbackListener, type PlayerRef } from "@remotion/player";
import { RelatiVEditComposition } from "@/lib/edit-studio/renderer/RelatiVEditComposition";
import type { RelatiVEditProps } from "@/lib/edit-studio/renderer/types";

export interface EditStudioPlayerHandle {
  seekFrame: (frame: number) => void;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  getFrame: () => number;
  isPlaying: () => boolean;
}

export interface EditStudioPlayerProps {
  props: RelatiVEditProps;
  label?: string;
  isAudioLeader?: boolean;
  onFrameChange?: (frame: number) => void;
  onPlayingChange?: (playing: boolean) => void;
  onSelectGraphic?: (id: string) => void;
  maxWidthPx?: number;
  className?: string;
}

const EditStudioPlayer = forwardRef<EditStudioPlayerHandle, EditStudioPlayerProps>(
  function EditStudioPlayer(
    {
      props,
      label,
      isAudioLeader = false,
      onFrameChange,
      onPlayingChange,
      onSelectGraphic,
      maxWidthPx = 320,
      className = "",
    },
    ref,
  ) {
    const playerRef = useRef<PlayerRef>(null);

    const fps = Math.max(1, Math.min(120, Math.round(props.doc.fps || 30)));
    const width = Math.max(2, Math.round(props.doc.size?.[0] || 1080));
    const height = Math.max(2, Math.round(props.doc.size?.[1] || 1920));
    const durationInFrames = Math.max(1, Math.round((props.doc.duration || 12) * fps));

    // Strict single-audio-track enforcement inside the monitor itself.
    const effectiveMuted = !isAudioLeader || Boolean(props.muted);

    const inputProps = useMemo<RelatiVEditProps>(
      () => ({
        ...props,
        muted: effectiveMuted,
        ...(onSelectGraphic ? { onSelectGraphic } : {}),
      }),
      [effectiveMuted, onSelectGraphic, props],
    );

    useEffect(() => {
      const player = playerRef.current;
      if (!player) return;
      if (effectiveMuted) player.mute();
      else player.unmute();
    }, [effectiveMuted]);

    useEffect(() => {
      const player = playerRef.current;
      if (!player || !onFrameChange) return;
      const handleFrame: CallbackListener<"frameupdate"> = (event) => {
        onFrameChange(event.detail.frame);
      };
      player.addEventListener("frameupdate", handleFrame);
      return () => {
        player.removeEventListener("frameupdate", handleFrame);
      };
    }, [onFrameChange]);

    useEffect(() => {
      const player = playerRef.current;
      if (!player || !onPlayingChange) return;
      const onPlay = () => onPlayingChange(true);
      const onPause = () => onPlayingChange(false);
      player.addEventListener("play", onPlay);
      player.addEventListener("pause", onPause);
      return () => {
        player.removeEventListener("play", onPlay);
        player.removeEventListener("pause", onPause);
      };
    }, [onPlayingChange]);

    useImperativeHandle(
      ref,
      () => ({
        seekFrame: (frame: number) => {
          const clamped = Math.max(0, Math.min(durationInFrames - 1, Math.round(frame)));
          playerRef.current?.seekTo(clamped);
        },
        play: () => {
          playerRef.current?.play();
        },
        pause: () => {
          playerRef.current?.pause();
        },
        toggle: () => {
          playerRef.current?.toggle();
        },
        getFrame: () => playerRef.current?.getCurrentFrame() ?? 0,
        isPlaying: () => playerRef.current?.isPlaying() ?? false,
      }),
      [durationInFrames],
    );

    const aspect = `${width} / ${height}`;

    return (
      <div
        className={className}
        style={{
          width: `min(100%, ${maxWidthPx}px)`,
          aspectRatio: aspect,
          position: "relative",
          overflow: "hidden",
          borderRadius: 10,
          background: "#0F1116",
          border: "1px solid rgba(20, 21, 25, 0.22)",
          boxShadow: "0 14px 34px rgba(20, 21, 25, 0.14)",
        }}
        data-testid={`studio-monitor-${props.doc.look?.id || "default"}`}
        data-audio-leader={isAudioLeader && !effectiveMuted ? "true" : "false"}
        aria-label={label ? `${label} preview monitor` : "Edit preview monitor"}
      >
        <Player
          ref={playerRef}
          component={RelatiVEditComposition}
          inputProps={inputProps}
          durationInFrames={durationInFrames}
          compositionWidth={width}
          compositionHeight={height}
          fps={fps}
          loop
          initiallyMuted={effectiveMuted}
          controls={false}
          clickToPlay={false}
          spaceKeyToPlayOrPause={false}
          numberOfSharedAudioTags={4}
          style={{ width: "100%", height: "100%" }}
          errorFallback={({ error }) => (
            <div
              role="alert"
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                height: "100%",
                padding: 16,
                textAlign: "center",
                fontSize: 12,
                color: "#FAF8F3",
                background: "#0F1116",
              }}
            >
              Preview unavailable: {error.message}
            </div>
          )}
        />
      </div>
    );
  },
);

EditStudioPlayer.displayName = "EditStudioPlayer";
export default EditStudioPlayer;
