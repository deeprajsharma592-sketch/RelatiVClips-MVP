"use client";

/**
 * One decoder, one source at a time.
 *
 * Playback asks for a short-lived direct-origin ticket so MP4 bytes do not
 * transit the Vercel proxy. A proxied path is used only after the media element
 * itself reports a playback error, preserving the current position. Ticket
 * failures never silently start a second stream.
 */

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { CircleAlert, Download, RefreshCw } from "lucide-react";
import { apiPath } from "@/lib/apiBase";
import {
  ClipStudioError,
  requestDownloadTicket,
} from "@/lib/clip-studio-api";
import { getDirectMediaUrl } from "@/lib/directMedia";
import type { StudioClip } from "@/hooks/useStudioProject";
import styles from "./clip-studio.module.css";

export interface StudioPreviewHandle {
  play: () => Promise<void>;
  pause: () => void;
  toggle: () => Promise<void>;
  seek: (outputSeconds: number) => void;
}

export interface ClipDownloadState {
  clipId: string | null;
  status: "idle" | "preparing" | "started" | "error";
  message: string | null;
}

const IDLE_DOWNLOAD: ClipDownloadState = { clipId: null, status: "idle", message: null };

function downloadErrorMessage(reason: unknown): string {
  if (reason instanceof ClipStudioError) {
    if (reason.status === 401) return "Your session expired. Sign in again to download this clip.";
    if (reason.status === 403) return "This account doesn't have access to that download.";
    if (reason.status === 404) return "That clip is no longer available to download.";
    if (reason.status === 409) return "A download is already being prepared. Wait for it to finish.";
    if (reason.status === 429) return "Too many download requests. Wait a moment and try again.";
    return reason.message || "Could not prepare the download.";
  }
  return reason instanceof Error ? reason.message : "Could not prepare the download.";
}

export const describeDownloadError = downloadErrorMessage;

