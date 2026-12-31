"use client";
import Wave from "./Wave";

import { apiPath } from "@/lib/apiBase";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clapperboard,
  CloudUpload,
  Image as ImageIcon,
  RefreshCw,
  Sparkles,
  Volume2,
} from "lucide-react";
import {
  buildFallbackStoryPlan,
  checkScriptAntiSlop,
  compileStoryboardTimings,
  estimateStoryCost,
  FACELESS_GOALS,
  FACELESS_IMAGE_MODELS,
  FACELESS_NICHES,
  FACELESS_STYLES,
  wordList,
  type FacelessEndingType,
  type FacelessGoal,
  type FacelessImageTier,
  type FacelessNiche,
  type FacelessStoryPlan,
  type FacelessStoryboard,
  type FacelessStyle,
  type KeyframeSpec,
  type StoryboardBeat,
} from "./faceless-story";
import type { Shot } from "./cut";
import { importIllustration, importVoice } from "./faceless-local";
import { defaultMix } from "./sound";
import { local, type Draft } from "./storage";
import { projectTypes, type ProjectType, type Taste } from "./taste";
import css from "./FacelessMaker.module.css";

const VOICES = [
  "bram",
  "nadine",
  "tabitha",
  "gareth",
  "noelle",
  "meredith",
  "sabrina",
  "lucian",
  "weston",
  "vincent",
] as const;

const STYLE_ORDER: FacelessStyle[] = [
  "noir_thriller",
  "cutaway_explainer",
  "editorial_collage",
  "xperiment_diary",
];

const TIER_ORDER: FacelessImageTier[] = ["standard", "budget", "byo"];

const DEFAULT_KEYFRAME_COUNT = 6;
const IMAGE_BATCH_SIZE = 2;

type FrameMetaMap = NonNullable<FacelessStoryboard["frameMeta"]>;

type ImageApiResponse = {
  frameId: string;
  dataUrl: string;
  mimeType: string;
  model: string;
  promptHash?: string;
  costUsd: number;
  cached: boolean;
  fallback: boolean;
  reason?: string;
};

type CachedNarration = {
  key: string;
  file: File;
  wordStarts: number[];
  provider: string;
  duration: number;
};

type CloudJobStatus = {
  jobId: string;
  status: string;
  creditsReserved?: number;
};

function formatCloudStatus(status: string): string {
  const clean = status.trim().toLowerCase();
  if (!clean) return "Queued";
  return clean.charAt(0).toUpperCase() + clean.slice(1).replace(/_/g, " ");
}

function defaultInputMode(initial: string): "script" | "topic" {
  return wordList(initial).length >= 4 ? "script" : "topic";
}

function formatUsd(amount: number): string {
  if (amount <= 0) return "$0";
  if (amount < 0.01) return `$${amount.toFixed(4)}`;
  return `$${amount.toFixed(2)}`;
}

function syncEditedScriptToBeats(
  beats: StoryboardBeat[],
  script: string,
): StoryboardBeat[] {
  const originalWords = beats.flatMap((b) => wordList(b.text));
  const editedWords = wordList(script);
  if (!beats.length || !editedWords.length) return beats;
  if (
    originalWords.length === editedWords.length &&
    originalWords.every((w, i) => w === editedWords[i])
  ) {
    return beats;
  }

  if (editedWords.length <= beats.length) {
    return beats.slice(0, editedWords.length).map((beat, idx) => ({
      ...beat,
      text: editedWords[idx],
    }));
  }

  const totalOrig = originalWords.length || 1;
  let cursor = 0;
  return beats
    .map((beat, idx) => {
      const remainingBeats = beats.length - idx;
      const remainingWords = editedWords.length - cursor;
      const share = Math.max(
        1,
        Math.round((wordList(beat.text).length / totalOrig) * editedWords.length),
      );
      const take =
        idx === beats.length - 1
          ? remainingWords
          : Math.max(1, Math.min(share, remainingWords - (remainingBeats - 1)));
      const nextSlice = editedWords.slice(cursor, cursor + take);
      cursor += nextSlice.length;
      return {
        ...beat,
        text: nextSlice.join(" "),
      };
    })
    .filter((beat) => beat.text.length > 0);
}

async function decodeNarration(
  file: File,
  signal: AbortSignal,
): Promise<number> {
  try {
    if (typeof OfflineAudioContext === "undefined") {
      throw Error("OfflineAudioContext unavailable");
    }
    const bytes = await file.arrayBuffer();
    signal.throwIfAborted();
    const audio = await new OfflineAudioContext(1, 1, 44100).decodeAudioData(
      bytes,
    );
    return audio.duration;
  } catch (err) {
    signal.throwIfAborted();
    throw Error(
      "Could not decode the narrated audio in this browser. Retry or try another voice.",
      { cause: err },
    );
  }
}

function isValidStoryPlan(value: unknown): value is FacelessStoryPlan {
  if (!value || typeof value !== "object") return false;
  const obj = value as Record<string, unknown>;
  return (
    typeof obj.script === "string" &&
    obj.script.trim().length > 0 &&
    typeof obj.title === "string" &&
    Array.isArray(obj.keyframes) &&
    obj.keyframes.length > 0 &&
    Array.isArray(obj.beats) &&
    obj.beats.length > 0 &&
    typeof obj.visualBible === "object" &&
    obj.visualBible !== null
  );
}

