"use client";

import { useState } from "react";
import {
  AlertCircle,
  Bookmark,
  CheckCircle2,
  Layers,
  ShieldCheck,
  Trash2,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  BRAND_ACCENT_OPTIONS,
  EDIT_LOOK_PRESETS,
  distinctLooks,
  isValidHexAccent,
  type EditLookId,
  type FallbackRecord,
  type MotionDensityLevel,
  type RelatiVEditProps,
  type SavedLookSnapshot,
  type StudioGuideOptions,
} from "@/lib/edit-studio";
import { resolveSceneAtFrame } from "@/lib/edit-studio/renderer/fixture-adapter";
import styles from "./edit-studio.module.css";

interface LookSelectorRailProps {
  props: RelatiVEditProps;
  activeLook: EditLookId;
  onChangeLook: (look: EditLookId) => void;
  density: MotionDensityLevel;
  onChangeDensity: (density: MotionDensityLevel) => void;
  brandAccent: string;
  onChangeBrandAccent: (hex: string) => void;
  sfxVolume: number;
  onChangeSfxVolume: (vol: number) => void;
  sfxMuted: boolean;
  onToggleSfxMuted: () => void;
  lowMotion: boolean;
  onChangeLowMotion: (next: boolean) => void;
  savedLooks: SavedLookSnapshot[];
  onSaveLook: (name: string) => void;
  onApplySavedLook: (snapshot: SavedLookSnapshot) => void;
  onDeleteSavedLook: (id: string) => void;
  guides: StudioGuideOptions;
  onToggleGuide: (key: keyof StudioGuideOptions) => void;
  currentFrame: number;
  fallbacks: FallbackRecord[];
  onExportSidecar?: () => void;
}