export async function startClipDownload(clipId: string): Promise<void> {
  // The signed URL is held only for the duration of the click. It is never
  // written to component state, storage or the review selection.
  const ticket = await requestDownloadTicket(clipId);
  const anchor = document.createElement("a");
  anchor.href = ticket.url;
  const safeName = clipId.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || "relativ-clip";
  anchor.download = `${safeName}.mp4`;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

export function useClipDownload(onStarted?: (clipId: string) => void) {
  const [state, setState] = useState<ClipDownloadState>(IDLE_DOWNLOAD);

  const download = useCallback(
    async (clipId: string) => {
      setState({ clipId, status: "preparing", message: null });
      try {
        await startClipDownload(clipId);
        setState({ clipId, status: "started", message: "Download started with a fresh signed link." });
        onStarted?.(clipId);
      } catch (reason) {
        setState({ clipId, status: "error", message: downloadErrorMessage(reason) });
      }
    },
    [onStarted],
  );

  const reset = useCallback(() => setState(IDLE_DOWNLOAD), []);

  return { state, download, reset };
}

interface StudioPreviewProps {
  clip: StudioClip | null;
  ready: boolean;
  safeZones: boolean;
  onPlayingChange: (playing: boolean) => void;
  onTimeChange: (outputSeconds: number, duration: number) => void;
  onDownload: () => void;
  downloading: boolean;
  downloadMessage: string | null;
  downloadFailed: boolean;
}

type SourceState = "idle" | "loading" | "ready" | "error";

interface SourceSnapshot {
  clipId: string | null;
  src: string | null;
  state: SourceState;
  error: string | null;
  usedFallback: boolean;
}

const EMPTY_SOURCE: SourceSnapshot = {
  clipId: null,
  src: null,
  state: "idle",
  error: null,
  usedFallback: false,
};

const StudioPreview = forwardRef<StudioPreviewHandle, StudioPreviewProps>(
  function StudioPreview(
    {
      clip,
      ready,
      safeZones,
      onPlayingChange,
      onTimeChange,
      onDownload,
      downloading,
      downloadMessage,
      downloadFailed,
    },
    ref,
  ) {
    const videoRef = useRef<HTMLVideoElement>(null);
    const requestRef = useRef(0);
    const pendingTimeRef = useRef(0);
    const [source, setSource] = useState<SourceSnapshot>(EMPTY_SOURCE);
    const [retryToken, setRetryToken] = useState(0);

    const clipId = clip?.clipId ?? null;
    const snapshot: SourceSnapshot =
      source.clipId === clipId
        ? source
        : {
            clipId,
            src: null,
            state: clipId && ready ? "loading" : "idle",
            error: null,
            usedFallback: false,
          };

    useEffect(() => {
      const video = videoRef.current;
      if (video) {
        video.pause();
        if (video.getAttribute("src")) {
          video.removeAttribute("src");
          video.load();
        }
      }
      pendingTimeRef.current = 0;
      requestRef.current += 1;

      if (!clipId || !ready) return;

      const generation = requestRef.current;
      let active = true;

      void getDirectMediaUrl(clipId, false)
        .then((url) => {
          if (!active || generation !== requestRef.current) return;
          setSource({
            clipId,
            src: url,
            state: "ready",
            error: null,
            usedFallback: false,
          });
        })
        .catch((reason: unknown) => {
          if (!active || generation !== requestRef.current) return;
          setSource({
            clipId,
            src: null,
            state: "error",
            error:
              reason instanceof Error
                ? reason.message
                : "Could not open the secure preview.",
            usedFallback: false,
          });
        });

      return () => {
        active = false;
        requestRef.current += 1;
      };
    }, [clipId, ready, retryToken]);

    const pauseAndSeek = useCallback((seconds: number) => {
      const video = videoRef.current;
      if (!video) return;
      if (!video.currentSrc && !video.getAttribute("src")) return;
      const limit = Number.isFinite(video.duration) && video.duration > 0
        ? video.duration
        : clip?.duration ?? 0;
      video.currentTime = Math.min(Math.max(0, seconds), Math.max(0, limit));
    }, [clip?.duration]);

    useImperativeHandle(
      ref,
      () => ({
        play: async () => {
          const video = videoRef.current;
          if (!video || !snapshot.src) return;
          try {
            await video.play();
          } catch {
            // Autoplay restrictions and a failed source are reported by the
            // media element events; keep the transport state unchanged.
          }
        },
        pause: () => videoRef.current?.pause(),
        toggle: async () => {
          const video = videoRef.current;
          if (!video || !snapshot.src) return;
          if (video.paused) {
            try {
              await video.play();
            } catch {
              // See play() above.
            }
          } else {
            video.pause();
          }
        },
        seek: pauseAndSeek,
      }),
      [snapshot.src, pauseAndSeek],
    );

    const handleLoadedMetadata = () => {
      const video = videoRef.current;
      if (!video) return;
      const duration =
        Number.isFinite(video.duration) && video.duration > 0
          ? video.duration
          : clip?.duration ?? 0;
      const pending = pendingTimeRef.current;
      if (pending > 0 && pending < duration) video.currentTime = pending;
      pendingTimeRef.current = 0;
      onTimeChange(video.currentTime || 0, duration);
    };

    const handlePlaybackError = () => {
      const video = videoRef.current;
      if (!video || !clip || !ready || !snapshot.src) return;
      onPlayingChange(false);

      if (!snapshot.usedFallback) {
        // Explicit playback error: try the authenticated same-origin proxy
        // exactly once, keeping the position the viewer had reached.
        pendingTimeRef.current = video.currentTime || 0;
        setSource({
          clipId: clip.clipId,
          src: apiPath(`/download/${encodeURIComponent(clip.clipId)}?download=0`),
          state: "ready",
          error: null,
          usedFallback: true,
        });
        return;
      }

      setSource({
        clipId: clip.clipId,
        src: null,
        state: "error",
        error: "The secure preview link expired. Request a fresh link to continue.",
        usedFallback: true,
      });
    };

    const poster = clip?.thumbnailUrl ?? undefined;
    const showVideo = Boolean(snapshot.src);

    return (
      <div className={styles.previewWrap}>
        <div className={styles.screenFrame}>
          <video
            ref={videoRef}
            className={`${styles.video} ${showVideo ? styles.videoVisible : ""}`}
            src={snapshot.src ?? undefined}
            poster={poster}
            playsInline
            preload="metadata"
            controls
            aria-label={clip ? `Preview: ${clip.viralTitle || clip.caption || "selected clip"}` : "Clip preview"}
            onLoadedMetadata={handleLoadedMetadata}
            onTimeUpdate={(event) => {
              const video = event.currentTarget;
              onTimeChange(video.currentTime || 0, video.duration || clip?.duration || 0);
            }}
            onPlay={() => onPlayingChange(true)}
            onPause={() => onPlayingChange(false)}
            onEnded={() => onPlayingChange(false)}
            onError={handlePlaybackError}
          />

          {snapshot.state === "loading" && (
            <div className={styles.previewOverlay} role="status">
              <span className={styles.spinner} aria-hidden="true" />
              <span>Preparing secure preview…</span>
            </div>
          )}

          {snapshot.state === "error" && (
            <div className={styles.previewOverlay} role="alert">
              <CircleAlert size={20} aria-hidden="true" />
              <p>{snapshot.error}</p>
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={() => {
                  onPlayingChange(false);
                  setSource({
                    clipId,
                    src: null,
                    state: "loading",
                    error: null,
                    usedFallback: false,
                  });
                  setRetryToken((value) => value + 1);
                }}
              >
                <RefreshCw size={15} aria-hidden="true" />
                Request a fresh link
              </button>
            </div>
          )}

          {safeZones && <span className={styles.safeZones} aria-hidden="true" />}
        </div>

        {ready && (
          <div className={styles.previewFooter}>
            <button
              type="button"
              className={styles.secondaryButton}
              onClick={onDownload}
              disabled={downloading}
              aria-label={clip ? `Download ${clip.viralTitle || "clip"}` : "Download clip"}
            >
              {downloading ? (
                <span className={styles.spinner} aria-hidden="true" />
              ) : (
                <Download size={15} aria-hidden="true" />
              )}
              {downloading ? "Preparing…" : "Download clip"}
            </button>
            {downloadMessage && (
              <p
                className={downloadFailed ? styles.errorText : styles.mutedText}
                role={downloadFailed ? "alert" : "status"}
              >
                {downloadMessage}
              </p>
            )}
          </div>
        )}
      </div>
    );
  },
);

export default StudioPreview;
