"use client";

import { useRef, useState } from "react";
import {
  AlertTriangle,
  Film,
  Lock,
  RotateCcw,
  Upload,
  X,
} from "lucide-react";
import {
  isAcceptedVideoFile,
  type EditSceneSpec,
  type EditUploadState,
} from "@/lib/edit-studio";
import styles from "./edit-studio.module.css";

interface EditIntakePanelProps {
  uploadState: EditUploadState;
  scenes: EditSceneSpec[];
  currentFrame: number;
  onSelectFile: (file: File) => void;
  onLoadFixture: () => void;
  onCancel: () => void;
  onRetry: () => void;
  disabled: boolean;
  onSelectSceneFrame: (frame: number) => void;
}

export default function EditIntakePanel({
  uploadState,
  scenes,
  currentFrame,
  onSelectFile,
  onLoadFixture,
  onCancel,
  onRetry,
  disabled,
  onSelectSceneFrame,
}: EditIntakePanelProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const handleFile = (file: File | undefined | null) => {
    if (!file || disabled || isBusy) return;
    if (!isAcceptedVideoFile(file)) {
      setLocalError("Choose a video file (MP4, MOV, WebM, or MKV).");
      return;
    }
    setLocalError(null);
    onSelectFile(file);
  };

  const isBusy = uploadState.stage === "uploading" || uploadState.stage === "processing";

  return (
    <aside className={styles.intakeRail} aria-label="Recording upload and scenes">
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Recording</h2>
        <p className={styles.railHint}>
          Upload a talking-head video directly. Edit stays separate from Clips.
        </p>

        <input
          ref={inputRef}
          type="file"
          accept="video/*"
          className="sr-only"
          onChange={(event) => {
            handleFile(event.target.files?.[0]);
            event.target.value = "";
          }}
        />

        <div
          className={`${styles.dropZone} ${dragging ? styles.dropZoneDragging : ""}`}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            handleFile(event.dataTransfer.files?.[0]);
          }}
        >
          <Upload size={18} className={styles.cobaltIcon} aria-hidden="true" />
          <span className={styles.dropTitle}>
            {uploadState.fileName || "Drop MP4, MOV, or WebM"}
          </span>
          <button
            type="button"
            className={styles.primaryBtn}
            disabled={disabled || isBusy}
            onClick={() => inputRef.current?.click()}
          >
            Choose video file
          </button>
        </div>

        <button
          type="button"
          className={styles.secondaryBtn}
          disabled={disabled || isBusy}
          onClick={onLoadFixture}
        >
          <Film size={13} aria-hidden="true" />
          <span>Try 12s sample</span>
        </button>

        {/* Progress / Cancel / Retry / Degraded states */}
        <div className={styles.statusBox} role={uploadState.stage === "error" ? "alert" : "status"}>
          <div className={styles.statusTop}>
            <span className={styles.statusText}>{uploadState.stageLabel}</span>
            {uploadState.stage === "uploading" && (
              <span className={styles.tabular}>{uploadState.progress}%</span>
            )}
          </div>

          {isBusy && (
            <div className={styles.progressTrack}>
              <div
                className={styles.progressFill}
                style={{ width: `${Math.max(6, uploadState.progress)}%` }}
              />
            </div>
          )}

          {(localError || uploadState.errorMessage) && (
            <p className={styles.errorText}>{localError || uploadState.errorMessage}</p>
          )}

          {uploadState.stage === "degraded" && uploadState.degradedReason && (
            <div className={styles.degradedNotice}>
              <AlertTriangle size={13} aria-hidden="true" />
              <span>{uploadState.degradedReason}</span>
            </div>
          )}

          <div className={styles.statusActions}>
            {isBusy && (
              <button type="button" className={styles.ghostBtn} onClick={onCancel}>
                <X size={12} aria-hidden="true" />
                <span>Cancel</span>
              </button>
            )}
            {uploadState.file && (uploadState.stage === "cancelled" ||
              uploadState.stage === "error" ||
              uploadState.stage === "degraded") && (
              <button type="button" className={styles.ghostBtn} onClick={onRetry}>
                <RotateCcw size={12} aria-hidden="true" />
                <span>Retry</span>
              </button>
            )}
          </div>
        </div>
      </section>

      {/* Scene list */}
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Scenes</h2>
        <div className={styles.sceneList}>
          {scenes.map((scene) => {
            const active = currentFrame >= scene.frames[0] && currentFrame < scene.frames[1];
            return (
              <button
                key={scene.id}
                type="button"
                className={`${styles.sceneRow} ${active ? styles.sceneRowActive : ""}`}
                onClick={() => onSelectSceneFrame(scene.frames[0])}
              >
                <span className={styles.sceneRowName}>
                  <span>{scene.label || scene.id}</span>
                  {scene.locked && (
                    <Lock size={11} className={styles.mutedIcon} aria-label="Locked scene" />
                  )}
                </span>
                <span className={styles.sceneRowFrames}>
                  f{scene.frames[0]}–{scene.frames[1] - 1}
                </span>
              </button>
            );
          })}
        </div>
      </section>
    </aside>
  );
}
