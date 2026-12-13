"use client";

/**
 * /studio — the review workspace.
 *
 * Data is intentionally read-only: the vault supplies rendered clips and real
 * story scores. Nothing here invents a score, a transcript, a retention curve,
 * a taste rationale or a scheduling action that the backend does not support.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Copy,
  Download,
  Film,
  Keyboard,
  Pause,
  Play,
  RefreshCw,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import ClipThumbnail from "@/components/dashboard/ClipThumbnail";
import { useAuth } from "@/lib/AuthContext";
import { authPageHref } from "@/lib/auth-destination";
import {
  ClipStudioError,
  submitClipFeedback,
  type FeedbackPayload,
  type FeedbackReason,
} from "@/lib/clip-studio-api";
import {
  useStudioProject,
  type StudioCaptionWord,
  type StudioClip,
  type StudioProject,
} from "@/hooks/useStudioProject";
import type { Clip } from "@/types";
import StudioPreview, {
  describeDownloadError,
  startClipDownload,
  useClipDownload,
  type StudioPreviewHandle,
} from "./StudioPreview";
import styles from "./clip-studio.module.css";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "ready", label: "Ready" },
  { id: "processing", label: "Processing" },
  { id: "failed", label: "Failed" },
] as const;

type FilterId = (typeof FILTERS)[number]["id"];
type Reaction = "like" | "dislike" | null;
type FeedbackAction = Omit<FeedbackPayload, "clip_version">;

const REASON_OPTIONS: Array<{ code: FeedbackReason; label: string }> = [
  { code: "hook_bad", label: "Weak hook" },
  { code: "face_track_bad", label: "Face tracking is off" },
  { code: "no_context", label: "Wrong moment or no context" },
  { code: "captions_bad", label: "Captions are off" },
  { code: "length_bad", label: "Too long or too short" },
  { code: "other", label: "Other" },
];

interface FeedbackEntry {
  reaction: Reaction;
  rating: number;
  saving: boolean;
  message: string | null;
  error: boolean;
  needsSignIn: boolean;
}

const EMPTY_FEEDBACK: FeedbackEntry = {
  reaction: null,
  rating: 0,
  saving: false,
  message: null,
  error: false,
  needsSignIn: false,
};

interface Cue {
  id: string;
  start: number;
  end: number;
  text: string;
}

interface DownloadNotice {
  busy: boolean;
  message: string | null;
  error: boolean;
}

function pad(value: number): string {
  return String(Math.max(0, Math.floor(value))).padStart(2, "0");
}

function formatTime(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "00:00";
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(remaining)}` : `${pad(minutes)}:${pad(remaining)}`;
}

function formatScore(score: number): string {
  return Number.isInteger(score) ? String(score) : score.toFixed(1);
}

function clipKey(taskId: string, clipId: string): string {
  return `${taskId}:${clipId}`;
}

function firstSentence(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return "";
  const match = trimmed.match(/^(.+?[.!?])(?:\s|$)/);
  const sentence = (match ? match[1] : trimmed).trim();
  return sentence.length > 180 ? `${sentence.slice(0, 177).trimEnd()}…` : sentence;
}

function clipTitle(clip: StudioClip): string {
  return clip.viralTitle.trim() || firstSentence(clip.caption) || "Untitled clip";
}

function spokenHook(clip: StudioClip): string {
  if (clip.captionWords.length) {
    const parts: string[] = [];
    for (const word of clip.captionWords) {
      parts.push(word.text);
      if (parts.length >= 22 || /[.!?]["')\]]?$/.test(word.text)) break;
    }
    return firstSentence(parts.join(" "));
  }
  return firstSentence(clip.caption);
}

function buildCues(clip: StudioClip): Cue[] {
  if (!clip.captionWords.length) return [];
  const cues: Cue[] = [];
  let current: StudioCaptionWord[] = [];

  const flush = () => {
    if (!current.length) return;
    const first = current[0];
    const last = current[current.length - 1];
    cues.push({
      id: `${first.start}-${last.end}-${cues.length}`,
      start: first.start,
      end: last.end,
      text: current.map((word) => word.text).join(" "),
    });
    current = [];
  };

  for (const word of clip.captionWords) {
    current.push(word);
    if (/[.!?]["')\]]?$/.test(word.text) || current.length >= 8) flush();
  }
  flush();
  return cues;
}

function filterClips(clips: StudioClip[], filter: FilterId): StudioClip[] {
  if (filter === "all") return clips;
  return clips.filter((clip) => clip.status === filter);
}

function projectForStatus(project: StudioProject): string {
  if (project.status === "ready") return "Ready";
  if (project.status === "failed") return "Failed";
  return project.taskStatus === "queued" ? "Queued" : "Rendering";
}

function clipStatusLabel(clip: StudioClip, project: StudioProject): string {
  if (clip.status === "ready") return "Ready";
  if (clip.status === "failed") return "Render failed";
  return project.taskStatus === "queued" ? "Queued" : "Rendering";
}

function statusClass(clip: StudioClip): string {
  if (clip.status === "ready") return styles.statusReady;
  if (clip.status === "failed") return styles.statusFailed;
  return styles.statusProcessing;
}

function thumbnailClip(clip: StudioClip): Clip {
  return {
    clip_id: clip.clipId,
    start: clip.start,
    end: clip.end,
    duration_s: clip.duration,
    caption: clip.caption,
    viral_title: clip.viralTitle,
    hashtags: clip.hashtags,
    file_path: "",
    file_size_mb: 0,
    created_at: clip.createdAt ?? "",
    thumbnail_url: clip.thumbnailUrl ?? undefined,
  };
}

function buildStudioHref(taskId?: string | null, clipId?: string | null): string {
  const params = new URLSearchParams();
  if (taskId) params.set("taskId", taskId);
  if (clipId) params.set("clipId", clipId);
  const query = params.toString();
  return query ? `/studio?${query}` : "/studio";
}

function describeFeedbackError(reason: unknown): {
  message: string;
  error: boolean;
  needsSignIn: boolean;
} {
  if (reason instanceof ClipStudioError) {
    if (reason.status === 401) {
      return {
        message: "Your session expired. Sign in again to save feedback.",
        error: true,
        needsSignIn: true,
      };
    }
    if (reason.status === 403) {
      return { message: "This account can't send feedback for that clip.", error: true, needsSignIn: false };
    }
    if (reason.status === 409) {
      return { message: "This decision was already recorded.", error: false, needsSignIn: false };
    }
    if (reason.status === 429) {
      return { message: "Too many feedback requests. Wait a moment and try again.", error: true, needsSignIn: false };
    }
    return { message: reason.message || "Could not save feedback.", error: true, needsSignIn: false };
  }
  return {
    message: reason instanceof Error ? reason.message : "Could not save feedback.",
    error: true,
    needsSignIn: false,
  };
}

function StudioDialog({
  open,
  labelledBy,
  onClose,
  children,
}: {
  open: boolean;
  labelledBy: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open) {
      if (!dialog.open) {
        restoreRef.current =
          document.activeElement instanceof HTMLElement ? document.activeElement : null;
        dialog.showModal();
      }
    } else if (dialog.open) {
      dialog.close();
    }
  }, [open]);

  useEffect(() => {
    if (!open && restoreRef.current) {
      restoreRef.current.focus({ preventScroll: true });
      restoreRef.current = null;
    }
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const handleClose = () => onClose();
    dialog.addEventListener("close", handleClose);
    return () => dialog.removeEventListener("close", handleClose);
  }, [onClose]);

  return (
    <dialog
      ref={ref}
      className={styles.dialog}
      aria-labelledby={labelledBy}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      {children}
    </dialog>
  );
}

function StudioSkeleton({ label }: { label: string }) {
  return (
    <section className={styles.studio} aria-busy="true" aria-label={label}>
      <header className={styles.projectHeader}>
        <div className={styles.brandGroup}>
          <span className={styles.brand}>RelatiV</span>
          <span className={styles.headerDivider} aria-hidden="true" />
          <h1 id="studio-title" className={styles.studioTitle}>Clip Studio</h1>
        </div>
        <span className={styles.mutedText}>Loading your vault…</span>
      </header>
      <div className={styles.workspace}>
        <aside className={styles.queue} aria-hidden="true">
          <div className={`${styles.skeleton} ${styles.skeletonHeading}`} />
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index} className={`${styles.skeleton} ${styles.skeletonRow}`} />
          ))}
        </aside>
        <section className={styles.center} aria-hidden="true">
          <div className={`${styles.skeleton} ${styles.skeletonScreen}`} />
          <div className={`${styles.skeleton} ${styles.skeletonLine}`} />
          <div className={`${styles.skeleton} ${styles.skeletonLineShort}`} />
        </section>
        <aside className={styles.inspector} aria-hidden="true">
          <div className={`${styles.skeleton} ${styles.skeletonHeading}`} />
          <div className={`${styles.skeleton} ${styles.skeletonBlock}`} />
          <div className={`${styles.skeleton} ${styles.skeletonBlock}`} />
          <div className={`${styles.skeleton} ${styles.skeletonBlock}`} />
        </aside>
      </div>
    </section>
  );
}

function StudioGate({
  title,
  message,
  children,
}: {
  title: string;
  message: string;
  children?: ReactNode;
}) {
  return (
    <section className={styles.studio} aria-labelledby="studio-gate-title">
      <header className={styles.projectHeader}>
        <div className={styles.brandGroup}>
          <span className={styles.brand}>RelatiV</span>
          <span className={styles.headerDivider} aria-hidden="true" />
          <span className={styles.studioTitle}>Clip Studio</span>
        </div>
      </header>
      <div className={styles.gate}>
        <div className={styles.gateCard} role="status">
          <Film size={24} aria-hidden="true" />
          <h1 id="studio-gate-title">{title}</h1>
          <p>{message}</p>
          {children && <div className={styles.gateActions}>{children}</div>}
        </div>
      </div>
    </section>
  );
}

function ProgressSummary({ project, live = false }: { project: StudioProject; live?: boolean }) {
  const hasProgress = project.progress !== null;
  const hasStage = Boolean(project.stage);
  const hasQueue = project.queuePosition !== null && project.queuePosition >= 0;
  const hasCounts =
    project.clipsReady !== null && project.clipsTotal !== null && project.clipsTotal > 0;

  return (
    <div className={styles.progressBlock}>
      <h3>Render progress</h3>
      {hasStage && (
        <p className={styles.stageText} aria-live={live ? "polite" : undefined}>
          {project.stage}
        </p>
      )}
      {hasProgress ? (
        <progress
          className={styles.progress}
          value={project.progress ?? 0}
          max={100}
          aria-label="Render progress"
        >
          {Math.round(project.progress ?? 0)}%
        </progress>
      ) : (
        <p className={styles.mutedText}>Progress percentage is not available yet.</p>
      )}
      <dl className={styles.progressMeta}>
        {hasProgress && (
          <div>
            <dt>Progress</dt>
            <dd>{Math.round(project.progress ?? 0)}%</dd>
          </div>
        )}
        {hasQueue && (
          <div>
            <dt>Queue</dt>
            <dd>Position {project.queuePosition}</dd>
          </div>
        )}
        {hasCounts && (
          <div>
            <dt>Clips</dt>
            <dd>
              {project.clipsReady} of {project.clipsTotal} ready
            </dd>
          </div>
        )}
      </dl>
      {!hasProgress && !hasStage && !hasQueue && !hasCounts && (
        <p className={styles.mutedText}>Waiting for the first progress update.</p>
      )}
    </div>
  );
}

function FeedbackControls({
  entry,
  onLike,
  onDislike,
  onRate,
  loginHref,
}: {
  entry: FeedbackEntry;
  onLike: () => void;
  onDislike: () => void;
  onRate: (value: number) => void;
  loginHref: string;
}) {
  return (
    <section className={styles.feedbackBlock} aria-labelledby="feedback-heading">
      <div className={styles.sectionHeading}>
        <h3 id="feedback-heading">Your feedback</h3>
        {entry.saving && <span className={styles.mutedText} role="status">Saving…</span>}
      </div>
      <div className={styles.reactionRow}>
        <button
          type="button"
          className={`${styles.reactionButton} ${entry.reaction === "like" ? styles.reactionActive : ""}`}
          aria-pressed={entry.reaction === "like"}
          onClick={onLike}
          disabled={entry.saving}
        >
          <ThumbsUp size={16} aria-hidden="true" />
          Like
        </button>
        <button
          type="button"
          className={`${styles.reactionButton} ${entry.reaction === "dislike" ? styles.reactionDislike : ""}`}
          aria-pressed={entry.reaction === "dislike"}
          onClick={onDislike}
          disabled={entry.saving}
        >
          <ThumbsDown size={16} aria-hidden="true" />
          Dislike
        </button>
      </div>

      <fieldset className={styles.ratingFieldset}>
        <legend>
          Pass to keep <span>Session only</span>
        </legend>
        <div className={styles.ratingRow}>
          {[1, 2, 3, 4, 5].map((value) => (
            <button
              key={value}
              type="button"
              className={styles.ratingButton}
              aria-pressed={entry.rating === value}
              aria-label={`Rate ${value} of 5`}
              onClick={() => onRate(value)}
            >
              {value}
            </button>
          ))}
        </div>
        <div className={styles.ratingLabels} aria-hidden="true">
          <span>Pass</span>
          <span>Keep</span>
        </div>
        <p className={styles.helperText}>
          This rating stays in the browser until a rating contract exists.
        </p>
      </fieldset>

      {entry.message && (
        <p
          className={entry.error ? styles.errorText : styles.feedbackMessage}
          role={entry.error ? "alert" : "status"}
        >
          {entry.message}{" "}
          {entry.needsSignIn && (
            <Link href={loginHref} className={styles.inlineLink}>
              Sign in
            </Link>
          )}
        </p>
      )}
    </section>
  );
}

function ClipRail({
  project,
  visibleClips,
  selectedClip,
  filter,
  filterCounts,
  selectedKeys,
  onFilter,
  onSelect,
  onToggleSelect,
  onSelectAll,
  selectAllRef,
  allVisibleSelected,
  someVisibleSelected,
  registerRow,
}: {
  project: StudioProject;
  visibleClips: StudioClip[];
  selectedClip: StudioClip | null;
  filter: FilterId;
  filterCounts: Record<FilterId, number>;
  selectedKeys: Set<string>;
  onFilter: (filter: FilterId) => void;
  onSelect: (clip: StudioClip) => void;
  onToggleSelect: (clip: StudioClip, checked: boolean) => void;
  onSelectAll: (checked: boolean) => void;
  selectAllRef: RefObject<HTMLInputElement | null>;
  allVisibleSelected: boolean;
  someVisibleSelected: boolean;
  registerRow: (key: string, node: HTMLDivElement | null) => void;
}) {
  const expectedTotal = project.clipsTotal;
  const available = project.clips.length;
  const partial = expectedTotal !== null && expectedTotal > available;

  return (
    <aside className={styles.queue} aria-label="Clip batch">
      <div className={styles.queueHeader}>
        <div>
          <h2 className={styles.queueTitle}>
            Clips <span>{available}</span>
          </h2>
          <p className={styles.queueProject} title={project.title}>
            {project.title}
          </p>
        </div>
        <label className={styles.selectAll}>
          <input
            ref={selectAllRef}
            type="checkbox"
            checked={allVisibleSelected}
            disabled={!visibleClips.length}
            aria-checked={someVisibleSelected ? "mixed" : allVisibleSelected}
            onChange={(event) => onSelectAll(event.target.checked)}
          />
          <span>Select all</span>
        </label>
      </div>

      <nav className={styles.filters} aria-label="Filter clips">
        {FILTERS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`${styles.filterButton} ${filter === item.id ? styles.filterActive : ""}`}
            aria-pressed={filter === item.id}
            onClick={() => onFilter(item.id)}
          >
            {item.label}
            <span className={styles.filterCount}>{filterCounts[item.id]}</span>
          </button>
        ))}
      </nav>

      {partial && (
        <p className={styles.railNote}>
          {available} of {expectedTotal} clips are available.{" "}
          {project.status === "processing"
            ? "The rest are still rendering."
            : "The rest are not in the vault yet."}
        </p>
      )}

      <div className={styles.clipList}>
        {visibleClips.map((clip) => {
          const key = clipKey(project.taskId, clip.clipId);
          const active = selectedClip?.clipId === clip.clipId;
          const title = clipTitle(clip);
          return (
            <div
              key={clip.clipId}
              ref={(node) => registerRow(key, node)}
              className={`${styles.clipRow} ${active ? styles.clipRowActive : ""}`}
            >
              <label className={styles.checkboxHit}>
                <input
                  className={styles.clipCheckbox}
                  type="checkbox"
                  checked={selectedKeys.has(key)}
                  onChange={(event) => onToggleSelect(clip, event.target.checked)}
                  aria-label={`Select ${title}`}
                />
              </label>              <button
                type="button"
                className={styles.clipButton}
                aria-current={active ? "true" : undefined}
                onClick={() => onSelect(clip)}
              >
                <span className={styles.thumbWrap}>
                  <ClipThumbnail
                    clip={thumbnailClip(clip)}
                    alt=""
                    className={styles.thumb}
                  />
                  <time className={styles.thumbTime}>{formatTime(clip.duration)}</time>
                </span>
                <span className={styles.clipMeta}>
                  <strong>{title}</strong>
                  <span className={`${styles.status} ${statusClass(clip)}`}>
                    <span className={styles.statusDot} aria-hidden="true" />
                    {clipStatusLabel(clip, project)}
                  </span>
                </span>
                {clip.storyScore !== null && (
                  <span
                    className={styles.clipScore}
                    aria-label={`Story score ${formatScore(clip.storyScore)}`}
                  >
                    {formatScore(clip.storyScore)}
                  </span>
                )}
              </button>
            </div>
          );
        })}

        {!project.clips.length && (
          <p className={styles.railEmpty}>
            {project.status === "processing"
              ? "No clips have been rendered yet. The batch is still running."
              : project.status === "failed"
                ? "This batch failed before any clips were rendered."
                : "This project has no rendered clips."}
          </p>
        )}

        {Boolean(project.clips.length) && !visibleClips.length && (
          <p className={styles.railEmpty}>No clips match this filter.</p>
        )}
      </div>
    </aside>
  );
}

export default function ClipStudioClient({
  initialTaskId = null,
  initialClipId = null,
}: {
  initialTaskId?: string | null;
  initialClipId?: string | null;
}) {
  const { user, loading, error, refresh } = useAuth();
  const router = useRouter();
  const nextHref = useMemo(
    () => buildStudioHref(initialTaskId, initialClipId),
    [initialTaskId, initialClipId],
  );

  useEffect(() => {
    if (loading || user || error) return;
    router.replace(`${authPageHref("/login", nextHref)}&auth_error=session`);
  }, [loading, user, error, router, nextHref]);

  if (loading) {
    return <StudioSkeleton label="Checking your session" />;
  }

  if (!user) {
    return (
      <StudioGate
        title={error ? "We couldn't verify your session" : "Taking you to sign in…"}
        message={
          error
            ? "Your account service didn't answer. Your saved clips are safe; retry the check or sign in again."
            : "Clip Studio needs a verified account before it loads private clips."
        }
      >
        {error && (
          <>
            <button type="button" className={styles.primaryButton} onClick={() => void refresh()}>
              <RefreshCw size={15} aria-hidden="true" />
              Retry session check
            </button>
            <Link
              href={`${authPageHref("/login", nextHref)}&auth_error=session`}
              className={styles.secondaryButton}
            >
              Sign in
            </Link>
          </>
        )}
      </StudioGate>
    );
  }

  return (
    <StudioWorkspace
      key={user.id}
      userId={user.id}
      initialTaskId={initialTaskId}
      initialClipId={initialClipId}
    />
  );
}

function StudioWorkspace({
  userId,
  initialTaskId,
  initialClipId,
}: {
  userId: string;
  initialTaskId: string | null;
  initialClipId: string | null;
}) {
  const studio = useStudioProject({
    enabled: Boolean(userId),
    userId,
    initialTaskId,
    initialClipId,
  });

  const [filter, setFilter] = useState<FilterId>("all");
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set());
  const [safeZones, setSafeZones] = useState(false);
  const [playback, setPlayback] = useState<{
    clipId: string | null;
    time: number;
    duration: number;
    playing: boolean;
  }>({ clipId: null, time: 0, duration: 0, playing: false });
  const [approvedKeys, setApprovedKeys] = useState<Set<string>>(new Set());
  const [announcement, setAnnouncement] = useState("");
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [reasonTarget, setReasonTarget] = useState<StudioClip | null>(null);
  const [reasonCodes, setReasonCodes] = useState<FeedbackReason[]>([]);
  const [reasonNote, setReasonNote] = useState("");
  const [feedback, setFeedback] = useState<Record<string, FeedbackEntry>>({});
  const [batchNotice, setBatchNotice] = useState<DownloadNotice>({
    busy: false,
    message: null,
    error: false,
  });

  const previewRef = useRef<StudioPreviewHandle>(null);
  const selectAllRef = useRef<HTMLInputElement>(null);
  const rowRefs = useRef(new Map<string, HTMLDivElement>());
  const queues = useRef(new Map<string, Promise<unknown>>());
  const recordedDownloads = useRef(new Set<string>());

  const registerRow = useCallback((key: string, node: HTMLDivElement | null) => {
    if (node) rowRefs.current.set(key, node);
    else rowRefs.current.delete(key);
  }, []);

  const selectedProject = studio.selectedProject;
  const selectedClip = studio.selectedClip;
  const activeClipId = selectedClip?.clipId ?? null;
  const currentTime = playback.clipId === activeClipId ? playback.time : 0;
  const mediaDuration = playback.clipId === activeClipId ? playback.duration : 0;
  const playing = playback.clipId === activeClipId ? playback.playing : false;
  const allClips = useMemo(
    () => studio.projects.flatMap((project) => project.clips),
    [studio.projects],
  );

  const loginHref = useMemo(() => {
    const next = buildStudioHref(
      studio.selection?.taskId ?? initialTaskId,
      studio.selection?.clipId ?? initialClipId,
    );
    return `${authPageHref("/login", next)}&auth_error=session`;
  }, [studio.selection?.taskId, studio.selection?.clipId, initialTaskId, initialClipId]);

  const recordDownload = useCallback(
    (clipId: string) => {
      const clip = allClips.find((candidate) => candidate.clipId === clipId);
      if (!clip) return;
      const key = clipKey(clip.taskId, clip.clipId);
      if (recordedDownloads.current.has(key)) return;
      recordedDownloads.current.add(key);
      // The browser does not expose transfer completion to an anchor download.
      // Record one download intent per rendered version, never per retry.
      void submitClipFeedback(clip.clipId, {
        event_type: "download",
      }).catch(() => {
        // A background analytics event must not interrupt the transfer.
      });
    },
    [allClips],
  );

  const download = useClipDownload(recordDownload);

  const updateFeedback = useCallback(
    (key: string, patch: Partial<FeedbackEntry> | ((current: FeedbackEntry) => Partial<FeedbackEntry>)) => {
      setFeedback((current) => {
        const entry = current[key] ?? EMPTY_FEEDBACK;
        const nextPatch = typeof patch === "function" ? patch(entry) : patch;
        return { ...current, [key]: { ...entry, ...nextPatch } };
      });
    },
    [],
  );

  const submitSequence = useCallback(
    (
      clip: StudioClip,
      actions: FeedbackAction[],
      optimistic: Reaction,
      previous: Reaction,
      successMessage: string,
    ) => {
      const key = clipKey(clip.taskId, clip.clipId);
      const versionKey = `${clip.clipId}::${clip.createdAt ?? ""}`;
      updateFeedback(key, {
        reaction: optimistic,
        saving: true,
        message: null,
        error: false,
        needsSignIn: false,
      });

      const prior = queues.current.get(versionKey) ?? Promise.resolve();
      const run = prior
        .catch(() => {})
        .then(async () => {
          try {
            let duplicate = false;
            for (const action of actions) {
              const response = await submitClipFeedback(clip.clipId, action);
              duplicate = duplicate || Boolean(response.is_duplicate);
            }
            updateFeedback(key, {
              reaction: optimistic,
              saving: false,
              message: duplicate ? "Already recorded." : successMessage,
              error: false,
              needsSignIn: false,
            });
            setAnnouncement(duplicate ? "Feedback already recorded." : successMessage);
          } catch (reason) {
            if (reason instanceof ClipStudioError && reason.status === 409) {
              updateFeedback(key, {
                saving: false,
                message: "This decision was already recorded.",
                error: false,
                needsSignIn: false,
              });
              setAnnouncement("Feedback already recorded.");
              return;
            }
            const detail = describeFeedbackError(reason);
            updateFeedback(key, {
              reaction: previous,
              saving: false,
              message: detail.message,
              error: detail.error,
              needsSignIn: detail.needsSignIn,
            });
            setAnnouncement(detail.message);
          }
        });

      queues.current.set(versionKey, run);
      void run.finally(() => {
        if (queues.current.get(versionKey) === run) queues.current.delete(versionKey);
      });
    },
    [updateFeedback],
  );

  const entryFor = useCallback(
    (clip: StudioClip | null): FeedbackEntry => {
      if (!clip) return EMPTY_FEEDBACK;
      return feedback[clipKey(clip.taskId, clip.clipId)] ?? EMPTY_FEEDBACK;
    },
    [feedback],
  );

  const selectedEntry = entryFor(selectedClip);
  const visibleClips = useMemo(
    () => (selectedProject ? filterClips(selectedProject.clips, filter) : []),
    [selectedProject, filter],
  );
  const filterCounts = useMemo<Record<FilterId, number>>(
    () => ({
      all: selectedProject?.clips.length ?? 0,
      ready: selectedProject?.clips.filter((clip) => clip.status === "ready").length ?? 0,
      processing: selectedProject?.clips.filter((clip) => clip.status === "processing").length ?? 0,
      failed: selectedProject?.clips.filter((clip) => clip.status === "failed").length ?? 0,
    }),
    [selectedProject],
  );

  const selectedClips = useMemo(() => {
    const found: Array<{ project: StudioProject; clip: StudioClip }> = [];
    for (const project of studio.projects) {
      for (const clip of project.clips) {
        if (selectedKeys.has(clipKey(project.taskId, clip.clipId))) {
          found.push({ project, clip });
        }
      }
    }
    return found;
  }, [studio.projects, selectedKeys]);

  const eligibleSelected = useMemo(
    () => selectedClips.filter((item) => item.clip.status === "ready"),
    [selectedClips],
  );

  const visibleKeys = useMemo(
    () => (selectedProject ? visibleClips.map((clip) => clipKey(selectedProject.taskId, clip.clipId)) : []),
    [selectedProject, visibleClips],
  );
  const selectedVisibleCount = visibleKeys.filter((key) => selectedKeys.has(key)).length;
  const allVisibleSelected = visibleKeys.length > 0 && selectedVisibleCount === visibleKeys.length;
  const someVisibleSelected = selectedVisibleCount > 0 && !allVisibleSelected;

  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = someVisibleSelected;
  }, [someVisibleSelected]);

  useEffect(() => {
    if (!studio.selection) return;
    const href = buildStudioHref(studio.selection.taskId, studio.selection.clipId);
    const current = `${window.location.pathname}${window.location.search}`;
    if (current !== href) {
      window.history.replaceState(window.history.state, "", href);
    }
  }, [studio.selection]);

  const selectionKey = studio.selection
    ? clipKey(
        studio.selection.taskId,
        studio.selection.clipId ?? "",
      )
    : null;

  useEffect(() => {
    if (!selectionKey) return;
    const node = rowRefs.current.get(selectionKey);
    if (!node) return;
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    node.scrollIntoView({
      block: "nearest",
      inline: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  }, [selectionKey]);

  const selectClip = useCallback(
    (clip: StudioClip) => {
      if (!selectedProject) return;
      previewRef.current?.pause();
      studio.selectClip(selectedProject.taskId, clip.clipId);
      setAnnouncement(`Selected ${clipTitle(clip)} — ${clipStatusLabel(clip, selectedProject)}.`);
    },
    [selectedProject, studio],
  );

  const step = useCallback(
    (delta: number) => {
      if (!visibleClips.length || !studio.selection) return;
      const index = visibleClips.findIndex((clip) => clip.clipId === studio.selection?.clipId);
      if (index === -1) {
        selectClip(delta > 0 ? visibleClips[0] : visibleClips[visibleClips.length - 1]);
        return;
      }
      const target = visibleClips[index + delta];
      if (target) selectClip(target);
    },
    [visibleClips, studio.selection, selectClip],
  );

  const changeFilter = useCallback(
    (next: FilterId) => {
      setFilter(next);
      if (!selectedProject) return;
      const nextVisible = filterClips(selectedProject.clips, next);
      if (!nextVisible.length) return;
      if (!selectedClip || !nextVisible.some((clip) => clip.clipId === selectedClip.clipId)) {
        selectClip(nextVisible[0]);
      }
    },
    [selectedProject, selectedClip, selectClip],
  );

  const togglePlayback = useCallback(() => {
    void previewRef.current?.toggle();
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (shortcutsOpen || reasonTarget) return;
      if (event.defaultPrevented || event.repeat) return;
      if (event.altKey || event.ctrlKey || event.metaKey) return;

      const target = event.target;
      if (target instanceof Element) {
        if (target.closest("input, textarea, select, [contenteditable='true']")) return;
      }

      if (event.key === "j" || event.key === "J") {
        event.preventDefault();
        step(-1);
        return;
      }
      if (event.key === "k" || event.key === "K") {
        event.preventDefault();
        step(1);
        return;
      }
      if (event.code === "Space" || event.key === " ") {
        if (target instanceof Element && target.closest("button, a, [role='button'], summary, video, audio")) return;
        event.preventDefault();
        togglePlayback();
        return;
      }
      if (selectedClip && selectedClip.status === "ready" && /^[1-5]$/.test(event.key)) {
        const value = Number(event.key);
        const key = clipKey(selectedClip.taskId, selectedClip.clipId);
        updateFeedback(key, (current) => ({
          rating: current.rating === value ? 0 : value,
        }));
        setAnnouncement(`Session-only rating set to ${value} of 5.`);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    shortcutsOpen,
    reasonTarget,
    step,
    togglePlayback,
    selectedClip,
    updateFeedback,
  ]);

  const allVisibleClips = selectedProject?.clips ?? [];
  const selectedIndex = selectedClip
    ? allVisibleClips.findIndex((clip) => clip.clipId === selectedClip.clipId)
    : -1;
  const visibleIndex = selectedClip
    ? visibleClips.findIndex((clip) => clip.clipId === selectedClip.clipId)
    : -1;
  const atStart = visibleIndex <= 0;
  const atEnd = visibleIndex === -1 || visibleIndex === visibleClips.length - 1;

  const cues = useMemo(() => (selectedClip ? buildCues(selectedClip) : []), [selectedClip]);
  const sourcePosition = selectedClip ? selectedClip.start + currentTime : 0;
  const currentCueIndex = useMemo(() => {
    if (!cues.length) return -1;
    let current = -1;
    for (let index = 0; index < cues.length; index += 1) {
      if (cues[index].start <= sourcePosition + 0.05) current = index;
      else break;
    }
    return current;
  }, [cues, sourcePosition]);

  const timelineDuration = mediaDuration > 0 ? mediaDuration : selectedClip?.duration ?? 0;
  const clipIsReady = selectedClip?.status === "ready";
  const selectedDownload =
    selectedClip && download.state.clipId === selectedClip.clipId ? download.state : null;
  const downloading = selectedDownload?.status === "preparing";
  const downloadFailed = selectedDownload?.status === "error";
  const approved = selectedClip
    ? approvedKeys.has(clipKey(selectedClip.taskId, selectedClip.clipId))
    : false;

  const handleTimeChange = useCallback(
    (time: number, duration: number) => {
      const nextTime = Number.isFinite(time) ? Math.max(0, time) : 0;
      setPlayback((current) => {
        const sameClip = current.clipId === activeClipId;
        return {
          clipId: activeClipId,
          time: nextTime,
          duration:
            Number.isFinite(duration) && duration > 0
              ? duration
              : sameClip
                ? current.duration
                : 0,
          playing: sameClip ? current.playing : false,
        };
      });
    },
    [activeClipId],
  );

  const handlePlayingChange = useCallback(
    (value: boolean) => {
      setPlayback((current) => ({
        ...current,
        clipId: activeClipId,
        playing: value,
      }));
    },
    [activeClipId],
  );

  const seekOutput = useCallback(
    (seconds: number) => {
      previewRef.current?.seek(seconds);
      setPlayback((current) => ({
        ...current,
        clipId: activeClipId,
        time: Math.max(0, seconds),
      }));
    },
    [activeClipId],
  );

  const seekSource = useCallback(
    (sourceSeconds: number) => {
      if (!selectedClip) return;
      const output = Math.min(
        Math.max(0, sourceSeconds - selectedClip.start),
        timelineDuration || selectedClip.duration,
      );
      seekOutput(output);
    },
    [selectedClip, timelineDuration, seekOutput],
  );

  const handleLike = useCallback(() => {
    if (!selectedClip || selectedClip.status !== "ready" || entryFor(selectedClip).saving) return;
    const currentReaction = entryFor(selectedClip).reaction;
    if (currentReaction === "like") {
      submitSequence(selectedClip, [{ event_type: "unlike" }], null, "like", "Like removed.");
      return;
    }
    const actions: FeedbackAction[] =
      currentReaction === "dislike"
        ? [{ event_type: "undislike" }, { event_type: "like" }]
        : [{ event_type: "like" }];
    submitSequence(selectedClip, actions, "like", currentReaction, "Like saved.");
  }, [selectedClip, entryFor, submitSequence]);

  const openDislike = useCallback(() => {
    if (!selectedClip || selectedClip.status !== "ready" || entryFor(selectedClip).saving) return;
    const currentReaction = entryFor(selectedClip).reaction;
    if (currentReaction === "dislike") {
      submitSequence(selectedClip, [{ event_type: "undislike" }], null, "dislike", "Dislike removed.");
      return;
    }
    previewRef.current?.pause();
    setReasonTarget(selectedClip);
    setReasonCodes([]);
    setReasonNote("");
  }, [selectedClip, entryFor, submitSequence]);

  const cancelDislike = useCallback(() => {
    setReasonTarget(null);
    setReasonCodes([]);
    setReasonNote("");
  }, []);

  const confirmDislike = useCallback(() => {
    if (!reasonTarget) return;
    const previous = entryFor(reasonTarget).reaction;
    const note = reasonNote.trim().slice(0, 250);
    const codes = [...reasonCodes];
    if (note && !codes.includes("other")) codes.push("other");
    const payload: FeedbackAction = {
      event_type: "dislike",
      ...(codes.length ? { reason_codes: codes } : {}),
      ...(note ? { reason_other_text: note } : {}),
    };
    const actions: FeedbackAction[] =
      previous === "like" ? [{ event_type: "undislike" }, payload] : [payload];
    submitSequence(reasonTarget, actions, "dislike", previous, "Dislike saved.");
    cancelDislike();
  }, [reasonTarget, entryFor, reasonNote, reasonCodes, submitSequence, cancelDislike]);

  const toggleRating = useCallback(
    (value: number) => {
      if (!selectedClip) return;
      const key = clipKey(selectedClip.taskId, selectedClip.clipId);
      updateFeedback(key, (current) => ({
        rating: current.rating === value ? 0 : value,
      }));
      setAnnouncement(`Session-only rating set to ${value} of 5.`);
    },
    [selectedClip, updateFeedback],
  );

  const handleApprove = useCallback(() => {
    if (!selectedClip || selectedClip.status !== "ready") return;
    const key = clipKey(selectedClip.taskId, selectedClip.clipId);
    setApprovedKeys((current) => {
      const next = new Set(current);
      next.add(key);
      return next;
    });
    setAnnouncement("Approved for this session. Preparing the download.");
    void download.download(selectedClip.clipId);
  }, [selectedClip, download]);

  const handlePreviewDownload = useCallback(() => {
    if (!selectedClip || selectedClip.status !== "ready") return;
    void download.download(selectedClip.clipId);
  }, [selectedClip, download]);

  const copyCaption = useCallback(async () => {
    if (!selectedClip) return;
    const value = [selectedClip.viralTitle, selectedClip.caption, selectedClip.hashtags]
      .filter(Boolean)
      .join("\n\n");
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      setAnnouncement("Caption copied.");
    } catch {
      setAnnouncement("Could not copy the caption.");
    }
  }, [selectedClip]);

  const handleSelectAll = useCallback(
    (checked: boolean) => {
      if (!selectedProject) return;
      setSelectedKeys((current) => {
        const next = new Set(current);
        for (const key of visibleKeys) {
          if (checked) next.add(key);
          else next.delete(key);
        }
        return next;
      });
    },
    [selectedProject, visibleKeys],
  );

  const toggleSelect = useCallback((clip: StudioClip, checked: boolean) => {
    if (!selectedProject) return;
    const key = clipKey(selectedProject.taskId, clip.clipId);
    setSelectedKeys((current) => {
      const next = new Set(current);
      if (checked) next.add(key);
      else next.delete(key);
      return next;
    });
  }, [selectedProject]);

  const handleBatchDownload = useCallback(async () => {
    if (!eligibleSelected.length || batchNotice.busy) return;
    setBatchNotice({ busy: true, message: null, error: false });
    let started = 0;
    try {
      for (const { clip } of eligibleSelected) {
        await startClipDownload(clip.clipId);
        recordDownload(clip.clipId);
        started += 1;
        await new Promise((resolve) => window.setTimeout(resolve, 350));
      }
      setBatchNotice({
        busy: false,
        message: `Download started for ${started} ${started === 1 ? "clip" : "clips"}.`,
        error: false,
      });
      setAnnouncement(`Download started for ${started} ${started === 1 ? "clip" : "clips"}.`);
    } catch (reason) {
      setBatchNotice({
        busy: false,
        message: `Downloaded ${started} ${started === 1 ? "clip" : "clips"} before the link failed. ${describeDownloadError(reason)}`,
        error: true,
      });
      setAnnouncement("A batch download stopped because a signed link failed.");
    }
  }, [eligibleSelected, batchNotice.busy, recordDownload]);

  const handleProjectChange = (taskId: string) => {
    setFilter("all");
    studio.selectProject(taskId);
    previewRef.current?.pause();
  };

  const refreshError = studio.status === "ready" ? studio.error : null;

  if (studio.status === "idle" || studio.status === "loading") {
    return <StudioSkeleton label="Loading your clip vault" />;
  }

  if (studio.status === "error") {
    return (
      <section className={styles.studio} aria-labelledby="studio-title">
        <header className={styles.projectHeader}>
          <div className={styles.brandGroup}>
            <span className={styles.brand}>RelatiV</span>
            <span className={styles.headerDivider} aria-hidden="true" />
            <h1 id="studio-title" className={styles.studioTitle}>Clip Studio</h1>
          </div>
          <Link href="/dashboard" className={styles.headerLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            Dashboard
          </Link>
        </header>
        <div className={styles.statusPane}>
          <div className={styles.statusCard} role="alert">
            <CircleAlert size={24} aria-hidden="true" />
            <h2>{studio.error?.kind === "session" ? "Session expired" : "Could not load your vault"}</h2>
            <p>{studio.error?.message ?? "The vault didn't answer."}</p>
            <div className={styles.gateActions}>
              <button type="button" className={styles.primaryButton} onClick={studio.reload}>
                <RefreshCw size={15} aria-hidden="true" />
                Try again
              </button>
              {studio.error?.kind === "session" && (
                <Link href={loginHref} className={styles.secondaryButton}>
                  Sign in
                </Link>
              )}
            </div>
          </div>
        </div>
      </section>
    );
  }

  if (studio.status === "empty") {
    return (
      <section className={styles.studio} aria-labelledby="studio-title">
        <header className={styles.projectHeader}>
          <div className={styles.brandGroup}>
            <span className={styles.brand}>RelatiV</span>
            <span className={styles.headerDivider} aria-hidden="true" />
            <h1 id="studio-title" className={styles.studioTitle}>Clip Studio</h1>
          </div>
          <Link href="/dashboard" className={styles.headerLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            Dashboard
          </Link>
        </header>
        <div className={styles.statusPane}>
          <div className={styles.statusCard}>
            <Film size={26} aria-hidden="true" />
            <h2>No clips in your vault yet</h2>
            <p>
              Rendered clips appear here after a batch finishes. Start an intake from the
              dashboard, then come back to review and ship the cuts.
            </p>
            <div className={styles.gateActions}>
              <Link href="/dashboard" className={styles.primaryButton}>
                Add a source video
              </Link>
            </div>
          </div>
        </div>
      </section>
    );
  }

  if (!selectedProject) {
    return <StudioSkeleton label="Choosing a project" />;
  }

  const title = selectedClip ? clipTitle(selectedClip) : selectedProject.title;
  const storyScore = selectedClip?.storyScore ?? null;
  const hook = selectedClip ? spokenHook(selectedClip) : "";
  const zeroMatches = Boolean(selectedProject.clips.length) && !visibleClips.length;
  const readyCount = selectedProject.clips.filter((clip) => clip.status === "ready").length;

  return (
    <section className={styles.studio} aria-labelledby="studio-title">
      <p className={styles.srOnly} role="status" aria-live="polite">
        {announcement}
      </p>

      <header className={styles.projectHeader}>
        <div className={styles.brandGroup}>
          <span className={styles.brand}>RelatiV</span>
          <span className={styles.headerDivider} aria-hidden="true" />
          <h1 id="studio-title" className={styles.studioTitle}>Clip Studio</h1>
        </div>

        <div className={styles.projectControl}>
          <label htmlFor="studio-project" className={styles.srOnly}>Project</label>
          <select
            id="studio-project"
            className={styles.projectSelect}
            value={studio.selection?.taskId ?? ""}
            onChange={(event) => handleProjectChange(event.target.value)}
            disabled={!studio.projects.length}
          >
            {!studio.projects.length && <option value="">No projects</option>}
            {studio.projects.map((project) => (
              <option key={project.taskId} value={project.taskId}>
                {project.title} — {projectForStatus(project)}
              </option>
            ))}
          </select>
          {studio.refreshing && <span className={styles.refreshLabel} role="status">Refreshing…</span>}
        </div>

        <div className={styles.headerActions}>
          <span className={styles.headerCount}>
            {readyCount} ready / {selectedProject.clips.length}
          </span>
          <Link href="/dashboard" className={styles.headerLink}>
            <ArrowLeft size={15} aria-hidden="true" />
            Dashboard
          </Link>
          <button
            type="button"
            className={styles.headerButton}
            onClick={() => {
              previewRef.current?.pause();
              setShortcutsOpen(true);
            }}
            aria-haspopup="dialog"
          >
            <Keyboard size={15} aria-hidden="true" />
            Shortcuts
          </button>
        </div>
      </header>

      {refreshError && (
        <div className={styles.banner} role="status">
          <span>Couldn&apos;t refresh the vault. Showing the last confirmed clips.</span>
          <button type="button" className={styles.bannerButton} onClick={studio.reload}>
            Retry
          </button>
        </div>
      )}

      <div className={styles.workspace}>
        <ClipRail
          project={selectedProject}
          visibleClips={visibleClips}
          selectedClip={selectedClip}
          filter={filter}
          filterCounts={filterCounts}
          selectedKeys={selectedKeys}
          onFilter={changeFilter}
          onSelect={selectClip}
          onToggleSelect={toggleSelect}
          onSelectAll={handleSelectAll}
          selectAllRef={selectAllRef}
          allVisibleSelected={allVisibleSelected}
          someVisibleSelected={someVisibleSelected}
          registerRow={registerRow}
        />

        <section className={styles.center} aria-label="Preview and transcript">
          {studio.taskError && (
            <div className={styles.banner} role="status">
              <span>Progress updates paused: {studio.taskError.message}</span>
              {studio.taskError.kind === "session" ? (
                <Link href={loginHref} className={styles.bannerButton}>
                  Sign in
                </Link>
              ) : (
                <button type="button" className={styles.bannerButton} onClick={studio.retryTask}>
                  Retry updates
                </button>
              )}
            </div>
          )}

          {zeroMatches ? (
            <div className={styles.blankPanel}>
              <h2>No matching clips</h2>
              <p>No clip in this project matches the current filter.</p>
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={() => changeFilter("all")}
              >
                Show all clips
              </button>
            </div>
          ) : !selectedClip ? (
            <div className={styles.blankPanel}>
              <h2>
                {selectedProject.status === "processing"
                  ? "Rendering the batch"
                  : selectedProject.status === "failed"
                    ? "This batch failed"
                    : selectedProject.clips.length === 0
                      ? "No clips in this project"
                      : "No clip selected"}
              </h2>
              <p>
                {selectedProject.status === "processing"
                  ? "The first rendered clip will appear here automatically."
                  : selectedProject.status === "failed"
                    ? "No playable clips were returned. Open the dashboard to review or retry the batch."
                    : selectedProject.clips.length === 0
                      ? "This project returned no rendered clips."
                      : "Choose a clip from the batch to review it."}
              </p>
              {selectedProject.status === "failed" && (
                <Link href="/dashboard" className={styles.secondaryButton}>
                  Open dashboard
                </Link>
              )}
              {selectedProject.status === "processing" && <ProgressSummary project={selectedProject} live />}
            </div>
          ) : selectedClip.status === "processing" ? (
            <div className={styles.blankPanel}>
              <h2>{title}</h2>
              <p>This clip is still rendering. It has no approve or download action yet.</p>
              <ProgressSummary project={selectedProject} />
            </div>
          ) : selectedClip.status === "failed" ? (
            <div className={styles.blankPanel}>
              <h2>{title}</h2>
              <p role="alert">
                This cut failed to render. Its source and the rest of the batch are unchanged.
              </p>
              <Link href="/dashboard" className={styles.secondaryButton}>
                Open dashboard to retry
              </Link>
            </div>
          ) : (
            <>
              <div className={styles.centerTop}>
                <div className={styles.viewSwitch} role="group" aria-label="Preview mode">
                  <button
                    type="button"
                    className={styles.switchButton}
                    disabled
                    title="The uncaptioned source isn't available in this read-only workspace."
                  >
                    Clean
                  </button>
                  <button
                    type="button"
                    className={`${styles.switchButton} ${styles.switchActive}`}
                    aria-pressed="true"
                  >
                    Edited
                  </button>
                </div>
                <button
                  type="button"
                  className={`${styles.outlineButton} ${safeZones ? styles.outlineActive : ""}`}
                  aria-pressed={safeZones}
                  onClick={() => setSafeZones((value) => !value)}
                >
                  Safe zones
                </button>
              </div>

              {selectedProject.status === "failed" && (
                <p className={styles.banner} role="status">
                  This batch stopped early. Clips that finished rendering are still available.
                </p>
              )}
              {selectedProject.status === "processing" && (
                <p className={styles.mutedText} role="status">
                  More clips are still rendering. This finished cut is ready to review.
                </p>
              )}

              <StudioPreview
                key={selectedClip.clipId}
                ref={previewRef}
                clip={selectedClip}
                ready={clipIsReady}
                safeZones={safeZones}
                onPlayingChange={handlePlayingChange}
                onTimeChange={handleTimeChange}
                onDownload={handlePreviewDownload}
                downloading={Boolean(downloading)}
                downloadMessage={downloadFailed ? selectedDownload?.message ?? null : null}
                downloadFailed={downloadFailed}
              />

              <div className={styles.transportRow}>
                <span className={styles.timecode}>{formatTime(currentTime)}</span>
                <div className={styles.transport}>
                  <button
                    type="button"
                    className={styles.transportButton}
                    onClick={() => step(-1)}
                    disabled={atStart}
                    aria-label="Previous clip (J)"
                  >
                    <ChevronLeft size={18} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className={styles.playButton}
                    onClick={togglePlayback}
                    aria-label={playing ? "Pause (Space)" : "Play (Space)"}
                    disabled={!clipIsReady}
                  >
                    {playing ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
                  </button>
                  <button
                    type="button"
                    className={styles.transportButton}
                    onClick={() => step(1)}
                    disabled={atEnd}
                    aria-label="Next clip (K)"
                  >
                    <ChevronRight size={18} aria-hidden="true" />
                  </button>
                </div>
                <span className={styles.timecode}>{formatTime(timelineDuration)}</span>
              </div>

              <div className={styles.timeline}>
                <input
                  className={styles.timelineRange}
                  type="range"
                  min={0}
                  max={Math.max(timelineDuration, 0.1)}
                  step={0.1}
                  value={Math.min(currentTime, Math.max(timelineDuration, 0.1))}
                  disabled={!clipIsReady || timelineDuration <= 0}
                  onChange={(event) => seekOutput(Number(event.target.value))}
                  aria-label="Seek within the selected clip"
                  aria-valuetext={`${formatTime(currentTime)} of ${formatTime(timelineDuration)}`}
                />
                <div className={styles.timelineLabels}>
                  <span>Source in {formatTime(selectedClip.start)}</span>
                  <span className={styles.timelineSelected}>
                    {formatTime(selectedClip.start)} – {formatTime(selectedClip.end)}
                  </span>
                  <span>Source out {formatTime(selectedClip.end)}</span>
                </div>
              </div>

              <section className={styles.transcript} aria-labelledby="transcript-heading">
                <div className={styles.transcriptHeader}>
                  <h2 id="transcript-heading">Transcript</h2>
                  <span>Source time</span>
                </div>
                {cues.length ? (
                  <div className={styles.cueList}>
                    {cues.map((cue, index) => (
                      <button
                        key={cue.id}
                        type="button"
                        className={`${styles.cue} ${index === currentCueIndex ? styles.cueCurrent : ""}`}
                        aria-current={index === currentCueIndex ? "true" : undefined}
                        aria-label={`Seek to ${formatTime(cue.start)}: ${cue.text}`}
                        onClick={() => seekSource(cue.start)}
                      >
                        <time>{formatTime(cue.start)}</time>
                        <span>{cue.text}</span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className={styles.mutedText}>No timed transcript was returned for this clip.</p>
                )}
              </section>
            </>
          )}
        </section>

        <aside className={styles.inspector} aria-label="Clip decision">
          <div className={styles.inspectorTop}>
            <p className={styles.eyebrow}>{selectedClip ? "Selected cut" : "Project"}</p>
            <div className={styles.inspectorTitleRow}>
              <h2>{title}</h2>
              {selectedIndex >= 0 && (
                <span className={styles.clipCounter}>
                  {String(selectedIndex + 1).padStart(2, "0")} / {String(selectedProject.clips.length).padStart(2, "0")}
                </span>
              )}
            </div>
          </div>

          {selectedClip && (
            <>
              <section className={styles.hookBlock} aria-labelledby="hook-heading">
                <h3 id="hook-heading">Opening hook</h3>
                {hook ? (
                  <blockquote>“{hook}”</blockquote>
                ) : (
                  <p className={styles.mutedText}>No spoken line was returned for this clip.</p>
                )}
              </section>

              <div className={styles.metrics}>
                <div className={styles.metric}>
                  <span>Story score</span>
                  {storyScore !== null ? (
                    <strong className={styles.scoreValue}>
                      {formatScore(storyScore)}
                      <small> / 100</small>
                    </strong>
                  ) : (
                    <strong className={styles.unavailable}>Unavailable</strong>
                  )}
                </div>
                <div className={styles.metric}>
                  <span>Selected span</span>
                  <strong className={styles.spanValue}>
                    {formatTime(selectedClip.start)} – {formatTime(selectedClip.end)}
                  </strong>
                </div>
              </div>

              {selectedClip.hashtags && (
                <p className={styles.hashtags}>{selectedClip.hashtags}</p>
              )}

              {selectedClip.status === "ready" ? (
                <>
                  <FeedbackControls
                    entry={selectedEntry}
                    onLike={handleLike}
                    onDislike={openDislike}
                    onRate={toggleRating}
                    loginHref={loginHref}
                  />

                  <div className={styles.actions}>
                    <button
                      type="button"
                      className={styles.primaryButton}
                      onClick={handleApprove}
                      disabled={Boolean(downloading)}
                    >
                      {downloading ? (
                        <span className={styles.spinner} aria-hidden="true" />
                      ) : (
                        <Check size={16} aria-hidden="true" />
                      )}
                      {downloading
                        ? "Preparing download…"
                        : approved
                          ? "Download again"
                          : "Approve & download"}
                    </button>
                    <button
                      type="button"
                      className={styles.secondaryButton}
                      onClick={() => void copyCaption()}
                      disabled={!selectedClip.caption && !selectedClip.viralTitle && !selectedClip.hashtags}
                    >
                      <Copy size={15} aria-hidden="true" />
                      Copy caption
                    </button>
                  </div>

                  {approved && (
                    <p className={styles.helperText}>
                      Approved for this session. The download uses a fresh signed link.
                    </p>
                  )}
                  {selectedDownload?.message && (
                    <p
                      className={downloadFailed ? styles.errorText : styles.feedbackMessage}
                      role={downloadFailed ? "alert" : "status"}
                    >
                      {selectedDownload.message}
                    </p>
                  )}
                  <p className={styles.helperText}>
                    Feedback posts to this clip. Approval and downloads are separate from feedback.
                  </p>
                </>
              ) : selectedClip.status === "processing" ? (
                <section className={styles.statusBlock} aria-labelledby="inspector-processing">
                  <h3 id="inspector-processing">Still rendering</h3>
                  <p>Approve and download appear only after this clip is rendered.</p>
                  <ProgressSummary project={selectedProject} live />
                </section>
              ) : (
                <section className={styles.statusBlock} aria-labelledby="inspector-failed">
                  <h3 id="inspector-failed">Render failed</h3>
                  <p>This cut has no playable media. Open the dashboard to retry the batch.</p>
                  <Link href="/dashboard" className={styles.secondaryButton}>
                    Open dashboard
                  </Link>
                </section>
              )}
            </>
          )}

          {!selectedClip && (
            <p className={styles.mutedText}>
              Select a rendered clip from the batch to review its actual story score and hook.
            </p>
          )}
        </aside>
      </div>

      <footer className={styles.batchBar} aria-label="Batch actions">
        <div className={styles.batchSummary}>
          <strong>{selectedClips.length} selected</strong>
          <span>{eligibleSelected.length} ready to download</span>
          {selectedClips.length > 0 && (
            <button
              type="button"
              className={styles.textButton}
              onClick={() => setSelectedKeys(new Set())}
            >
              Clear
            </button>
          )}
        </div>
        <div className={styles.batchActions}>
          {batchNotice.message && (
            <p
              className={batchNotice.error ? styles.errorText : styles.feedbackMessage}
              role={batchNotice.error ? "alert" : "status"}
            >
              {batchNotice.message}
            </p>
          )}
          <button
            type="button"
            className={styles.secondaryButton}
            onClick={() => void handleBatchDownload()}
            disabled={!eligibleSelected.length || batchNotice.busy}
            title={
              eligibleSelected.length
                ? "Download every selected ready clip"
                : "Select at least one ready clip"
            }
          >
            {batchNotice.busy ? (
              <span className={styles.spinner} aria-hidden="true" />
            ) : (
              <Download size={15} aria-hidden="true" />
            )}
            Download selected ({eligibleSelected.length})
          </button>
        </div>
      </footer>

      <StudioDialog
        open={shortcutsOpen}
        labelledBy="shortcuts-title"
        onClose={() => setShortcutsOpen(false)}
      >
        <h2 id="shortcuts-title">Keyboard shortcuts</h2>
        <dl className={styles.shortcutList}>
          <div><dt>Space</dt><dd>Play or pause</dd></div>
          <div><dt>J / K</dt><dd>Previous or next visible clip</dd></div>
          <div><dt>1–5</dt><dd>Set the session-only pass-to-keep rating</dd></div>
          <div><dt>Esc</dt><dd>Close a dialog</dd></div>
        </dl>
        <p className={styles.helperText}>
          Shortcuts are ignored while typing, using form controls or when a dialog is open.
        </p>
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondaryButton} onClick={() => setShortcutsOpen(false)}>
            Close
          </button>
        </div>
      </StudioDialog>

      <StudioDialog
        open={Boolean(reasonTarget)}
        labelledBy="dislike-title"
        onClose={cancelDislike}
      >
        <h2 id="dislike-title">What missed the mark?</h2>
        <p className={styles.helperText}>
          Reasons are optional. Cancel keeps your previous reaction.
        </p>
        <div className={styles.reasonList} role="group" aria-label="Dislike reasons">
          {REASON_OPTIONS.map((option) => (
            <label key={option.code} className={styles.reasonLabel}>
              <input
                type="checkbox"
                checked={reasonCodes.includes(option.code)}
                onChange={(event) => {
                  setReasonCodes((current) => {
                    if (event.target.checked) return [...current, option.code];
                    return current.filter((code) => code !== option.code);
                  });
                }}
              />
              {option.label}
            </label>
          ))}
        </div>
        <label htmlFor="dislike-note" className={styles.dialogLabel}>
          Other note (optional)
        </label>
        <textarea
          id="dislike-note"
          className={styles.textarea}
          maxLength={250}
          value={reasonNote}
          onChange={(event) => setReasonNote(event.target.value)}
          placeholder="What should the next cut do differently?"
        />
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondaryButton} onClick={cancelDislike}>
            Cancel
          </button>
          <button type="button" className={styles.primaryButton} onClick={confirmDislike}>
            Save dislike
          </button>
        </div>
      </StudioDialog>
    </section>
  );
}
