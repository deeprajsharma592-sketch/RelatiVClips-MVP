"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ChevronDown,
  Clock,
  Film,
  Folder,
  Layers,
  Link2,
  Loader2,
  Mic,
  MicOff,
  Plus,
  Sparkles,
  Upload,
  Wand2,
  X,
} from "lucide-react";
import { useSpeechToText } from "@/hooks/useSpeechToText";
import { BASE_CREDITS_PER_CLIP, POLISH_CREDITS_PER_CLIP } from "@/lib/creator-pricing";
import {
  MAX_BRIEF_CHARS,
  MAX_BROLL_CLIPS,
  isScenePhoto,
  photoKeywords,
  effortLabel,
  isHttpsUrl,
  isYouTubeUrl,
  tierLabel,
  type EditAccess,
  type EditEffort,
  type EditTier,
} from "@/lib/edit-brief";
import type { StoredProject } from "@/lib/projectStorage";
import type { FormatBlueprint } from "@/types";
import styles from "./edit-workspace.module.css";

export interface SourceAttachment {
  kind: "file" | "youtube";
  label: string;
  file?: File;
  url?: string;
}

export interface ReferenceAttachment {
  label: string;
  url?: string | null;
  file?: File | null;
  blueprint?: FormatBlueprint | null;
}

export interface BrollAttachment {
  id: string;
  label: string;
  file?: File;
  assetId?: string;
  mode: "fullscreen" | "pip";
  t0?: number;
  t1?: number;
}

interface EditComposerProps {
  loq?: {studio?:boolean; controls:React.ReactNode; placeholder:string; hint:string; ready:boolean};
  access: EditAccess;
  projects: StoredProject[];
  selectedProjectId: string | null;
  onSelectProject: (projectId: string | null) => void;
  prompt: string;
  onChangePrompt: React.Dispatch<React.SetStateAction<string>>;
  tier: EditTier;
  onChangeTier: (tier: EditTier) => void;
  effort: EditEffort;
  onChangeEffort: (effort: EditEffort) => void;
  source: SourceAttachment | null;
  onChangeSource: (source: SourceAttachment | null) => void;
  scenePhotos?: boolean;
  broll?: BrollAttachment[];
  onChangeBroll?: (items: BrollAttachment[]) => void;
  reference: ReferenceAttachment | null;
  onChangeReference: (reference: ReferenceAttachment | null) => void;
  analyzingReference?: boolean;
  onAnalyzeReference?: () => Promise<void> | void;
  submitting: boolean;
  uploadProgress: number | null;
  statusMessage: string | null;
  errorMessage: string | null;
  onSubmit: () => Promise<void> | void;
  textareaRef?: React.RefObject<HTMLTextAreaElement | null>;
}

const EFFORTS: EditEffort[] = ["low", "medium", "high"];