export default function LookSelectorRail({
  props,
  activeLook,
  onChangeLook,
  density,
  onChangeDensity,
  brandAccent,
  onChangeBrandAccent,
  sfxVolume,
  onChangeSfxVolume,
  sfxMuted,
  onToggleSfxMuted,
  lowMotion,
  onChangeLowMotion,
  savedLooks,
  onSaveLook,
  onApplySavedLook,
  onDeleteSavedLook,
  guides,
  onToggleGuide,
  currentFrame,
  fallbacks,
  onExportSidecar,
}: LookSelectorRailProps) {
  const choices = distinctLooks(props, activeLook);
  const [lookName, setLookName] = useState("");
  const [hexDraft, setHexDraft] = useState(brandAccent);
  const fps = Math.max(1, props.doc.fps || 30);
  const activeScene = resolveSceneAtFrame(props.doc.scenes || [], currentFrame);
  const currentT = currentFrame / fps;

  const activeGraphics = (props.doc.graphics || []).filter(
    (g) => g.enabled !== false && currentT >= g.t0 - 1e-4 && currentT < g.t1 - 1e-4,
  );

  const hasAcceptedMatte = (props.doc.matte_ranges || []).some(
    (m) => m.enabled && m.qc?.accepted === true,
  );

  return (
    <aside className={styles.inspectorRail} aria-label="Look and scene inspector">
      {/* Collapsed 3-Look radiogroup */}
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Look</h2>
        <p className={styles.railHint}>
          Switches instantly on identical words without re-uploading.
        </p>
        <div
          role="radiogroup"
          aria-label="Edit Look preset"
          className={styles.lookList}
        >
          {EDIT_LOOK_PRESETS.filter(p => choices.includes(p.id)).map((preset) => {
            const selected = preset.id === activeLook;
            return (
              <button
                key={preset.id}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => onChangeLook(preset.id)}
                className={`${styles.lookOption} ${selected ? styles.lookOptionActive : ""}`}
              >
                <div className={styles.lookOptionTop}>
                  <span className={styles.lookName}>{preset.label}</span>
                  {selected && (
                    <CheckCircle2 size={14} className={styles.cobaltIcon} aria-hidden="true" />
                  )}
                </div>
                <span className={styles.lookSummary}>{preset.summary}</span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Active Scene & Graphic Readout */}
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Active scene</h2>
        <div className={styles.kvList}>
          <div className={styles.kvRow}>
            <span>Scene</span>
            <strong>{activeScene?.label || activeScene?.id || "A-roll"}</strong>
          </div>
          <div className={styles.kvRow}>
            <span>Frames</span>
            <strong className={styles.tabular}>
              {activeScene ? `${activeScene.frames[0]}–${activeScene.frames[1] - 1}` : "—"}
            </strong>
          </div>
          <div className={styles.kvRow}>
            <span>Matte gate</span>
            <strong className={hasAcceptedMatte ? styles.okText : styles.mutedStrong}>
              <ShieldCheck size={12} aria-hidden="true" />
              {hasAcceptedMatte ? "Verified matte" : "Overlay only"}
            </strong>
          </div>
          <div className={styles.kvRow}>
            <span>Safe zone</span>
            <strong className={styles.tabular}>6% / 6% / 22%</strong>
          </div>
        </div>

        {activeGraphics.length > 0 && activeLook === "illustrated" ? (
          <div className={styles.graphicChips}>
            {activeGraphics.map((graphic) => (
              <div key={graphic.id} className={styles.graphicChip}>
                <div className={styles.graphicChipHead}>
                  <Layers size={12} className={styles.cobaltIcon} aria-hidden="true" />
                  <span>{graphic.spec_id}</span>
                  <span className={styles.kindTag}>{graphic.kind}</span>
                </div>
                {graphic.anchors && graphic.anchors.length > 0 && (
                  <div className={styles.anchorList}>
                    {graphic.anchors.map((a) => (
                      <span
                        key={a.word_id}
                        className={`${styles.anchorBadge} ${
                          currentFrame >= a.frame ? styles.anchorBadgeDone : ""
                        }`}
                      >
                        {a.text} · f{a.frame}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p className={styles.emptyNote}>
            {activeLook === "illustrated"
              ? "Speaker holds cleanly on this scene."
              : `${activeLook === "original" ? "Original" : "Quiet"} Look suppresses graphic overlays.`}
          </p>
        )}
      </section>

      {/* Fallbacks */}
      {fallbacks.length > 0 && (
        <section className={styles.fallbackCard} role="status">
          <div className={styles.fallbackHead}>
            <AlertCircle size={14} aria-hidden="true" />
            <span>Fallback active</span>
          </div>
          <ul className={styles.fallbackList}>
            {fallbacks.map((fb) => (
              <li key={`${fb.id}-${fb.frames[0]}`}>
                <strong>{fb.id}</strong> (f{fb.frames[0]}–{fb.frames[1] - 1}): returned to speaker ({fb.reason.replaceAll("_", " ")}).
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Creative Controls: Density, Brand Accent, Independent SFX Mix */}
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Creative controls</h2>

        <div className={styles.controlGroup}>
          <span className={styles.controlLabel}>Motion density</span>
          <div className={styles.segmentedRow} role="radiogroup" aria-label="Motion density">
            {(["minimal", "balanced", "illustrated"] as MotionDensityLevel[]).map((level) => (
              <button
                key={level}
                type="button"
                role="radio"
                aria-checked={density === level}
                onClick={() => onChangeDensity(level)}
                className={`${styles.segBtn} ${density === level ? styles.segBtnActive : ""}`}
              >
                {level === "minimal" ? "Quiet" : level === "balanced" ? "Balanced" : "Rich"}
              </button>
            ))}
          </div>
          <small className={styles.microHint}>
            Drops lowest-priority decorative graphics first while keeping locks and timing intact.
          </small>
        </div>

        <div className={styles.controlGroup}>
          <span className={styles.controlLabel}>Brand accent</span>
          <div className={styles.swatchRow}>
            {BRAND_ACCENT_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                aria-label={opt.label}
                aria-pressed={brandAccent.toUpperCase() === opt.hex.toUpperCase()}
                onClick={() => {
                  onChangeBrandAccent(opt.hex);
                  setHexDraft(opt.hex);
                }}
                className={`${styles.swatchBtn} ${
                  brandAccent.toUpperCase() === opt.hex.toUpperCase() ? styles.swatchBtnActive : ""
                }`}
                style={{ background: opt.hex }}
                title={opt.label}
              />
            ))}
            <input
              type="text"
              aria-label="Custom brand accent hex"
              className={styles.hexInput}
              value={hexDraft}
              onChange={(event) => {
                const raw = event.target.value;
                setHexDraft(raw);
                if (isValidHexAccent(raw)) {
                  onChangeBrandAccent(raw.trim().toUpperCase());
                }
              }}
              placeholder="#2546D8"
            />
          </div>
        </div>

        <div className={styles.controlGroup}>
          <div className={styles.sliderHead}>
            <span className={styles.controlLabel}>Effects volume (SFX)</span>
            <button
              type="button"
              className={styles.ghostBtn}
              onClick={onToggleSfxMuted}
              aria-pressed={sfxMuted}
              aria-label={sfxMuted ? "Unmute sound effects" : "Mute sound effects"}
            >
              {sfxMuted ? <VolumeX size={11} aria-hidden="true" /> : <Volume2 size={11} aria-hidden="true" />}
              {sfxMuted ? "Muted" : `${Math.round(sfxVolume * 100)}%`}
            </button>
          </div>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            aria-label="Sound effects volume"
            className={styles.rangeSlider}
            disabled={sfxMuted}
            value={Math.round(sfxVolume * 100)}
            onChange={(event) => onChangeSfxVolume(Number(event.target.value) / 100)}
          />
          <small className={styles.microHint}>
            Independent of voice audio mute.
          </small>
        </div>

        <div className={styles.controlGroup}>
          <span className={styles.controlLabel}>Saved Looks</span>
          <div className={styles.saveLookRow}>
            <input
              type="text"
              aria-label="Name for saved Look"
              className={styles.textInput}
              value={lookName}
              onChange={(event) => setLookName(event.target.value)}
              placeholder="Preset name"
            />
            <button
              type="button"
              className={styles.secondaryBtn}
              onClick={() => {
                onSaveLook(lookName.trim() || `${activeLook} preset`);
                setLookName("");
              }}
            >
              <Bookmark size={12} aria-hidden="true" />
              Save
            </button>
          </div>
          {savedLooks.length > 0 && (
            <div className={styles.savedLookList}>
              {savedLooks.map((item) => (
                <div key={item.id} className={styles.savedLookItem}>
                  <button
                    type="button"
                    className={styles.savedLookApply}
                    onClick={() => {
                      onApplySavedLook(item);
                      setHexDraft(item.brandAccent);
                    }}
                  >
                    <span className={styles.swatchDot} style={{ background: item.brandAccent }} aria-hidden="true" />
                    <span>{item.name}</span>
                  </button>
                  <button
                    type="button"
                    className={styles.trashBtn}
                    aria-label={`Delete saved Look ${item.name}`}
                    onClick={() => onDeleteSavedLook(item.id)}
                  >
                    <Trash2 size={11} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Export motion & QA guide controls */}
      <section className={styles.railCard}>
        <h2 className={styles.railHeading}>Playback &amp; export</h2>

        <label className={styles.checkRow}>
          <input
            type="checkbox"
            checked={lowMotion}
            onChange={(event) => onChangeLowMotion(event.target.checked)}
          />
          <span>
            <strong>Low-motion export</strong>
            <small>Fades instead of slides in the rendered MP4 (separate from UI reduced motion).</small>
          </span>
        </label>

        <label className={styles.checkRow}>
          <input
            type="checkbox"
            checked={Boolean(guides.safeZone)}
            onChange={() => onToggleGuide("safeZone")}
          />
          <span>
            <strong>Show platform safe zone</strong>
            <small>Preview-only 6% top/sides, 22% bottom UI overlay.</small>
          </span>
        </label>

        <label className={styles.checkRow}>
          <input
            type="checkbox"
            checked={Boolean(guides.mouthBox)}
            onChange={() => onToggleGuide("mouthBox")}
          />
          <span>
            <strong>Show face &amp; mouth boxes</strong>
            <small>Preview-only collision check overlay.</small>
          </span>
        </label>

        {onExportSidecar && (
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={onExportSidecar}
          >
            Inspect measurement sidecar JSON
          </button>
        )}
      </section>
    </aside>
  );
}