export default function FilmMaker({
  owner,
  initial,
  back,
  finish,
}: {
  owner: string;
  initial: string;
  back: () => void;
  finish: (draft: Draft, file: File) => Promise<void>;
}) {
  // Step 1 state
  const [style, setStyle] = useState<FacelessStyle>("noir_thriller");
  const [niche, setNiche] = useState<FacelessNiche>(
    FACELESS_STYLES.noir_thriller.defaultNiche,
  );
  const [goal, setGoal] = useState<FacelessGoal>("max_views");
  const [endingType, setEndingType] = useState<FacelessEndingType>(
    FACELESS_STYLES.noir_thriller.defaultEnding,
  );
  const [partNumber, setPartNumber] = useState<number>(1);
  const [previousChoice, setPreviousChoice] = useState<string>("");
  const [imageTier, setImageTier] = useState<FacelessImageTier>("standard");
  const [projectType, setProjectType] = useState<ProjectType>("general");
  const [inputMode, setInputMode] = useState<"script" | "topic">(() =>
    defaultInputMode(initial),
  );
  const [topic, setTopic] = useState(() =>
    defaultInputMode(initial) === "topic" ? initial : "",
  );
  const [rawScript, setRawScript] = useState(() =>
    defaultInputMode(initial) === "script" ? initial : "",
  );

  // Step 2 state
  const [plan, setPlan] = useState<FacelessStoryPlan | null>(null);
  const [editedTitle, setEditedTitle] = useState("");
  const [editedScript, setEditedScript] = useState("");
  const [frames, setFrames] = useState<Record<string, string>>({});
  const [frameMeta, setFrameMeta] = useState<FrameMetaMap>({});
  const [busyFrames, setBusyFrames] = useState<Record<string, boolean>>({});
  const [frameErrors, setFrameErrors] = useState<Record<string, string>>({});
  const [canPreviewImages, setCanPreviewImages] = useState(false);
  const [redrawCount, setRedrawCount] = useState(0);
  const [voice, setVoice] = useState<string>("bram");

  const [recording, setRecording] = useState<File | null>(null);
  const hasLocalMedia = !!recording || Object.values(frameMeta).some((f) => f.model === "local");

  // Status / errors
  const [phase, setPhase] = useState("");
  const [error, setError] = useState("");
  const [canUseOffline, setCanUseOffline] = useState(false);

  // Optional Cloud Render queue state (secondary to $0 browser export)
  const [cloudJob, setCloudJob] = useState<CloudJobStatus | null>(null);
  const [cloudBusy, setCloudBusy] = useState(false);
  const [cloudNotice, setCloudNotice] = useState("");

  const ctrl = useRef<AbortController | null>(null);
  const submission = useRef<{ payload: string; key: string } | null>(null);
  const cachedAudio = useRef<CachedNarration | null>(null);

  useEffect(() => () => ctrl.current?.abort(), []);

  const setupEstimate = useMemo(
    () =>
      estimateStoryCost({
        imageTier,
        keyframeCount: plan?.keyframes.length ?? DEFAULT_KEYFRAME_COUNT,
        redraws: redrawCount,
      }),
    [imageTier, plan?.keyframes.length, redrawCount],
  );

  const quality = useMemo(
    () => checkScriptAntiSlop(editedScript),
    [editedScript],
  );

  const busyAnyFrame = useMemo(
    () => Object.values(busyFrames).some(Boolean),
    [busyFrames],
  );

  const readyFrameCount = useMemo(
    () => (plan ? plan.keyframes.filter((k) => Boolean(frames[k.id])).length : 0),
    [plan, frames],
  );

  const scriptWords = wordList(rawScript).length;
  const validStep1 =
    inputMode === "script"
      ? scriptWords >= 4 && scriptWords <= 360 && rawScript.length <= 3200
      : Boolean(topic.trim()) && topic.length <= 500;

  function selectStyle(nextStyle: FacelessStyle) {
    setStyle(nextStyle);
    const preset = FACELESS_STYLES[nextStyle];
    setNiche(preset.defaultNiche);
    setEndingType(preset.defaultEnding);
  }

  function applyPlan(nextPlan: FacelessStoryPlan) {
    submission.current = null;
    setPlan(nextPlan);
    setEditedTitle(nextPlan.title);
    setEditedScript(nextPlan.script);
    setRecording(null);
    setFrames({});
    setFrameMeta({});
    setBusyFrames({});
    setFrameErrors({});
    setRedrawCount(0);
    setError("");
    setCanUseOffline(false);
    setCloudJob(null);
    setCloudNotice("");
    cachedAudio.current = null;
  }

  async function writeStory() {
    if (phase || !validStep1) return;
    const controller = new AbortController();
    ctrl.current = controller;
    const { signal } = controller;
    setError("");
    setCanUseOffline(false);
    setPhase("Writing your story & storyboard…");

    try {
      const taste = await local<Taste | undefined>(owner, "readonly", (s) =>
        s.get("taste"),
      ).catch(() => ({ enabled: false }));
      signal.throwIfAborted();

      const res = await fetch("/api/edit/faceless", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "story",
          topic: inputMode === "topic" ? topic.trim() : "",
          script: inputMode === "script" ? rawScript.trim() : "",
          style,
          niche,
          goal,
          endingType,
          partNumber: Math.max(1, Math.min(99, partNumber || 1)),
          previousChoice: previousChoice.trim() || undefined,
          imageTier,
          keyframeCount: DEFAULT_KEYFRAME_COUNT,
          projectType,
          learn: taste?.enabled !== false,
        }),
        signal: AbortSignal.any([signal, AbortSignal.timeout(125000)]),
      });

      const data = (await res.json().catch(() => null)) as
        | (FacelessStoryPlan & { error?: unknown })
        | null;
      signal.throwIfAborted();

      if (!res.ok) {
        const message =
          typeof data?.error === "string" && data.error.trim()
            ? data.error
            : "Could not write the story right now. Try again or use an offline draft.";
        throw Error(message);
      }

      if (!isValidStoryPlan(data)) {
        throw Error(
          "Story response was incomplete. Retry or use an offline draft.",
        );
      }

      setCanPreviewImages(res.headers.get("X-Riv-Image-Previews") === "enabled");
      applyPlan(data);
    } catch (e) {
      if (!signal.aborted) {
        const msg =
          e instanceof Error && e.name === "TimeoutError"
            ? "Story generation took too long. Retry or use an offline draft."
            : e instanceof Error && e.message
              ? e.message
              : "Story generation failed.";
        setError(msg);
        setCanUseOffline(true);
      }
    } finally {
      if (ctrl.current === controller) {
        ctrl.current = null;
        setPhase("");
      }
    }
  }

  function useOfflineDraft() {
    const fallback = buildFallbackStoryPlan({
      topic: inputMode === "topic" ? topic.trim() : undefined,
      script: inputMode === "script" ? rawScript.trim() : undefined,
      style,
      niche,
      goal,
      endingType,
      partNumber: Math.max(1, Math.min(99, partNumber || 1)),
      previousChoice: previousChoice.trim() || undefined,
      imageTier,
      keyframeCount: DEFAULT_KEYFRAME_COUNT,
      reason: "Offline story draft ready for editing",
    });
    setCanPreviewImages(false);
    applyPlan(fallback);
  }

  async function requestFrameImage(
    activePlan: FacelessStoryPlan,
    kf: KeyframeSpec,
    forceRefresh: boolean,
    signal: AbortSignal,
  ) {
    const tierInfo = FACELESS_IMAGE_MODELS[imageTier];
    const res = await fetch("/api/edit/faceless/images", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        frameId: kf.id,
        prompt: kf.prompt,
        visualBible: activePlan.visualBible,
        model: tierInfo.id,
        imageTier,
        forceRefresh,
      }),
      signal: AbortSignal.any([signal, AbortSignal.timeout(90000)]),
    });
    const data = (await res.json().catch(() => null)) as
      | (ImageApiResponse & { error?: unknown })
      | null;
    signal.throwIfAborted();
    if (!res.ok) {
      const msg =
        typeof data?.error === "string" && data.error.trim()
          ? data.error
          : `Failed to generate ${kf.label}.`;
      throw Error(msg);
    }
    if (!data || typeof data.dataUrl !== "string" || !data.dataUrl.startsWith("data:image/")) {
      throw Error(data?.reason || `No image returned for ${kf.label}.`);
    }
    return data;
  }

  async function addStills(files: File[], start = 0) {
    if (!plan || !files.length || ctrl.current || phase) return;
    if (files.length > plan.keyframes.length - start) {
      setError("Choose at most " + (plan.keyframes.length - start) + " illustrations.");
      return;
    }
    const controller = new AbortController();
    ctrl.current = controller;
    setError("");
    const next: Record<string, string> = {};
    const meta: FrameMetaMap = {};
    const cleared: Record<string, string> = {};
    try {
      for (const [n, file] of files.entries()) {
        setPhase("Preparing illustration " + (n + 1) + " of " + files.length + "…");
        const id = plan.keyframes[start + n].id;
        next[id] = await importIllustration(file, controller.signal);
        meta[id] = { model: "local", costUsd: 0, cached: false, fallback: false };
        cleared[id] = "";
      }
      controller.signal.throwIfAborted();
      setFrames(prev => ({ ...prev, ...next }));
      setFrameMeta(prev => ({ ...prev, ...meta }));
      setFrameErrors(prev => ({ ...prev, ...cleared }));
    } catch (e) {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : "Could not open the selected illustrations.");
    } finally {
      if (ctrl.current === controller) {
        ctrl.current = null;
        setPhase("");
      }
    }
  }

  async function generateSingleFrame(kf: KeyframeSpec, forceRefresh: boolean) {
    if (!plan || imageTier === "byo" || ctrl.current || phase) return;
    setPhase(`Redrawing ${kf.label}…`);
    const controller = new AbortController();
    ctrl.current = controller;
    setBusyFrames((prev) => ({ ...prev, [kf.id]: true }));
    setFrameErrors((prev) => ({ ...prev, [kf.id]: "" }));
    setError("");

    try {
      const result = await requestFrameImage(
        plan,
        kf,
        forceRefresh,
        controller.signal,
      );
      setFrames((prev) => ({ ...prev, [kf.id]: result.dataUrl }));
      setFrameMeta((prev) => ({
        ...prev,
        [kf.id]: {
          model: result.model,
          costUsd: result.costUsd,
          cached: result.cached,
          fallback: result.fallback,
          promptHash: result.promptHash,
        },
      }));
      if (forceRefresh && !result.cached && !result.fallback) {
        setRedrawCount((n) => n + 1);
      }
    } catch (e) {
      if (!controller.signal.aborted) {
        setFrameErrors((prev) => ({
          ...prev,
          [kf.id]: e instanceof Error ? e.message : "Image generation failed.",
        }));
      }
    } finally {
      setBusyFrames((prev) => ({ ...prev, [kf.id]: false }));
      if (ctrl.current === controller) {
        ctrl.current = null;
        setPhase("");
      }
    }
  }

  async function generateAllVisuals() {
    if (!plan || imageTier === "byo" || ctrl.current || phase || busyAnyFrame) return;
    // Preserve successful previews and manual redraws across retries.
    const queue = plan.keyframes.filter((kf) => !frames[kf.id]);
    if (!queue.length) return;
    const controller = new AbortController();
    ctrl.current = controller;
    const { signal } = controller;
    setError("");
    setPhase(`Generating 2D stills (0/${queue.length})…`);

    let completed = 0;
    try {
      for (let i = 0; i < queue.length; i += IMAGE_BATCH_SIZE) {
        signal.throwIfAborted();
        const batch = queue.slice(i, i + IMAGE_BATCH_SIZE);
        setBusyFrames((prev) => {
          const next = { ...prev };
          for (const kf of batch) next[kf.id] = true;
          return next;
        });
        setFrameErrors((prev) => {
          const next = { ...prev };
          for (const kf of batch) next[kf.id] = "";
          return next;
        });

        await Promise.all(
          batch.map(async (kf) => {
            try {
              const result = await requestFrameImage(plan, kf, false, signal);
              setFrames((prev) => ({ ...prev, [kf.id]: result.dataUrl }));
              setFrameMeta((prev) => ({
                ...prev,
                [kf.id]: {
                  model: result.model,
                  costUsd: result.costUsd,
                  cached: result.cached,
                  fallback: result.fallback,
                  promptHash: result.promptHash,
                },
              }));
            } catch (err) {
              if (!signal.aborted) {
                setFrameErrors((prev) => ({
                  ...prev,
                  [kf.id]:
                    err instanceof Error ? err.message : "Failed to generate frame.",
                }));
              }
            } finally {
              completed += 1;
              setBusyFrames((prev) => ({ ...prev, [kf.id]: false }));
              if (!signal.aborted) {
                setPhase(
                  `Generating 2D stills (${completed}/${queue.length})…`,
                );
              }
            }
          }),
        );
      }
    } catch (e) {
      if (!signal.aborted) {
        setError(
          e instanceof Error ? e.message : "Could not generate all visuals.",
        );
      }
    } finally {
      if (ctrl.current === controller) {
        ctrl.current = null;
        setPhase("");
      }
    }
  }

  async function generateVoiceAndPreview() {
    if (!plan || phase || busyAnyFrame) return;
    const scriptText = editedScript.trim();
    if (wordList(scriptText).length < 4) {
      setError("Keep at least 4 words in the script before recording.");
      return;
    }

    const controller = new AbortController();
    ctrl.current = controller;
    const { signal } = controller;
    setError("");

    try {
      const key = JSON.stringify([scriptText, voice]);
      let audio = cachedAudio.current?.key === key ? cachedAudio.current : null;

      if (recording) {
        setPhase("Preparing your recording…");
        audio = { key, ...await importVoice(recording, signal) };
      } else if (!audio) {
        setPhase("Generating narration voiceover…");
        const res = await fetch("/api/edit/narration", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ script: scriptText, voice }),
          signal: AbortSignal.any([signal, AbortSignal.timeout(125000)]),
        });
        if (!res.ok) {
          const data = (await res.json().catch(() => null)) as {
            error?: unknown;
          } | null;
          throw Error(
            typeof data?.error === "string" && data.error.trim()
              ? data.error
              : "Could not record narration. Retry in a moment.",
          );
        }
        const timingHeader = res.headers.get("X-Riv-Timing-Ms")?.trim() ?? "";
        const provider = res.headers.get("X-Riv-Voice") || "Free narration";
        const safeName =
          (editedTitle.trim() || plan.title || "Faceless")
            .replace(/[^\p{L}\p{N} -]/gu, "")
            .trim()
            .slice(0, 65) || "Faceless";
        const blob = await res.blob();
        signal.throwIfAborted();
        const file = new File([blob], `${safeName}.wav`, { type: "audio/wav" });
        const wordStarts = timingHeader
          ? timingHeader
              .split(",")
              .map((t) => Number(t) / 1000)
              .filter((n) => Number.isFinite(n))
          : [];
        const duration = await decodeNarration(file, signal);
        signal.throwIfAborted();
        audio = { key, file, wordStarts, provider, duration };
        cachedAudio.current = audio;
      }

      const finalTitle = editedTitle.trim() || plan.title;
      const syncedBeats = syncEditedScriptToBeats(plan.beats, scriptText);
      const effectivePlan: FacelessStoryPlan = {
        ...plan,
        title: finalTitle,
        script: scriptText,
        beats: syncedBeats,
        antiSlopIssues: quality.issues,
        costEstimate: estimateStoryCost({
          imageTier,
          keyframeCount: plan.keyframes.length,
          redraws: redrawCount,
        }),
      };

      const timings = compileStoryboardTimings(
        effectivePlan,
        audio.duration,
        audio.wordStarts,
      );
      const allWords = syncedBeats.flatMap((b) => wordList(b.text));
      const aligned =
        audio.wordStarts.length === allWords.length && allWords.length > 0;

      const shots: Shot[] = timings.map((t, idx) => ({
        start: t.start,
        end: t.end,
        zoom: 1,
        muted: false,
        title: "",
        beat: idx,
        beatId: t.beatId,
        reason: t.text.slice(0, 80),
      }));

      const storyboardData: FacelessStoryboard = {
        plan: effectivePlan,
        frames,
        frameMeta,
        wordStarts: audio.wordStarts,
        duration: audio.duration,
        voiceProvider: audio.provider,
      };

      const draft: Draft = {
        id: crypto.randomUUID(),
        name: finalTitle,
        version: 0,
        brief: effectivePlan.winningAngle.slice(0, 500),
        skill: "Faceless",
        projectType,
        history: [shots],
        messages: [],
        mix: defaultMix,
        narration: {
          provider: audio.provider,
          story: effectivePlan.winningAngle,
          look: `${effectivePlan.visualBible.styleName} · ${effectivePlan.visualBible.artDirection.slice(0, 120)}`,
          aligned,
          critic: `Pure-2D storyboard ready (${timings.length} beats, ${Object.keys(frames).length} stills).`,
          issues: quality.issues,
        },
        storyboard: storyboardData,
      };

      setPhase("Saving your storyboard…");
      await finish(draft, audio.file);
    } catch (e) {
      if (!signal.aborted) {
        setError(
          e instanceof Error && e.name === "TimeoutError"
            ? "Voice generation took too long. Retry in a moment."
            : e instanceof Error && e.message
              ? e.message
              : "Unable to create preview.",
        );
      }
    } finally {
      if (ctrl.current === controller) {
        ctrl.current = null;
        setPhase("");
      }
    }
  }

  async function queueCloudRender() {
    if (!plan || phase || busyAnyFrame || cloudBusy || hasLocalMedia) return;
    const effectiveTopic =
      (inputMode === "topic" ? topic.trim() : "") ||
      editedTitle.trim() ||
      plan.title;
    const effectiveScript = editedScript.trim();
    if (quality.wordCount < 4 || quality.wordCount > 360) {
      setCloudNotice("Keep the script between 4 and 360 words before queueing a render.");
      return;
    }
    const imageModel = FACELESS_IMAGE_MODELS[imageTier].id;
    // Cloud renders rebuild the storyboard with 4–7 stills, even when
    // the local storyboard only has three usable frames.
    const keyframeCount = Math.max(4, Math.min(7, plan.keyframes.length));

    setCloudBusy(true);
    setCloudNotice("");

    try {
      const options = {
        topic: effectiveTopic,
        script: effectiveScript,
        style,
        niche,
        goal,
        ending_type: endingType,
        language: plan.language || "en",
        part_number: Math.max(1, Math.min(99, partNumber || 1)),
        previous_choice: previousChoice.trim(),
        image_model: imageModel,
        keyframe_count: keyframeCount,
        include_images: imageTier !== "byo",
        voice,
      };
      // Reuse the key after an ambiguous network failure so a retry cannot
      // reserve credits twice for the same render.
      const payload = JSON.stringify(options);
      if (submission.current?.payload !== payload) {
        submission.current = { payload, key: crypto.randomUUID() };
      }
      const res = await fetch(apiPath("/api/v1/faceless/jobs"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...options, idempotency_key: submission.current.key }),
        signal: AbortSignal.timeout(30_000),
      });
      const data = (await res.json().catch(() => null)) as Record<
        string,
        unknown
      > | null;
      if (!res.ok) {
        const detail =
          typeof data?.detail === "string"
            ? data.detail
            : data?.detail && typeof data.detail === "object" &&
                "message" in data.detail && typeof data.detail.message === "string"
              ? data.detail.message
              : typeof data?.error === "string"
              ? data.error
              : `HTTP ${res.status}`;
        setCloudNotice(
          `Cloud queue unavailable (${detail}). Your $0 browser export is ready right here.`,
        );
        return;
      }

      const jobId =
        typeof data?.job_id === "string" && data.job_id.trim()
          ? data.job_id.trim()
          : typeof data?.id === "string" && data.id.trim()
            ? data.id.trim()
            : "";
      if (!jobId) {
        setCloudNotice("No job ID returned. Retry to check this submission.");
        return;
      }
      const status =
        typeof data?.status === "string" && data.status.trim()
          ? data.status.trim()
          : "queued";
      const rawCredits =
        typeof data?.credits_reserved === "number"
          ? data.credits_reserved
          : typeof data?.creditsReserved === "number"
            ? data.creditsReserved
            : undefined;
      setCloudJob({
        jobId,
        status,
        creditsReserved: rawCredits,
      });
    } catch {
      setCloudNotice(
        "Cloud queue is currently unreachable. Your $0 browser export is ready right here.",
      );
    } finally {
      setCloudBusy(false);
    }
  }

  async function checkCloudJobStatus() {
    if (!cloudJob || cloudBusy) return;
    setCloudBusy(true);
    setCloudNotice("");
    try {
      const res = await fetch(
        apiPath(`/api/v1/faceless/jobs/${encodeURIComponent(cloudJob.jobId)}`),
        { method: "GET", cache: "no-store", signal: AbortSignal.timeout(30_000) },
      );
      const data = (await res.json().catch(() => null)) as Record<
        string,
        unknown
      > | null;
      if (!res.ok) {
        const detail =
          typeof data?.detail === "string"
            ? data.detail
            : typeof data?.error === "string"
              ? data.error
              : `HTTP ${res.status}`;
        setCloudNotice(
          `Could not refresh cloud job (${detail}). Your $0 browser export is still ready right here.`,
        );
        return;
      }
      const nextStatus =
        typeof data?.status === "string" && data.status.trim()
          ? data.status.trim()
          : cloudJob.status;
      const rawCredits =
        typeof data?.credits_reserved === "number"
          ? data.credits_reserved
          : typeof data?.creditsReserved === "number"
            ? data.creditsReserved
            : cloudJob.creditsReserved;
      if (nextStatus === "failed" || nextStatus === "cancelled" || nextStatus === "canceled") {
        submission.current = null;
      }
      setCloudJob({
        jobId: cloudJob.jobId,
        status: nextStatus,
        creditsReserved: rawCredits,
      });
    } catch {
      setCloudNotice(
        "Could not reach cloud queue status. Your $0 browser export is ready right here.",
      );
    } finally {
      setCloudBusy(false);
    }
  }

  return (
    <main className={css.maker}>
      <div className={css.inner}>
        <div className={css.topBar}>
          <button
            type="button"
            className={css.ghostBtn}
            disabled={Boolean(phase) || cloudBusy}
            onClick={() => {
              if (plan) {
                setPlan(null);
                setError("");
                setCanUseOffline(false);
              } else {
                back();
              }
            }}
          >
            <ArrowLeft size={15} aria-hidden="true" />
            {plan ? "Story setup" : "Studio"}
          </button>

          <div className={css.costPill} aria-label="Estimated cost and credits">
            <span>{formatUsd(setupEstimate.totalUsd)} est.</span>
            <span aria-hidden="true">·</span>
            <span>{setupEstimate.credits} cr</span>
          </div>
        </div>

        <header className={css.header}>
          <h1>
            {plan ? "Storyboard, 2D stills & voice" : "Faceless Story Studio"}
          </h1>
          <p>
            {plan
              ? "Review your script and voice. Browser export uses these cards and any stills you preview. Cloud rendering creates a new edit from the script."
              : "Turn an idea or script into a narrated vertical video for Reels, Shorts or TikTok."}
          </p>
        </header>

        {!plan ? (
          <fieldset className={css.formStack} disabled={Boolean(phase)}>
            {/* Visual style */}
            <section className={css.section} aria-labelledby="faceless-style-label">
              <div className={css.sectionHead}>
                <span id="faceless-style-label" className={css.sectionLabel}>
                  Visual style
                </span>
                <span className={css.sectionHint}>
                  Pick a pure-2D look — updates default niche &amp; ending
                </span>
              </div>
              <div className={css.styleGrid}>
                {STYLE_ORDER.map((id) => {
                  const s = FACELESS_STYLES[id];
                  const active = style === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      className={css.cardBtn}
                      aria-pressed={active}
                      onClick={() => selectStyle(id)}
                    >
                      <span className={css.cardTitle}>{s.label}</span>
                      <span className={css.cardShort}>{s.short}</span>
                      <span className={css.cardDesc}>{s.description}</span>
                      <span className={css.swatches} aria-hidden="true">
                        {[
                          s.palette.bg,
                          s.palette.secondary,
                          s.palette.accent,
                          s.palette.highlight,
                        ].map((hex) => (
                          <span
                            key={hex}
                            className={css.swatch}
                            style={{ background: hex }}
                          />
                        ))}
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Niche & Goal */}
            <div className={css.twoCol}>
              <section className={css.section}>
                <span className={css.sectionLabel}>Niche</span>
                <div className={css.chipRow}>
                  {FACELESS_NICHES.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={css.chipBtn}
                      aria-pressed={niche === item.id}
                      onClick={() => setNiche(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </section>

              <section className={css.section}>
                <span className={css.sectionLabel}>Goal</span>
                <div className={css.chipRow}>
                  {FACELESS_GOALS.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={css.chipBtn}
                      aria-pressed={goal === item.id}
                      onClick={() => setGoal(item.id)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </section>
            </div>

            {/* Ending & Series Continuation */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>Ending &amp; series</span>
                <span className={css.sectionHint}>
                  Cliffhanger adds an A vs B comment-vote card at the end
                </span>
              </div>
              <div className={css.chipRow}>
                <button
                  type="button"
                  className={css.chipBtn}
                  aria-pressed={endingType === "cliffhanger_ab"}
                  onClick={() => setEndingType("cliffhanger_ab")}
                >
                  Series Cliffhanger (A vs B)
                </button>
                <button
                  type="button"
                  className={css.chipBtn}
                  aria-pressed={endingType === "standalone_twist"}
                  onClick={() => setEndingType("standalone_twist")}
                >
                  Standalone Twist
                </button>
              </div>
              <div className={css.inlineFields}>
                <label className={`${css.field} ${css.fieldNarrow}`}>
                  Part #
                  <input
                    type="number"
                    min={1}
                    max={99}
                    className={`${css.input} ${css.inputNum}`}
                    aria-label="Part number"
                    value={partNumber}
                    onChange={(e) =>
                      setPartNumber(
                        Math.max(1, Math.min(99, Number(e.target.value) || 1)),
                      )
                    }
                  />
                </label>
                <label className={css.field}>
                  Winning comment choice (optional for Part 2+)
                  <input
                    type="text"
                    className={css.input}
                    aria-label="Winning comment choice"
                    placeholder="e.g. Take the case and run"
                    maxLength={140}
                    value={previousChoice}
                    onChange={(e) => setPreviousChoice(e.target.value)}
                  />
                </label>
              </div>
            </section>

            {/* Image Quality / Cost Tier */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>Image quality &amp; cost</span>
                <span className={css.sectionHint}>
                  {DEFAULT_KEYFRAME_COUNT} keyframes reused across 12 beats
                </span>
              </div>
              <div className={css.tierGrid}>
                {TIER_ORDER.map((tierId) => {
                  const info = FACELESS_IMAGE_MODELS[tierId];
                  const tierEst = estimateStoryCost({
                    imageTier: tierId,
                    keyframeCount: DEFAULT_KEYFRAME_COUNT,
                  });
                  return (
                    <button
                      key={tierId}
                      type="button"
                      className={css.cardBtn}
                      aria-pressed={imageTier === tierId}
                      onClick={() => setImageTier(tierId)}
                    >
                      <span className={css.cardTitle}>{info.label}</span>
                      <span className={css.tierMeta}>
                        <span>~{formatUsd(tierEst.totalUsd)}</span>
                        <span>{info.storyCredits} cr</span>
                      </span>
                      <span className={css.cardDesc}>{info.description}</span>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Topic or Script */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>Story prompt</span>
                <div className={css.chipRow}>
                  <button
                    type="button"
                    className={css.chipBtn}
                    aria-pressed={inputMode === "topic"}
                    onClick={() => {
                      setInputMode("topic");
                      setError("");
                    }}
                  >
                    1-line idea
                  </button>
                  <button
                    type="button"
                    className={css.chipBtn}
                    aria-pressed={inputMode === "script"}
                    onClick={() => {
                      setInputMode("script");
                      setError("");
                    }}
                  >
                    Paste script
                  </button>
                </div>
              </div>
              <textarea
                className={css.textarea}
                aria-label={
                  inputMode === "topic" ? "Story idea" : "Narration script"
                }
                rows={4}
                maxLength={inputMode === "topic" ? 500 : 3200}
                placeholder={
                  inputMode === "topic"
                    ? "e.g. You find a locked briefcase behind your locker at 2:14 AM"
                    : "Paste your spoken script (4–360 words)…"
                }
                value={inputMode === "topic" ? topic : rawScript}
                onChange={(e) =>
                  inputMode === "topic"
                    ? setTopic(e.target.value)
                    : setRawScript(e.target.value)
                }
              />
              {inputMode === "script" && (
                <span className={css.sectionHint} aria-live="polite">
                  {scriptWords} words · Keep your script between 4 and 360 words.
                </span>
              )}
              <div className={css.inlineFields}>
                <label className={`${css.field}`} style={{ maxWidth: 240 }}>
                  Project type
                  <select
                    className={css.select}
                    aria-label="Project type"
                    value={projectType}
                    onChange={(e) =>
                      setProjectType(e.target.value as ProjectType)
                    }
                  >
                    {Object.entries(projectTypes).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                <p className={css.metaNote} style={{ flex: 2 }}>
                  Writing sends your prompt and enabled taste preferences to
                  the story endpoint. Rendering happens in your browser ($0 GPU).
                </p>
              </div>
            </section>
          </fieldset>
        ) : (
          <fieldset
            className={css.formStack}
            disabled={Boolean(phase)}
          >
            {/* Script & Visual Bible */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>Title &amp; script</span>
                <span
                  className={quality.ok ? css.slopOk : css.slopWarn}
                  aria-label="Script quality check"
                >
                  {quality.ok ? (
                    <CheckCircle2 size={13} aria-hidden="true" />
                  ) : (
                    <AlertTriangle size={13} aria-hidden="true" />
                  )}
                  {quality.ok
                    ? `Sharp hook · ${quality.wordCount} words`
                    : `${quality.issues.length} note${quality.issues.length === 1 ? "" : "s"} · ${quality.wordCount} words`}
                </span>
              </div>
              <input
                type="text"
                className={css.input}
                aria-label="Story title"
                maxLength={80}
                value={editedTitle}
                onChange={(e) => setEditedTitle(e.target.value)}
              />
              <textarea
                className={css.textarea}
                aria-label="Editable story script"
                rows={5}
                maxLength={3200}
                value={editedScript}
                onChange={(e) => setEditedScript(e.target.value)}
              />
              {quality.issues.length > 0 && (
                <ul className={css.issueList}>
                  {quality.issues.map((issue, idx) => (
                    <li key={idx}>{issue}</li>
                  ))}
                </ul>
              )}
              <div className={css.bibleChip}>
                <span className={css.swatches} aria-hidden="true">
                  {[
                    plan.visualBible.palette.bg,
                    plan.visualBible.palette.secondary,
                    plan.visualBible.palette.accent,
                    plan.visualBible.palette.highlight,
                  ].map((hex) => (
                    <span
                      key={hex}
                      className={css.swatch}
                      style={{ background: hex }}
                    />
                  ))}
                </span>
                <span>
                  <strong>{plan.visualBible.styleName}</strong> ·{" "}
                  {plan.visualBible.lighting}
                  {plan.visualBible.characterAnchor
                    ? ` · Continuity: ${plan.visualBible.characterAnchor}`
                    : ""}
                </span>
              </div>
            </section>

            {/* Keyframes */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>
                  2D Keyframes ({readyFrameCount}/{plan.keyframes.length} ready)
                </span>
                {imageTier === "byo" ? (
                  <span className={css.sectionHint}>
                    Graphic cards mode ($0 images) — skip straight to voice below
                  </span>
                ) : !canPreviewImages ? (
                  <span className={css.sectionHint}>
                    Preview with graphic cards. Cloud renders generate their own stills.
                  </span>
                ) : (
                  <button
                    type="button"
                    className={css.primaryBtn}
                    disabled={Boolean(phase) || busyAnyFrame || readyFrameCount === plan.keyframes.length}
                    onClick={() => void generateAllVisuals()}
                  >
                    <ImageIcon size={15} aria-hidden="true" />
                    {readyFrameCount === plan.keyframes.length
                      ? "All visuals ready"
                      : readyFrameCount
                        ? "Generate missing visuals"
                        : "Generate all visuals"}
                  </button>
                )}
              </div>

              <label className={css.field}>
                Use your own stills in scene order
                <input type="file" aria-label="Your illustrations" multiple
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => {
                    void addStills(Array.from(e.target.files ?? []));
                    e.target.value = "";
                  }} />
              </label>
              <p className={css.metaNote}>Choose up to {plan.keyframes.length} images. JPG, PNG or WebP, 12 MB each. Your files stay on this device.</p>
              <div className={css.keyframesGrid}>
                {plan.keyframes.map((kf, index) => {
                  const dataUrl = frames[kf.id];
                  const meta = frameMeta[kf.id];
                  const isBusy = Boolean(busyFrames[kf.id]);
                  const frameErr = frameErrors[kf.id];
                  const tierInfo = FACELESS_IMAGE_MODELS[imageTier];
                  const costLabel = isBusy
                    ? "Generating…"
                    : meta
                      ? meta.cached
                        ? "Cached"
                        : meta.fallback
                          ? "Fallback"
                          : formatUsd(meta.costUsd)
                      : imageTier === "byo"
                        ? "Graphic card"
                        : `~${formatUsd(tierInfo.costPerImageUsd)}`;

                  return (
                    <article key={kf.id} className={css.keyframeCard}>
                      <div
                        className={css.previewBox}
                        style={{
                          background: `linear-gradient(160deg, ${plan.visualBible.palette.bg}, ${plan.visualBible.palette.secondary})`,
                        }}
                      >
                        {dataUrl ? (
                          // Data URI image returned by our own image route
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={dataUrl}
                            alt={kf.label}
                            className={css.previewImg}
                          />
                        ) : (
                          <>
                            <span className={css.previewPlaceholderLabel}>
                              {kf.id.toUpperCase()} · {kf.label}
                            </span>
                            <span className={css.previewPlaceholderSub}>
                              {imageTier === "byo"
                                ? "2D graphic card"
                                : "9:16 keyframe"}
                            </span>
                          </>
                        )}
                      </div>
                      <div className={css.frameBody}>
                        <div className={css.frameTop}>
                          <span className={css.frameId}>
                            {kf.id.toUpperCase()} · {kf.label}
                          </span>
                          <span className={css.frameCost}>{meta?.model === "local" ? "Your still" : costLabel}</span>
                        </div>
                        <p className={css.framePrompt}>{kf.prompt}</p>
                        <label className={css.field}>
                          Replace still
                          <input type="file" aria-label={`Replace still ${index + 1}`}
                            accept="image/jpeg,image/png,image/webp"
                            onChange={(e) => {
                              void addStills(Array.from(e.target.files ?? []), index);
                              e.target.value = "";
                            }} />
                        </label>
                        {frameErr && (
                          <p className={css.frameError} role="alert">
                            {frameErr}
                          </p>
                        )}
                        {imageTier !== "byo" && canPreviewImages && (
                          <button
                            type="button"
                            className={css.redrawBtn}
                            aria-label={`Redraw ${kf.label}`}
                            disabled={isBusy || Boolean(phase)}
                            onClick={() => void generateSingleFrame(kf, true)}
                          >
                            <RefreshCw size={13} aria-hidden="true" />
                            Redraw
                          </button>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>

            {/* Voice & Preview */}
            <section className={css.section}>
              <div className={css.sectionHead}>
                <span className={css.sectionLabel}>Narration voice</span>
                <span className={css.sectionHint}>
                  HeyGen Turbo with Inworld fallback
                </span>
              </div>
              <div className={css.inlineFields}>
                <label className={css.field} style={{ maxWidth: 260 }}>
                  Voice
                  <select
                    className={css.select}
                    aria-label="Narration voice"
                    disabled={!!recording}
                    value={voice}
                    onChange={(e) => setVoice(e.target.value)}
                  >
                    {VOICES.map((v) => (
                      <option key={v} value={v}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                <p className={css.metaNote} style={{ flex: 2 }}>
                  <Volume2
                    size={13}
                    aria-hidden="true"
                    style={{ verticalAlign: "-2px", marginRight: 5 }}
                  />
                  {readyFrameCount > 0
                    ? `${readyFrameCount} still${readyFrameCount === 1 ? "" : "s"} will animate with Ken Burns motion; remaining beats use pure-2D graphic cards.`
                    : "Skip AI images anytime to preview with pure-2D graphic cards ($0 images)."}
                </p>
              </div>
              <label className={css.field}>
                Use a local voiceover instead
                <input type="file" aria-label="Your voiceover" accept=".wav,audio/wav"
                  onChange={(e) => setRecording(e.target.files?.[0] ?? null)} />
              </label>
              {recording && <p className={css.metaNote}>Match the script to your recording. Word timing is estimated from its duration.</p>}
              {hasLocalMedia && <p className={css.metaNote}>Use browser export for local media. Cloud rendering cannot access your files.</p>}
            </section>
          </fieldset>
        )}

        {/* Error banner + offline fallback */}
        {error && (
          <div className={css.alertBox} role="alert">
            <span>{error}</span>
            {!plan && canUseOffline && (
              <button
                type="button"
                className={css.ghostBtn}
                onClick={useOfflineDraft}
              >
                Use offline story draft
              </button>
            )}
          </div>
        )}

        {/* Optional Cloud Render status & non-blocking notice */}
        {plan && cloudJob && !["complete","failed","cancelled","canceled"].includes(cloudJob.status) && (
          <Wave inline key={cloudJob.jobId} />
        )}
        {plan && cloudJob && (
          <div
            className={css.cloudBar}
            role="status"
            aria-label="Cloud render job status"
          >
            <div className={css.cloudMeta}>
              <span className={css.cloudBadge}>
                <span className={css.cloudDot} aria-hidden="true" />
                {formatCloudStatus(cloudJob.status)} ({cloudJob.jobId})
              </span>
              {cloudJob.status === "complete" && (
                <a href="/dashboard?tab=projects">Open Clip Vault</a>
              )}
              {typeof cloudJob.creditsReserved === "number" &&
                !["complete", "failed", "cancelled", "canceled"].includes(cloudJob.status) && (
                <span className={css.cloudCredits}>
                  {cloudJob.creditsReserved} credits reserved
                </span>
              )}
            </div>
            <button
              type="button"
              className={css.ghostBtn}
              disabled={cloudBusy}
              onClick={() => void checkCloudJobStatus()}
            >
              <RefreshCw size={13} aria-hidden="true" />
              {cloudBusy ? "Checking…" : "Check status"}
            </button>
          </div>
        )}

        {plan && cloudNotice && (
          <div className={css.cloudNotice} role="status">
            {cloudNotice}
          </div>
        )}

        {/* Primary Action Footer */}
        <div className={css.actionRow}>
          {phase ? (
            <div className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#101113]">
              <Wave inline phase={phase} />
              <button
                type="button"
                className={css.ghostBtn}
                disabled={phase === "Saving your storyboard…"}
                onClick={() => ctrl.current?.abort()}
              >
                Cancel
              </button>
            </div>
          ) : !plan ? (
            <>
            {inputMode === "script" && <button type="button" className={css.secondaryBtn}
              disabled={!validStep1} onClick={useOfflineDraft}>Use local storyboard</button>}
            <button
              type="button"
              className={css.primaryBtn}
              disabled={!validStep1}
              onClick={() => void writeStory()}
            >
              <Sparkles size={15} aria-hidden="true" />
              Write viral story
            </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className={css.primaryBtn}
                disabled={busyAnyFrame}
                onClick={() => void generateVoiceAndPreview()}
              >
                <Clapperboard size={15} aria-hidden="true" />
                {recording ? "Open local preview" : "Generate voice & preview"}
              </button>
              <button
                type="button"
                className={css.secondaryBtn}
                disabled={busyAnyFrame || cloudBusy || hasLocalMedia}
                onClick={() => void queueCloudRender()}
              >
                <CloudUpload size={15} aria-hidden="true" />
                {cloudBusy ? "Contacting queue…" : `Queue Cloud Render · ${FACELESS_IMAGE_MODELS[imageTier].storyCredits} cr`}
              </button>
              <button
                type="button"
                className={css.ghostBtn}
                disabled={busyAnyFrame || cloudBusy}
                onClick={() => {
                  setPlan(null);
                  setError("");
                  setCloudJob(null);
                  setCloudNotice("");
                }}
              >
                Edit setup
              </button>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