export default function EditComposer({
  loq,
  access,
  projects,
  selectedProjectId,
  onSelectProject,
  prompt,
  onChangePrompt,
  tier,
  onChangeTier,
  effort,
  onChangeEffort,
  source,
  onChangeSource,
  scenePhotos = false,
  broll = [],
  onChangeBroll,
  reference,
  onChangeReference,
  analyzingReference = false,
  onAnalyzeReference,
  submitting,
  uploadProgress,
  statusMessage,
  errorMessage,
  onSubmit,
  textareaRef,
}: EditComposerProps) {
  const [dragging, setDragging] = useState(false);
  const [openMenu, setOpenMenu] = useState<"project" | "attach" | "tier" | "effort" | null>(null);
  const [tray, setTray] = useState<"youtube" | "reference" | null>(null);
  const [youtubeDraft, setYoutubeDraft] = useState("");
  const [referenceDraft, setReferenceDraft] = useState("");
  const [trayError, setTrayError] = useState<string | null>(null);
  const [editingBrollTimingId, setEditingBrollTimingId] = useState<string | null>(null);

  const sourceFileRef = useRef<HTMLInputElement>(null);
  const brollFileRef = useRef<HTMLInputElement>(null);
  const refFileRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const speech = useSpeechToText((spokenText) => {
    onChangePrompt((current) =>
      [current.trimEnd(), spokenText].filter(Boolean).join(" ").slice(0, MAX_BRIEF_CHARS),
    );
  });

  useEffect(() => {
    if (!openMenu) return;
    const handlePointer = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpenMenu(null);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpenMenu(null);
    };
    document.addEventListener("mousedown", handlePointer);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handlePointer);
      document.removeEventListener("keydown", handleKey);
    };
  }, [openMenu]);

  const selectedProject = projects.find((project) => project.id === selectedProjectId) ?? null;
  const readyProjects = projects.filter((project) => project.status === "ready" && project.taskId);
  const proInfo = access.tiers.find((item) => item.id === "pro");
  const proAvailable = Boolean(proInfo?.available);

  const canSubmit = (loq ? loq.ready : Boolean(prompt.trim() || source)) && !submitting;
  const estimatedCredits = BASE_CREDITS_PER_CLIP + POLISH_CREDITS_PER_CLIP;

  const acceptSourceFile = (file: File | undefined | null) => {
    if (!file) return;
    if (!file.type.startsWith("video/") && !/\.(mp4|mov|webm|mkv|avi)$/i.test(file.name)) {
      setTrayError("Choose a video file (MP4, MOV, WEBM, or MKV).");
      return;
    }
    setTrayError(null);
    onChangeSource({ kind: "file", label: file.name, file });
  };

  const acceptBrollFiles = (fileList: FileList | null | undefined) => {
    if (!fileList || fileList.length === 0 || !onChangeBroll) return;
    if (scenePhotos && broll.length + fileList.length > MAX_BROLL_CLIPS) {
      setTrayError("Choose up to six photos per edit.");
      return;
    }
    const valid: BrollAttachment[] = [];
    for (const file of Array.from(fileList)) {
      if (scenePhotos ? !isScenePhoto(file) : !file.type.startsWith("video/") && !/\.(mp4|mov|webm|mkv|avi)$/i.test(file.name)) {
        setTrayError(scenePhotos ? "Choose JPG, PNG or WebP photos." : "B-roll clips must be video files (MP4, MOV, WEBM, or MKV).");
        if (scenePhotos) return;
        continue;
      }
      valid.push({
        id: `broll_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
        label: scenePhotos ? photoKeywords(file.name) : file.name,
        file,
        mode: "fullscreen",
      });
    }
    if (valid.length > 0) {
      setTrayError(null);
      onChangeBroll([...broll, ...valid]);
    }
  };

  const updateBrollItem = (id: string, patch: Partial<BrollAttachment>) => {
    if (!onChangeBroll) return;
    onChangeBroll(broll.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  };

  const removeBrollItem = (id: string) => {
    if (!onChangeBroll) return;
    setTrayError(null);
    onChangeBroll(broll.filter((item) => item.id !== id));
    if (editingBrollTimingId === id) setEditingBrollTimingId(null);
  };

  const applyYouTubeSource = () => {
    const trimmed = youtubeDraft.trim();
    if (!isYouTubeUrl(trimmed)) {
      setTrayError("Paste a valid YouTube video or Shorts URL.");
      return;
    }
    setTrayError(null);
    onChangeSource({ kind: "youtube", label: trimmed, url: trimmed });
    setYoutubeDraft("");
    setTray(null);
  };

  const applyReferenceLink = () => {
    const trimmed = referenceDraft.trim();
    if (!isHttpsUrl(trimmed)) {
      setTrayError("Reference links must be full https:// URLs.");
      return;
    }
    setTrayError(null);
    onChangeReference({ label: trimmed, url: trimmed });
    setReferenceDraft("");
    setTray(null);
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (scenePhotos && isScenePhoto(file)) {
      acceptBrollFiles(event.dataTransfer.files);
      return;
    }
    if (file) {
      acceptSourceFile(file);
      return;
    }
    const text = event.dataTransfer.getData("text/plain")?.trim();
    if (text && isYouTubeUrl(text)) {
      onChangeSource({ kind: "youtube", label: text, url: text });
    }
  };

  return (
    <div ref={containerRef} className={styles.composerStack}>
      <div className={styles.composerMetaBar}>
        <div className={styles.pillSelectWrap}>
          <button
            type="button"
            className={styles.projectPill}
            onClick={() => setOpenMenu((cur) => (cur === "project" ? null : "project"))}
            aria-expanded={openMenu === "project"}
          >
            <Folder size={13} aria-hidden="true" />
            <span>{selectedProject ? selectedProject.title : "No project"}</span>
            <ChevronDown size={13} aria-hidden="true" />
          </button>
          {openMenu === "project" && (
            <div className={styles.pillPopover} style={{ top: "calc(100% + 6px)", bottom: "auto" }}>
              <button
                type="button"
                className={`${styles.popoverItem} ${!selectedProjectId ? styles.popoverItemActive : ""}`}
                onClick={() => {
                  onSelectProject(null);
                  setOpenMenu(null);
                }}
              >
                <span>No project (standalone)</span>
              </button>
              {readyProjects.slice(0, 8).map((project) => (
                <button
                  key={project.id}
                  type="button"
                  className={`${styles.popoverItem} ${selectedProjectId === project.id ? styles.popoverItemActive : ""}`}
                  onClick={() => {
                    onSelectProject(project.id);
                    setOpenMenu(null);
                  }}
                >
                  <span className="truncate">{project.title}</span>
                  <span className="text-[11px] text-[#6c7672]">{project.clips.length}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {scenePhotos && (
          <p className="text-xs text-[#a5aeaa]">
            Add up to six photos you own. Enter words spoken in the scene or use the clock to pin a photo by time. Unmatched photos are skipped.
          </p>
        )}
        {loq?.controls}
      </div>

      <div
        className={`${styles.composerCard} ${dragging ? styles.composerCardDragging : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={sourceFileRef}
          type="file"
          accept="video/*"
          className="sr-only"
          onChange={(event) => {
            acceptSourceFile(event.target.files?.[0]);
            event.target.value = "";
          }}
        />
        <input
          ref={brollFileRef}
          type="file"
          accept={scenePhotos ? ".jpg,.jpeg,.png,.webp" : "video/*"}
          multiple
          className="sr-only"
          onChange={(event) => {
            acceptBrollFiles(event.target.files);
            event.target.value = "";
          }}
        />
        <input
          ref={refFileRef}
          type="file"
          accept="video/*"
          className="sr-only"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) {
              setTrayError(null);
              onChangeReference({ label: file.name, file });
              setTray(null);
            }
            event.target.value = "";
          }}
        />

        {(source || broll.length > 0 || reference) && (
          <div className={styles.chipRow}>
            {source && (
              <span className={styles.attachChip}>
                {source.kind === "youtube" ? (
                  <Link2 size={12} className="text-[#38bdf8] shrink-0" aria-hidden="true" />
                ) : (
                  <Film size={12} className="text-[#38bdf8] shrink-0" aria-hidden="true" />
                )}
                <span className="truncate max-w-[280px]">{source.label}</span>
                <button
                  type="button"
                  aria-label="Remove source video"
                  className={styles.tabClose}
                  onClick={() => onChangeSource(null)}
                >
                  <X size={12} />
                </button>
              </span>
            )}
            {broll.map((item) => {
              const photo = isScenePhoto(item.file);
              const timingOpen = editingBrollTimingId === item.id;
              const hasTiming =
                typeof item.t0 === "number" &&
                typeof item.t1 === "number" &&
                Number.isFinite(item.t0) &&
                Number.isFinite(item.t1) &&
                item.t1 > item.t0;
              return (
                <span
                  key={item.id}
                  className={`${styles.attachChip} flex-wrap`}
                  style={{ borderColor: "rgba(56, 189, 248, 0.3)", background: "rgba(56, 189, 248, 0.08)" }}
                >
                  <Layers size={12} className="text-[#38bdf8] shrink-0" aria-hidden="true" />
                  <span className="text-[10.5px] font-mono uppercase tracking-[0.06em] text-[#38bdf8]">
                    {photo ? "Photo" : "B-roll"}
                  </span>
                  {photo ? (
                    <input
                      aria-label={`Spoken keywords for ${item.file?.name}`}
                      placeholder="Spoken keywords"
                      title={item.file?.name}
                      value={item.label}
                      maxLength={60}
                      className="w-36 rounded border border-white/20 bg-black/30 px-2 py-1"
                      onChange={event => updateBrollItem(item.id, {label: event.target.value})}
                    />
                  ) : <>
                  <span className="truncate max-w-[180px]">{item.label}</span>
                  <button
                    type="button"
                    aria-label={`Toggle B-roll display mode for ${item.label}`}
                    onClick={() =>
                      updateBrollItem(item.id, {
                        mode: item.mode === "fullscreen" ? "pip" : "fullscreen",
                      })
                    }
                    className="rounded bg-white/10 px-1.5 py-0.5 text-[10.5px] font-mono text-[#f3f5f4] hover:bg-white/20 cursor-pointer border-0"
                    title="Switch between Fullscreen cutaway and Picture-in-Picture"
                  >
                    {item.mode === "pip" ? "PiP" : "Full"}
                  </button>
                  </>}
                  <button
                    type="button"
                    aria-label={`Set cutaway timing for ${item.label}`}
                    aria-expanded={timingOpen}
                    onClick={() => setEditingBrollTimingId((cur) => (cur === item.id ? null : item.id))}
                    className="inline-flex items-center gap-1 rounded bg-white/10 px-1.5 py-0.5 text-[10.5px] font-mono text-[#a5aeaa] hover:bg-white/20 hover:text-[#f3f5f4] cursor-pointer border-0"
                    title={photo ? "Pin to the scene containing this second" : "Optional start/end seconds (leave blank for AI placement)"}
                  >
                    <Clock size={10} />
                    <span>{photo && item.t0 !== undefined ? `${item.t0}s` : hasTiming ? `${item.t0}–${item.t1}s` : "Auto"}</span>
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove B-roll ${item.label}`}
                    className={styles.tabClose}
                    onClick={() => removeBrollItem(item.id)}
                  >
                    <X size={12} />
                  </button>
                  {timingOpen && (
                    <span className="flex items-center gap-1.5 w-full pt-1 text-[11px] text-[#a5aeaa]">
                      <span>{photo ? "Scene time (s)" : "Window (s)"}</span>
                      <input
                        type="number"
                        min={0}
                        step={0.5}
                        placeholder="t0"
                        aria-label={`Start seconds for ${item.label}`}
                        value={item.t0 ?? ""}
                        onChange={(event) => {
                          const raw = event.target.value;
                          updateBrollItem(item.id, {
                            t0: raw === "" ? undefined : Math.max(0, Number(raw)),
                          });
                        }}
                        className="w-14 rounded border border-white/15 bg-black/35 px-1.5 py-0.5 font-mono text-[11px] text-[#f3f5f4]"
                      />
                      {!photo && <>
                      <span>to</span>
                      <input
                        type="number"
                        min={0.5}
                        step={0.5}
                        placeholder="t1"
                        aria-label={`End seconds for ${item.label}`}
                        value={item.t1 ?? ""}
                        onChange={(event) => {
                          const raw = event.target.value;
                          updateBrollItem(item.id, {
                            t1: raw === "" ? undefined : Math.max(0, Number(raw)),
                          });
                        }}
                        className="w-14 rounded border border-white/15 bg-black/35 px-1.5 py-0.5 font-mono text-[11px] text-[#f3f5f4]"
                      />
                      </>}
                    </span>
                  )}
                </span>
              );
            })}
            {reference && (
              <span className={`${styles.attachChip} ${styles.attachChipRef}`}>
                <Wand2 size={12} className="text-[#34d399] shrink-0" aria-hidden="true" />
                <span className="truncate max-w-[220px]">Ref: {reference.label}</span>
                {reference.blueprint ? (
                  <span className="text-[11px] font-mono text-[#34d399] shrink-0">
                    {reference.blueprint.recommended_style.toUpperCase()} · matched
                  </span>
                ) : onAnalyzeReference && (reference.url || reference.file) ? (
                  <button
                    type="button"
                    disabled={analyzingReference}
                    onClick={() => void onAnalyzeReference()}
                    className="rounded bg-white/10 px-1.5 py-0.5 text-[10.5px] text-[#f3f5f4] hover:bg-white/20 disabled:opacity-50 cursor-pointer border-0"
                  >
                    {analyzingReference ? "Scanning…" : "Match style"}
                  </button>
                ) : null}
                <button
                  type="button"
                  aria-label="Remove reference style"
                  className={styles.tabClose}
                  onClick={() => onChangeReference(null)}
                >
                  <X size={12} />
                </button>
              </span>
            )}
          </div>
        )}

        <textarea
          ref={textareaRef}
          value={prompt}
          maxLength={MAX_BRIEF_CHARS}
          onChange={(event) => onChangePrompt(event.target.value)}
          onPaste={(event) => {
            const pasted = event.clipboardData.getData("text")?.trim();
            if (pasted && isYouTubeUrl(pasted) && !source) {
              onChangeSource({ kind: "youtube", label: pasted, url: pasted });
            }
          }}
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter" && canSubmit) {
              event.preventDefault();
              void onSubmit();
            }
          }}
          placeholder={loq?.placeholder ?? "Describe the pacing, graphics, or music you want…"}
          aria-label="Describe how you want your video edited"
          className={styles.composerTextarea}
        />

        {speech.listening && (
          <div className={styles.voiceBanner} role="status">
            <span className="flex items-center gap-2 min-w-0">
              <span className={styles.voiceDot} aria-hidden="true" />
              <span className="truncate">
                {speech.interim ? speech.interim : "Listening — speak how you want this edited..."}
              </span>
            </span>
            <button
              type="button"
              onClick={speech.stop}
              className={styles.trayBtn}
              style={{ height: 26, padding: "0 8px" }}
            >
              Done
            </button>
          </div>
        )}

        {tray === "youtube" && (
          <div className={styles.inlineTray}>
            <div className="flex items-center justify-between text-xs text-[#a5aeaa]">
              <span>Paste a YouTube video or Shorts URL</span>
              <button
                type="button"
                aria-label="Close YouTube input"
                className={styles.tabClose}
                onClick={() => {
                  setTray(null);
                  setTrayError(null);
                }}
              >
                <X size={13} />
              </button>
            </div>
            <div className={styles.trayInputRow}>
              <input
                type="url"
                value={youtubeDraft}
                onChange={(event) => setYoutubeDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    applyYouTubeSource();
                  }
                }}
                placeholder="https://www.youtube.com/watch?v=..."
                className={styles.trayInput}
                autoFocus
              />
              <button type="button" onClick={applyYouTubeSource} className={styles.trayBtn}>
                Attach URL
              </button>
            </div>
          </div>
        )}

        {tray === "reference" && (
          <div className={styles.inlineTray}>
            <div className="flex items-center justify-between text-xs text-[#a5aeaa]">
              <span>Reference video — show what pacing, captions, or vibe to match</span>
              <button
                type="button"
                aria-label="Close reference input"
                className={styles.tabClose}
                onClick={() => {
                  setTray(null);
                  setTrayError(null);
                }}
              >
                <X size={13} />
              </button>
            </div>
            <div className={styles.trayInputRow}>
              <input
                type="url"
                value={referenceDraft}
                onChange={(event) => setReferenceDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    applyReferenceLink();
                  }
                }}
                placeholder="https://youtube.com/shorts/... or any https:// clip link"
                className={styles.trayInput}
                autoFocus
              />
              <button type="button" onClick={applyReferenceLink} className={styles.trayBtn}>
                Use link
              </button>
              <button
                type="button"
                onClick={() => refFileRef.current?.click()}
                className={styles.trayBtn}
              >
                Upload sample
              </button>
            </div>
          </div>
        )}

        {(trayError || speech.error || errorMessage || statusMessage) && (
          <p
            role={trayError || speech.error || errorMessage ? "alert" : "status"}
            className="text-xs px-1"
            style={{
              color: trayError || speech.error || errorMessage ? "#fb7185" : "#34d399",
            }}
          >
            {trayError || speech.error || errorMessage || statusMessage}
          </p>
        )}

        <div className={styles.composerFooter}>
          <div className={styles.composerLeftControls}>
            <div className={styles.pillSelectWrap}>
              <button
                type="button"
                aria-label="Attach clip or reference"
                aria-expanded={openMenu === "attach"}
                className={styles.circleBtn}
                onClick={() => setOpenMenu((cur) => (cur === "attach" ? null : "attach"))}
              >
                <Plus size={15} />
              </button>
              {openMenu === "attach" && (
                <div className={styles.pillPopover}>
                  <button
                    type="button"
                    className={styles.popoverItem}
                    onClick={() => {
                      setOpenMenu(null);
                      sourceFileRef.current?.click();
                    }}
                  >
                    <span className="flex items-center gap-2">
                      <Upload size={14} /> Upload video file
                    </span>
                  </button>
                  {onChangeBroll && (
                    <button
                      type="button"
                      className={styles.popoverItem}
                      onClick={() => {
                        setOpenMenu(null);
                        brollFileRef.current?.click();
                      }}
                    >
                      <span className="flex items-center gap-2">
                        <Layers size={14} /> {scenePhotos ? "Add scene photos" : "Add B-roll video"}
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    className={styles.popoverItem}
                    onClick={() => {
                      setOpenMenu(null);
                      setTrayError(null);
                      setTray("youtube");
                    }}
                  >
                    <span className="flex items-center gap-2">
                      <Link2 size={14} /> Paste YouTube URL
                    </span>
                  </button>
                  <button
                    type="button"
                    className={styles.popoverItem}
                    onClick={() => {
                      setOpenMenu(null);
                      setTrayError(null);
                      setTray("reference");
                    }}
                  >
                    <span className="flex items-center gap-2">
                      <Wand2 size={14} /> Add reference video
                    </span>
                  </button>
                </div>
              )}
            </div>

            <div className={styles.pillSelectWrap}>
              <button
                type="button"
                aria-expanded={openMenu === "tier"}
                className={styles.pillBtn}
                onClick={() => setOpenMenu((cur) => (cur === "tier" ? null : "tier"))}
              >
                <Sparkles
                  size={13}
                  style={{ color: tier === "pro" ? "#f97316" : "#38bdf8" }}
                  aria-hidden="true"
                />
                <span>
                  {tier === "pro" ? "Opus 5.6" : "Riv GO"}
                </span>
                <ChevronDown size={13} className="text-[#6c7672]" aria-hidden="true" />
              </button>
              {openMenu === "tier" && (
                <div className={styles.pillPopover}>
                  {access.tiers.map((item) => {
                    const selected = tier === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        disabled={!item.available}
                        className={`${styles.popoverItem} ${selected ? styles.popoverItemActive : ""}`}
                        style={{ opacity: item.available ? 1 : 0.55 }}
                        onClick={() => {
                          if (!item.available) return;
                          onChangeTier(item.id);
                          setOpenMenu(null);
                        }}
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-[#f3f5f4]">
                            {item.id === "go" ? "Riv GO" : item.label}
                          </div>
                          <div className="text-[11px] text-[#6c7672]">
                            {item.id === "go"
                              ? "Fast Reels & Shorts edit planner"
                              : item.available
                                ? "Deep creative planning & multi-pass"
                                : "Ships after Go 5-user test"}
                          </div>
                        </div>
                        {!item.available && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-[#a5aeaa]">
                            Later
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {!loq && <>
            <div className={styles.pillSelectWrap}>
              <button
                type="button"
                aria-expanded={openMenu === "effort"}
                className={styles.pillBtn}
                onClick={() => setOpenMenu((cur) => (cur === "effort" ? null : "effort"))}
              >
                <span>{effortLabel(effort)}</span>
                <ChevronDown size={13} className="text-[#6c7672]" aria-hidden="true" />
              </button>
              {openMenu === "effort" && (
                <div className={styles.pillPopover} style={{ minWidth: 170 }}>
                  {EFFORTS.map((level) => (
                    <button
                      key={level}
                      type="button"
                      className={`${styles.popoverItem} ${effort === level ? styles.popoverItemActive : ""}`}
                      onClick={() => {
                        onChangeEffort(level);
                        setOpenMenu(null);
                      }}
                    >
                      <span>{effortLabel(level)}</span>
                      <span className="text-[11px] text-[#6c7672]">
                        {level === "low" ? "0.5×" : level === "high" ? "1.5×" : "1×"}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {onChangeBroll && (
              <button
                type="button"
                className={styles.pillBtn}
                onClick={() => brollFileRef.current?.click()}
              >
                <Layers size={13} className="text-[#38bdf8]" aria-hidden="true" />
                <span>{scenePhotos ? "Photos" : "B-roll"}{broll.length ? ` (${broll.length})` : ""}</span>
              </button>
            )}

            <button
              type="button"
              className={styles.pillBtn}
              onClick={() => {
                setTrayError(null);
                setTray((cur) => (cur === "reference" ? null : "reference"));
              }}
            >
              <Wand2 size={13} className="text-[#34d399]" aria-hidden="true" />
              <span>{reference ? "Change ref" : "Reference"}</span>
            </button>
            </>}
          </div>

          <div className={styles.composerRightControls}>
            {prompt.length > 1400 && (
              <span className="text-[11px] font-mono text-[#6c7672]">
                {prompt.length}/{MAX_BRIEF_CHARS}
              </span>
            )}
            <button
              type="button"
              aria-label={speech.listening ? "Stop voice dictation" : "Dictate edit direction"}
              aria-pressed={speech.listening}
              title={
                speech.supported
                  ? speech.listening
                    ? "Stop dictation"
                    : "Speak how you want your video edited"
                  : "Voice dictation is available in Chrome, Edge, and Safari"
              }
              onClick={speech.toggle}
              className={`${styles.circleBtn} ${speech.listening ? styles.micBtnActive : ""}`}
            >
              {speech.listening ? <MicOff size={15} /> : <Mic size={15} />}
            </button>

            <button
              type="button"
              aria-label={loq?.studio ? "Edit" : "Run edit direction"}
              data-studio={loq?.studio}
              disabled={!canSubmit}
              onClick={() => void onSubmit()}
              className={styles.submitBtn}
            >
              {loq?.studio && <span>Edit</span>}
              {submitting ? <Loader2 size={15} className="animate-spin" /> : <ArrowUp size={15} />}
            </button>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 px-1 text-[11.5px] text-[#6c7672] flex-wrap">
        <span>
          {tierLabel(tier)}

          {loq?.studio ? "" : loq ? " · LOQ" : !proAvailable ? " · Opus 5.6 gated for phase 2" : ""}
        </span>
        <span>
          {loq ? loq.hint : uploadProgress !== null
            ? `Uploading video… ${uploadProgress}%`
            : source
              ? `1 edit · ~${estimatedCredits} credits${broll.length > 0 ? ` · ${broll.length} B-roll` : ""}`
              : "Save a direction draft or drop a video / YouTube link to render"}
        </span>
      </div>
    </div>
  );
}
