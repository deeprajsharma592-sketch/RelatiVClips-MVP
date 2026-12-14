export {};

interface RelatiVHardwareInfo {
  cpu: { model: string; physicalCores: number; logicalCores: number };
  memory: { totalBytes: number; freeBytes: number };
  gpus: string[];
  encoders: string[];
  platform: "darwin" | "win32" | "linux";
  arch: string;
}

interface RelatiVExportStartArgs {
  /** One video-only segment of a parallel export: the main process supplies everything else from its session. */
  segment?: { sessionId: string; index: number };
  width: number;
  height: number;
  frameRate: number;
  codec: string;
  format: string;
  bitrateKbps: number;
  maxBitrateKbps?: number;
  rateControl?: "quality" | "vbr" | "vbr2";
  outputPath: string;
  totalFrames: number;
  audioSampleRate: number;
  audioChannels: number;
  encodeMode?: "fast" | "balanced" | "smallest";
  encoderChoice?: import("@relativ-editor/core").EncoderChoice;
  quality?: number;
  proresProfile?: "proxy" | "lt" | "standard" | "hq" | "4444" | "4444xq";
  dnxhrProfile?: "lb" | "sq" | "hq" | "hqx" | "444";
  /** Broadcast delivery (XDCAM HD422 / AVC-Intra 100 codecs "xdcamhd422" / "avcintra100"): top-field-first interlaced frames. */
  scan?: "progressive" | "interlaced-tff";
  /** MXF wrapper; "opatom" writes one file per essence track. */
  mxfPattern?: "op1a" | "opatom";
  /** The audio is this many mono tracks (one channel each in the WAV). */
  audioTrackCount?: number;
  /** File start timecode, HH:MM:SS:FF (`;` for drop frame). */
  startTimecode?: string;
  /** VR sequence in MP4 / MOV: spherical metadata (st3d / sv3d) to write into the finished file. */
  vr?: { layout: "mono" | "over-under" | "side-by-side"; horizontalFov: number; verticalFov: number; initialView?: { yaw: number; pitch: number; roll: number } };
  /** ProRes 4444: the frames carry real alpha (export over a transparent background). */
  alpha?: boolean;
  /** Frames are planar 8-bit 4:2:0 (I420, BT.709 limited range) converted on the GPU instead of RGBA (plain H.264 / H.265 only). */
  rawYuv420?: boolean;
  keyframeInterval?: number;
  audioBitrateKbps?: number;
  /** Audio codec of the file: "ac3" (Dolby Digital) or "eac3" (Dolby Digital Plus); absent = AAC / Opus / PCM by container. */
  audioCodec?: "ac3" | "eac3";
  /** AC-3 / E-AC-3 dialogue normalisation in dB, -31 to -1. */
  dialnorm?: number;
  /**
   * Colour-managed export: frames are raw planar YCbCr already converted to this output space (not RGBA);
   * the sidecar tags the stream and writes 10-bit HEVC / ProRes 4444 for HDR.
   */
  color?: {
    primaries: "bt709" | "bt2020";
    transfer: "bt709" | "pq" | "hlg";
    bitDepth: 8 | 10;
    chroma: "420" | "444";
  };
  /** Subtitle tracks muxed into the file: SRT text for mov_text, SCC text for a c608 track (MOV only). */
  captions?: Array<{ kind: "mov_text" | "cea608"; data: string; language?: string }>;
  /** ffmpeg `;FFMETADATA1` chapters text (MP4 / MOV). */
  chaptersMetadata?: string;
  /** Native smart render: re-encoded runs must reproduce `match` to join the stream-copied ones. */
  smartRender?: {
    match: {
      codec: "avc" | "hevc" | "prores";
      /** ProRes: the profile of the copied sources, used for the re-encoded runs too. */
      proresProfile?: "proxy" | "lt" | "standard" | "hq" | "4444" | "4444xq";
      profile?: number;
      level?: number;
      color?: { matrix?: string | null; transfer?: string | null; primaries?: string | null };
      frameRate: number;
    };
  };
}

interface RelatiVExportSession {
  jobId: string;
  /** The pipe of this job carries I420 (a parallel segment worker learns the session's choice here). */
  rawYuv420?: boolean;
}

interface RelatiVAuroraRenderPreviewArgs {
  scene: unknown;
  assets: unknown[];
  width: number;
  height: number;
  background?: string;
  timeSeconds?: number;
  quality?: "preview" | "final";
}

interface RelatiVAuroraPreviewSessionStartArgs
  extends RelatiVAuroraRenderPreviewArgs {
  sessionId?: string;
}

interface RelatiVAuroraPreviewSessionStartResult {
  sessionId: string;
}

interface RelatiVAuroraSequenceSessionStartArgs
  extends Omit<RelatiVAuroraRenderPreviewArgs, "timeSeconds"> {
  sessionId?: string;
  frameRate: number;
  durationSeconds: number;
}

interface RelatiVAuroraSequenceSessionStartResult {
  sessionId: string;
}

interface RelatiVAuroraRenderPreviewResult {
  backend: "native" | "cpu";
  pngBase64: string;
  dataUri: string;
  width: number;
  height: number;
  coveredPixels: number;
  shadowedPixels: number;
  renderMs: number;
}

type RelatiVAuroraPreviewSessionEvent =
  | {
      kind: "update";
      sessionId: string;
      stage: "draft" | "refine" | "final";
      progress: number;
      done: boolean;
      targetWidth: number;
      targetHeight: number;
      result: RelatiVAuroraRenderPreviewResult;
    }
  | {
      kind: "error";
      sessionId: string;
      done: true;
      error: string;
    };

type RelatiVAuroraSequenceSessionEvent =
  | {
      kind: "frame";
      sessionId: string;
      frameIndex: number;
      totalFrames: number;
      timeSeconds: number;
      progress: number;
      done: boolean;
      result: {
        backend: "native" | "cpu";
        rgba: Uint8Array;
        width: number;
        height: number;
        coveredPixels: number;
        shadowedPixels: number;
        renderMs: number;
      };
    }
  | {
      kind: "error";
      sessionId: string;
      done: true;
      error: string;
    };

export interface RelatiVMcpStatus {
  running: boolean;
  url: string;
  port: number;
  token: string;
  shimPath: string;
  endpointFile: string;
}

export type RelatiVOnboardingStatus = "unseen" | "in-progress" | "done" | "skipped";
export interface RelatiVOnboardingMirror {
  v: 1;
  status: RelatiVOnboardingStatus;
  skippedBy?: "user" | "agent" | "automation" | "format";
  persona?: "pro" | "ai" | "learn" | "agent";
  path?: "ai" | "learn";
  completedAt?: number;
}
export interface RelatiVOllamaProbeResult {
  reachable: boolean;
  models: { name: string; sizeBytes?: number }[];
  error?: string;
}
export interface RelatiVSampleClipInfo {
  id: string;
  name: string;
  kind: "video" | "audio";
  durationSec: number;
  width?: number;
  height?: number;
  sizeBytes: number;
  mimeType: string;
  license: string;
}
export interface RelatiVSampleClipData {
  id: string;
  name: string;
  mimeType: string;
  bytes: ArrayBuffer;
}
export interface RelatiVPickFilesArgs {
  title?: string;
  kinds?: Array<"video" | "audio" | "image">;
  multiple?: boolean;
}
export interface RelatiVPickFilesResult {
  canceled: boolean;
  paths: string[];
}
export interface RelatiVMcpClientStatus {
  connected: boolean;
  clients: { name: string; version?: string; connectedAt: number; lastSeenAt: number }[];
  initializeCount: number;
  startError: string | null;
}
export interface RelatiVMcpPolicy {
  allowedRoots: string[];
  defaultRoots: string[];
}
/** Mirrors D/shared/onboarding.ts (mcpFilesResolve*). Keep in sync. */
export type RelatiVMcpFileErrorCode =
  | "NO_PROJECT"
  | "NO_WINDOW"
  | "NOT_FOUND"
  | "OUTSIDE_ALLOWED_ROOTS"
  | "UNSUPPORTED_TYPE"
  | "UNREADABLE"
  | "UNSUPPORTED"
  | "INVALID_PARAMS";
export interface RelatiVMcpAppInfo {
  appVersion: string;
  platform: string;
  windowCount: number;
  editorWindow: boolean;
  protocolVersion: string;
}
export interface RelatiVMcpFilesResolveArgs {
  paths: string[];
  recursive?: boolean;
  mode?: "read" | "write";
}
export interface RelatiVMcpFilesResolveResult {
  resolved: { path: string; realPath: string; kind: "file" | "directory"; sizeBytes: number; exists?: boolean }[];
  rejected: { path: string; code: RelatiVMcpFileErrorCode; message: string }[];
}
export interface RelatiVMcpPlaceOutputArgs {
  from: string;
  /** Omit to only measure `from` (size and SHA-256). */
  to?: string;
  overwrite?: boolean;
  move?: boolean;
}
export type RelatiVMcpPlaceOutputResult =
  | { ok: true; path: string; sizeBytes: number; sha256: string }
  | { ok: false; code: RelatiVMcpFileErrorCode; message: string };

export interface RelatiVNativeSourceProbe {
  path: string;
  codec: string;
  width: number;
  height: number;
  frameRate: number;
  duration: number;
  /** Clockwise degrees from rotation metadata; width/height are already upright. */
  rotation?: number;
  frameCount: number;
  /** ffmpeg's demuxer (`mxf`, `mov,mp4,m4a,3gp,3g2,mj2`). */
  container?: string;
  /** Audio streams in file order; MXF holds one mono PCM stream per channel. */
  audioStreams?: Array<{ codec: string; channels: number; sampleRate: number }>;
  interlaced?: boolean;
  fieldOrder?: "upper" | "lower";
  /** Non-square sample aspect ratio the stream reports. */
  pixelAspectRatio?: number;
  /** Embedded start timecode (MOV / MXF), HH:MM:SS:FF; `;` before the frames for drop frame. */
  startTimecode?: string;
  /** ffmpeg's colour tags for the stream (bt2020nc, smpte2084...); absent fields are untagged. */
  color?: { range?: string; matrix?: string; primaries?: string; transfer?: string };
}
export interface RelatiVNativeFrame {
  width: number;
  height: number;
  frameIndex: number;
  timestamp: number;
  duration: number;
  /** 8-bit RGBA, or little-endian 16-bit RGBA when `bitDepth` is 16. */
  rgba: Uint8Array;
  bitDepth?: 8 | 16;
}
export interface RelatiVNativeDecodeStats {
  cacheHits: number;
  cacheMisses: number;
  streamsStarted: number;
  streamsLive: number;
  framesDecoded: number;
  fullQualityFrames: number;
  cacheBytes: number;
  cacheFrames: number;
}
interface RelatiVRiggingBackendProbe {
  available: boolean;
  provider: "blender";
  mode?: "configured" | "bundled" | "system";
  path?: string;
  version?: string;
  error?: string;
}

interface RelatiVRiggingWarning {
  code: string;
  severity: "info" | "warning" | "error";
  message: string;
}

interface RelatiVRigHumanoidModelArgs {
  modelUrl: string;
  outputPath?: string;
  name?: string;
  heightMeters?: number;
  overwriteExisting?: boolean;
}

interface RelatiVRigHumanoidModelResult {
  ok: boolean;
  provider: "blender";
  inputUrl: string;
  outputUrl?: string;
  outputPath?: string;
  armatureName?: string;
  createdArmature: boolean;
  preservedExistingArmature: boolean;
  skinnedMeshCount: number;
  meshCount: number;
  boneCount: number;
  warnings: RelatiVRiggingWarning[];
  error?: string;
}

export type RelatiVUpdaterStatus =
  | { state: "checking" }
  | { state: "available"; version: string }
  | { state: "none" }
  | { state: "downloading"; percent: number }
  | { state: "downloaded"; version: string }
  | { state: "error"; message: string };

export interface RelatiVIngestFolders {
  projectDir: string;
  proxyDir: string;
  mediaDir: string;
  projectSaved: boolean;
}

type RelatiVProxyProfile = import("@relativ-editor/core").DesktopProxyProfile;

export interface RelatiVCopyJobResult {
  destPath: string;
  size: number;
  checksum: { algorithm: "sha256" | "md5" | "xxh64"; value: string };
  reused: boolean;
}

export interface RelatiVProxyJob {
  id: string;
  /** "proxy" when absent. */
  kind?: "proxy" | "copy";
  projectKey: string;
  mediaId: string;
  name?: string;
  srcPath: string;
  outDir: string;
  fileName: string;
  profile: RelatiVProxyProfile;
  previewTwin: boolean;
  copy?: { algorithm: "sha256" | "md5" | "xxh64"; followUp?: unknown };
  copyResult?: RelatiVCopyJobResult;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  error?: string;
  result?: {
    outPath: string;
    previewPath?: string;
    width: number;
    height: number;
    duration: number;
    frameRate: number;
    codec: string;
    fileSize: number;
  };
  attempts: number;
}

export type RelatiVProxyEvent =
  | { type: "update"; job: RelatiVProxyJob }
  | { type: "removed"; id: string; projectKey: string };

export interface RelatiVIngestProject {
  projectId: string;
  projectPath?: string | null;
  config?: {
    proxyProfile?: RelatiVProxyProfile;
    proxyFolder?: string;
    mediaFolder?: string;
    concurrency?: 1 | 2;
    proxiesWithCopy?: boolean;
    checksum?: "sha256" | "md5" | "xxh64";
    proxyPresetId?: string;
  } | null;
}

export type RelatiVCardKind = "sony-xavc" | "sony-xdcam" | "canon-xf" | "panasonic-p2" | "avchd" | "gopro";
export interface RelatiVBrowserClip {
  id: string;
  name: string;
  kind: RelatiVCardKind;
  spanned: boolean;
  segments: Array<{ path: string; name: string; size: number; audioPaths?: string[] }>;
  proxyPath?: string;
  sidecars: string[];
}
export interface RelatiVBrowserEntry {
  id: string;
  kind: "dir" | "file" | "clip";
  name: string;
  path: string;
  size: number;
  mtimeMs: number;
  mediaType?: "video" | "audio" | "image";
  clip?: RelatiVBrowserClip;
}
export interface RelatiVBrowserListing {
  path: string;
  parent: string | null;
  card?: { kinds: Array<{ kind: RelatiVCardKind; label: string }> };
  entries: RelatiVBrowserEntry[];
  error?: string;
}
export interface RelatiVBrowserClipRef {
  name: string;
  kind: string;
  segments: Array<{ path: string; audioPaths?: string[] }>;
}
export interface RelatiVXmpFields {
  title?: string;
  description?: string;
  creator?: string;
  rights?: string;
  keywords?: string[];
  scene?: string;
  shot?: string;
  take?: string;
  good?: boolean;
  logComment?: string;
  reel?: string;
}
/** Desktop Media Browser: local and mounted volumes, camera cards as clips, previews, joined clips, XMP. */
export interface RelatiVMediaBrowserBridge {
  places(): Promise<Array<{ name: string; path: string; kind: "volume" | "place" }>>;
  list(args: { path: string; rawFolders?: boolean }): Promise<RelatiVBrowserListing>;
  thumbnail(args: { path: string; time?: number; width?: number }): Promise<string | null>;
  filmstrip(args: { clip: RelatiVBrowserClipRef; count?: number; width?: number }): Promise<{ duration: number; frames: Array<string | null> }>;
  probeClip(args: { clip: RelatiVBrowserClipRef }): Promise<{ duration: number; segmentDurations: number[]; width?: number; height?: number; frameRate?: number; videoCodec?: string }>;
  preview(args: { clip: RelatiVBrowserClipRef }): Promise<{ data: ArrayBuffer; duration: number; truncated: boolean }>;
  prepareImport(args: { clip: RelatiVBrowserClipRef }): Promise<{ path: string; name: string; duration: number; joined: boolean }>;
  readXmp(path: string): Promise<{ fields: RelatiVXmpFields; source: "embedded" | "sidecar"; sidecarPath?: string } | null>;
  writeSidecar(args: { path: string; fields: RelatiVXmpFields }): Promise<{ path: string }>;
}

export interface RelatiVIngestBridge {
  resolveFolders(args: RelatiVIngestProject): Promise<RelatiVIngestFolders>;
  enqueueProxies(
    args: RelatiVIngestProject & {
      items: Array<{
        mediaId: string;
        name: string;
        srcPath: string;
        profile: RelatiVProxyProfile;
        previewTwin: boolean;
      }>;
      force?: boolean;
    },
  ): Promise<RelatiVProxyJob[]>;
  /** Queue verified copies into the project's Media folder as background jobs (optionally followed by proxies). */
  enqueueCopies(
    args: RelatiVIngestProject & {
      items: Array<{ mediaId: string; name: string; srcPath: string }>;
      algorithm?: "sha256" | "md5" | "xxh64";
      thenProxies?: { profile: RelatiVProxyProfile; previewTwin: boolean };
    },
  ): Promise<RelatiVProxyJob[]>;
  listProxyJobs(projectId: string): Promise<RelatiVProxyJob[]>;
  cancelProxyJobs(ids: string[]): Promise<void>;
  retryFailedProxyJobs(projectId: string): Promise<RelatiVProxyJob[]>;
  ackProxyJobs(ids: string[]): Promise<void>;
  setProxyConcurrency(concurrency: number): Promise<void>;
  onProxyEvent(cb: (event: RelatiVProxyEvent) => void): () => void;
  stat(paths: string[]): Promise<Record<string, { exists: boolean; size: number }>>;
  readProxy(path: string): Promise<ArrayBuffer>;
  copyToProject(
    args: RelatiVIngestProject & { requestId: string; srcPath: string },
  ): Promise<{ destPath: string; sha256: string; checksum: { algorithm: "sha256" | "md5" | "xxh64"; value: string }; size: number; alreadyInPlace: boolean }>;
  onCopyProgress(cb: (event: { requestId: string; progress: number }) => void): () => void;
  pickFolder(args?: { title?: string; defaultPath?: string }): Promise<string | null>;
  scanFolder(args: {
    root: string;
    names: string[];
    mode: "media" | "proxy";
    /** Proxy name pattern with one {name}, for example {name}_proxy. */
    proxyPattern?: string;
  }): Promise<{
    candidates: Array<{ path: string; name: string; size?: number; duration?: number; frameRate?: number; width?: number; height?: number }>;
    visited: number;
    truncated: boolean;
  }>;
}

/** Mirrors apps/desktop/src/shared/watch-folders.ts (the web package cannot import apps/desktop). */
export interface RelatiVWatchFolderConfig {
  id: string;
  kind: "ingest" | "export";
  path: string;
  paused: boolean;
  bin: string;
  createProxies: boolean;
  presetId: string;
  outputDir: string;
  includeProjects: boolean;
  baselined: boolean;
  processExisting: boolean;
}
export type RelatiVWatchItemState = "detecting" | "queued" | "waiting" | "running" | "done" | "failed" | "duplicate" | "cancelled";
export interface RelatiVWatchItem {
  id: string;
  folderId: string;
  name: string;
  path: string;
  state: RelatiVWatchItemState;
  progress: number | null;
  detail?: string;
  error?: string;
  outputPath?: string;
  startedAt?: number;
  finishedAt?: number;
  createdAt: number;
}
export interface RelatiVWatchFolderStatus {
  state: "watching" | "paused" | "missing" | "error";
  message?: string;
  detecting: number;
  queued: number;
  running: number;
  done: number;
  failed: number;
  duplicates: number;
}
export interface RelatiVWatchFoldersSnapshot {
  folders: Array<{ config: RelatiVWatchFolderConfig; status: RelatiVWatchFolderStatus }>;
  items: RelatiVWatchItem[];
}
export interface RelatiVWatchFoldersBridge {
  list(): Promise<RelatiVWatchFoldersSnapshot>;
  /** Opens the native folder dialog; the path never passes through the page. */
  add(kind: "ingest" | "export"): Promise<{ added: boolean; id?: string }>;
  update(
    id: string,
    patch: Partial<Pick<RelatiVWatchFolderConfig, "paused" | "bin" | "createProxies" | "presetId" | "includeProjects" | "processExisting">>,
  ): Promise<void>;
  pickOutput(id: string): Promise<{ changed: boolean }>;
  remove(id: string): Promise<void>;
  retry(itemId: string): Promise<void>;
  clearFinished(): Promise<void>;
  onChange(cb: (snapshot: RelatiVWatchFoldersSnapshot) => void): () => void;
}

export interface RelatiVRenderCacheSettings {
  scratchDir: string;
  isDefault: boolean;
  capBytes: number;
  freeBytes: number | null;
}
/** Hosted audio plugins (the desktop app's out-of-process Audio Unit helper). */
export interface RelatiVPlughostLiveOpenResult {
  ok: true;
  sessionId: string;
  pluginLatencyFrames: number;
  perPluginLatencyFrames: number[];
  prefillBlocks: number;
  blockFrames: number;
  roundTripMs: { p50: number; p95: number; max: number };
}

export interface RelatiVPlughostBridge {
  /** Live (realtime) plugin inserts. Main answers with a MessagePort per session (window message `relativEditor:plughost-live-port`). */
  liveOpen?(args: {
    sessionId: string;
    steps: Array<{ pluginId: string; effectId: string; state?: string; values: Record<string, number>; automation: Record<string, Array<readonly [number, number]>> }>;
    sampleRate: number;
    blockFrames: 128 | 256 | 512;
  }): Promise<RelatiVPlughostLiveOpenResult | { ok: false; kind: "unavailable" | "failed"; message: string }>;
  liveSet?(sessionId: string, effectId: string, values?: Record<string, number>, automation?: Record<string, Array<readonly [number, number]>>): Promise<boolean>;
  liveClose?(sessionId: string): Promise<boolean>;
  liveStats?(sessionId: string): Promise<{ blocksIn: number; blocksOut: number; dropped: number; staleDropped: number; roundTripMs: { p50: number; p95: number; max: number }; failed: string | null; pids: number[] } | null>;
  scan(force?: boolean): Promise<{
    plugins: Array<{
      id: string;
      format: "au" | "vst3";
      name: string;
      vendor: string;
      version?: string;
      category?: string;
      path?: string;
      hasCustomView?: boolean;
      status: "ok" | "unsupported" | "blocked";
      statusReason?: string;
      latencySamples?: number;
      tailSeconds?: number;
      parameterCount?: number;
    }>;
    helperAvailable: boolean;
    helperError?: string;
    searchedVst3: string[];
    auSearchPaths: string[];
  }>;
  unblock(id: string): Promise<unknown>;
  render(args: {
    jobId: string;
    pluginId: string;
    state?: string;
    values: Record<string, number>;
    automation: Record<string, Array<readonly [number, number]>>;
    channels: Float32Array[];
    sampleRate: number;
  }): Promise<{ ok: boolean; kind?: "unavailable" | "failed" | "cancelled"; message?: string; result?: { channels: Float32Array[]; latencySamples: number } }>;
  cancel(jobId: string): Promise<boolean>;
  describe(pluginId: string, state?: string): Promise<
    | { ok: true; latencySamples: number; tailSeconds: number; state: string | null; parameters: Array<{ key: string; name: string; identifier?: string; min: number; max: number; value: number; unitName?: string; indexed?: boolean }> }
    | { ok: false; message: string }
  >;
  openUi(args: { pluginId: string; title: string; state?: string; values?: Record<string, number> }): Promise<{ ok: true; sessionId: string } | { ok: false; message: string }>;
  closeUi(sessionId: string): Promise<boolean>;
  onProgress(cb: (event: { jobId: string; fraction: number }) => void): () => void;
  onScanProgress(cb: (event: { done: number; total: number }) => void): () => void;
  onUiEvent(cb: (event: { type: "opened" | "paramChanged" | "state" | "closed" | "error"; sessionId: string; key?: string; value?: number; state?: string | null; parameters?: Array<{ key: string; value: number }>; message?: string }) => void): () => void;
}

export interface RelatiVRenderCacheBridge {
  getSettings(): Promise<RelatiVRenderCacheSettings>;
  /** Opens the native folder dialog; the path never passes through the page. */
  pickScratch(): Promise<{ changed: boolean; error: string | null; settings: RelatiVRenderCacheSettings }>;
  resetScratch(): Promise<RelatiVRenderCacheSettings>;
  setCap(capBytes: number): Promise<RelatiVRenderCacheSettings>;
  open(project: string): Promise<boolean>;
  put(project: string, key: string, data: ArrayBuffer): Promise<boolean>;
  get(project: string, key: string): Promise<Uint8Array | undefined>;
  delete(project: string, keys: string[]): Promise<boolean>;
  list(project: string): Promise<Array<{ key: string; bytes: number }>>;
  clearProject(project: string): Promise<boolean>;
  clearAll(): Promise<boolean>;
  stat(paths: string[]): Promise<Array<{ size: number; mtimeMs: number } | null>>;
  usage(): Promise<{ bytes: number; projects: Array<{ key: string; bytes: number; files: number; touchedAt: number }> }>;
}

export type RelatiVProjectLockResult =
  | { status: "acquired" }
  | {
      status: "held";
      holder: { pid: number; host: string; user: string; since: number; heartbeatAt: number; sameApp: boolean; sameHost: boolean };
    }
  | { status: "unsupported"; reason: string };

/** Mirrors apps/desktop/src/shared/project-manager.ts and main/project-manager/runner.ts (the web package cannot import apps/desktop). */
export interface RelatiVProjectManagerOptions {
  mode: "collect" | "consolidate";
  sequenceIds: string[];
  preset: "match-source" | "prores-422-lt" | "prores-422" | "prores-422-hq" | "dnxhr-sq" | "dnxhr-hq" | "h264";
  excludeUnused: boolean;
  trim: boolean;
  handleFrames: number;
  includeProxies: boolean;
  includeRenderFiles: boolean;
  includeAudioConform: boolean;
  renameToClipNames: boolean;
}
export interface RelatiVProjectManagerEstimate {
  totalBytes: number;
  mediaBytes: number;
  proxyBytes: number;
  renderBytes: number;
  freeBytes: number | null;
  items: Array<{ mediaId: string; name: string; action: "copy" | "transcode" | "offline"; trimmed: boolean; keptSeconds: number; sourceSeconds: number; bytes: number; note?: string }>;
  droppedCount: number;
  warnings: string[];
}
export interface RelatiVProjectManagerEvent {
  jobId: string;
  phase: "scanning" | "running" | "finalizing" | "done" | "error" | "cancelled";
  fraction: number;
  label: string;
  itemIndex: number;
  itemCount: number;
  destDir?: string;
  projectPath?: string;
  error?: string;
  summary?: { destDir: string; projectPath: string; files: number; bytes: number; transcoded: number; copied: number; skipped: number; warnings: string[] };
}
export interface RelatiVProjectManagerBridge {
  estimate(args: { projectJson: string; options: RelatiVProjectManagerOptions; destParent?: string | null }): Promise<RelatiVProjectManagerEstimate>;
  start(args: { projectJson: string; options: RelatiVProjectManagerOptions; destParent: string; projectName?: string }): Promise<{ jobId: string }>;
  cancel(jobId: string): Promise<boolean>;
  onEvent(cb: (event: RelatiVProjectManagerEvent) => void): () => void;
}

declare global {
  interface Window {
    relativEditor?: {
      ingest?: RelatiVIngestBridge;
      projectManager?: RelatiVProjectManagerBridge;
      mediaBrowser?: RelatiVMediaBrowserBridge;
      watchFolders?: RelatiVWatchFoldersBridge;
      renderCache?: RelatiVRenderCacheBridge;
      plughost?: RelatiVPlughostBridge;
      platform: "desktop";
      /** Matching native installer when the Intel build is running through Rosetta. */
      appleSiliconDownload?: string;
      publicOrigin: string;
      /** True for perf/e2e/CI/agent launches (computed in main, read synchronously in preload). Suppresses onboarding. */
      automation?: boolean;
      onboarding?: {
        get(): Promise<RelatiVOnboardingMirror | null>;
        set(mirror: RelatiVOnboardingMirror): Promise<void>;
      };
      /** Menu language preference, mirrored to the Electron native menu. */
      language?: {
        set(payload: {
          preference: import("@relativ-editor/i18n").LanguagePreference;
          locale: import("@relativ-editor/i18n").Locale;
        }): Promise<{ ok: boolean }>;
      };
      ollama?: {
        probe(): Promise<RelatiVOllamaProbeResult>;
      };
      /** OS microphone permission (macOS/Windows privacy settings); the desktop app only. */
      microphone?: {
        status(): Promise<"not-determined" | "granted" | "denied" | "restricted">;
        request(): Promise<"not-determined" | "granted" | "denied" | "restricted">;
        openSettings(): Promise<boolean>;
      };
      /** Main-process helpers for fonts; Brotli for WOFF2 licence checks (Electron's Chromium has no Brotli DecompressionStream). */
      fonts?: {
        brotliDecompress(data: Uint8Array): Promise<Uint8Array | null>;
      };
      samples?: {
        list(): Promise<RelatiVSampleClipInfo[]>;
        get(id: string): Promise<RelatiVSampleClipData | null>;
      };
      probeHardware(): Promise<RelatiVHardwareInfo>;
      onMenuAction(cb: (id: string) => void): () => void;
      /** Files the OS opened with the app (projects, caption files): what arrived before the page loaded, and what arrives later. */
      openFiles?: {
        take(): Promise<Array<{ kind: "project" | "captions"; path: string }>>;
        onOpen(cb: (items: Array<{ kind: "project" | "captions"; path: string }>) => void): () => void;
      };
      fs: {
        showSaveDialog(opts: {
          defaultPath: string;
          filters: { name: string; extensions: string[] }[];
        }): Promise<string | null>;
        showOpenDialog(opts: {
          filters: { name: string; extensions: string[] }[];
        }): Promise<string | null>;
        readFile(path: string): Promise<string>;
        readFileBytes(path: string): Promise<ArrayBuffer>;
        tempFilePath(ext: string, persist?: boolean): Promise<string>;
        releaseTemp?(path: string): Promise<boolean>;
        /** Take the project file lock. `held` means another window or app instance has the project open. */
        lockProject?(path: string): Promise<RelatiVProjectLockResult>;
        unlockProject?(path: string): Promise<boolean>;
        writeFile(path: string, data: string): Promise<void>;
        openWrite(path: string): Promise<string>;
        writeChunk(handleId: string, data: ArrayBuffer | Uint8Array, position: number): Promise<void>;
        closeWrite(handleId: string): Promise<void>;
        abortWrite(handleId: string): Promise<void>;
        revealInFolder(path: string): Promise<void>;
        /** Native multi-file picker for media. */
        pickFiles?(opts?: RelatiVPickFilesArgs): Promise<RelatiVPickFilesResult>;
        /** Native picker for a .relativEditor project file; null when canceled. */
        pickProject?(): Promise<string | null>;
        /** Absolute path of a picked/dropped File ("" when it is not on disk). */
        pathForFile?(file: File): string;
      };
      /** Effect plugins installed in the user-data plugins folder (Effects > Manage Plugins). */
      plugins?: {
        /** One record of file name -> text per installed plugin folder. */
        list(): Promise<Array<Record<string, string>>>;
        put(id: string, files: Record<string, string>): Promise<void>;
        remove(id: string): Promise<void>;
        revealFolder(): Promise<void>;
      };
      keychain: {
        get(id: string): Promise<string | null>;
        set(id: string, value: string): Promise<void>;
        delete(id: string): Promise<void>;
      };
      export: {
        start(args: RelatiVExportStartArgs): Promise<RelatiVExportSession>;
        writeAudioWav(jobId: string, wav: ArrayBuffer): Promise<void>;
        writeAudioChunk(jobId: string, chunk: ArrayBuffer, position: number): Promise<void>;
        finishAudio(jobId: string): Promise<void>;
        /** Audio-only AC-3 / E-AC-3: encode a WAV mixdown (5.1 as L R C LFE Ls Rs) with the ffmpeg sidecar into a raw elementary stream. */
        encodeDolbyAudio(args: {
          wav: ArrayBuffer;
          codec: "ac3" | "eac3";
          channels: 2 | 6;
          bitrateKbps: number;
          sampleRate: 44100 | 48000;
          dialnorm: number;
        }): Promise<ArrayBuffer>;
        cancel(jobId: string): Promise<void>;
        /** Native smart render: stream-copy `frames` packets of a source file from its key frame at `sourceStart`. */
        copyRun(
          jobId: string,
          run: {
            sourcePath: string;
            sourceStart: number;
            outputStartFrame: number;
            frames: number;
            sourceSize?: number;
            sourceMtimeMs?: number;
            sourceContentHash?: string;
          },
        ): Promise<{ frames: number }>;
        /** How ffmpeg decodes a source file's video: codec, pixel format and the colour tags it carries. */
        probeSource(path: string): Promise<{
          codec: string;
          pixelFormat: string;
          color: { range?: string; matrix?: string; primaries?: string; transfer?: string };
        } | null>;
        /** The first audio stream of a source file as the packet list shows it (codec, rate, encoder delay, length); null without audio. */
        probeAudioSource?(path: string): Promise<{
          codec: string;
          profile?: string;
          sampleRate: number;
          channels: number;
          sampleFormat: string;
          bitrateKbps: number;
          firstPts: number;
          frameSamples: number;
          packets: number;
          endSamples: number;
        } | null>;
        /** Native smart render, audio: build and prove the copies of the plan; resolves with `declined` when the audio must be rendered. */
        prepareAudioCopy?(
          jobId: string,
          plan: {
            codec: "aac" | "pcm";
            sampleRate: number;
            channels: number;
            totalSamples: number;
            segments: Array<
              | { kind: "encode"; start: number; end: number }
              | {
                  kind: "copy";
                  start: number;
                  end: number;
                  sourcePath: string;
                  sourceStart: number;
                  priming?: number;
                  sourceSize?: number;
                  sourceMtimeMs?: number;
                  sourceContentHash?: string;
                }
            >;
          },
        ): Promise<{ declined?: string }>;
        /** Picture types (display order, one letter per frame) of `frames` frames from the key frame at `startTime`. */
        probeGopTypes?(path: string, startTime: number, frames: number): Promise<{ types: string; firstTime: number } | null>;
        /** Absolute path of a File picked or dropped from disk; "" for an in-memory blob. */
        pathForFile?(file: File): string;
      };
      aurora?: {
        renderPreview(
          args: RelatiVAuroraRenderPreviewArgs,
        ): Promise<RelatiVAuroraRenderPreviewResult>;
        startPreviewSession(
          args: RelatiVAuroraPreviewSessionStartArgs,
        ): Promise<RelatiVAuroraPreviewSessionStartResult>;
        cancelPreviewSession(sessionId: string): Promise<void>;
        onPreviewEvent(
          cb: (event: RelatiVAuroraPreviewSessionEvent) => void,
        ): () => void;
        startSequenceSession(
          args: RelatiVAuroraSequenceSessionStartArgs,
        ): Promise<RelatiVAuroraSequenceSessionStartResult>;
        cancelSequenceSession(sessionId: string): Promise<void>;
        onSequenceEvent(
          cb: (event: RelatiVAuroraSequenceSessionEvent) => void,
        ): () => void;
      };
      cloud: {
        fetch(
          service:
            | "elevenlabs"
            | "openai"
            | "anthropic"
            | "openai-compatible"
            | "anthropic-compatible",
          path: string,
          options?: {
            method?: string;
            headers?: Record<string, string>;
            body?: string;
            baseUrl?: string;
          },
        ): Promise<{ status: number; statusText: string; headers: Record<string, string>; body: ArrayBuffer }>;
      };
      win: {
        minimize(): Promise<void>;
        toggleMaximize(): Promise<void>;
        close(): Promise<void>;
        isMaximized(): Promise<boolean>;
      };
      /** Parallel segment export: the editor starts a session, hidden worker windows render its segments and audio. */
      exportSegments?: {
        start(args: unknown): Promise<{ sessionId: string; encoder: string }>;
        cancel(sessionId: string): Promise<void>;
        init(sessionId: string): Promise<unknown>;
        next(sessionId: string): Promise<unknown>;
        writeAudioChunk(sessionId: string, chunk: ArrayBuffer, position: number): Promise<void>;
        finishAudio(sessionId: string): Promise<void>;
        fail(sessionId: string, message: string): Promise<void>;
        onEvent(cb: (event: unknown) => void): () => void;
      };
      /** Linked composition windows: the main process opens them and relays messages between windows. */
      linkedComp?: {
        open(compositionId: string): Promise<{ ok: boolean; message?: string }>;
        post(message: unknown): void;
        onMessage(cb: (message: unknown) => void): () => void;
      };
      lifecycle: {
        onQueryUnsaved(handler: () => boolean): () => void;
        onFlush(handler: () => Promise<void>): () => void;
      };
      updater: {
        onStatus(cb: (status: RelatiVUpdaterStatus) => void): () => void;
        download(): Promise<void>;
        install(): Promise<void>;
      };
      crash: {
        report(payload: { message: string; stack?: string; type?: string; context?: unknown }): void;
      };
      mcp?: {
        onRequest(
          handler: (req: {
            callId: string;
            kind: "listTools" | "callTool";
            name?: string;
            args?: Record<string, unknown>;
            /** Set by the main process for watch-folder work only. */
            origin?: "watch-folders";
          }) => Promise<{ ok: boolean; result?: unknown; error?: string }>,
        ): () => void;
        getStatus(): Promise<RelatiVMcpStatus>;
        rotateToken(): Promise<RelatiVMcpStatus>;
        testConnection(): Promise<{ ok: boolean; message?: string; toolCount?: number }>;
        getClientStatus?(): Promise<RelatiVMcpClientStatus>;
        getPolicy?(): Promise<RelatiVMcpPolicy>;
        setPolicy?(policy: { allowedRoots: string[] }): Promise<RelatiVMcpPolicy>;
        /** Resolve absolute paths against the allowed roots in main (symlinks resolved; folders expanded). */
        resolveFiles?(args: RelatiVMcpFilesResolveArgs): Promise<RelatiVMcpFilesResolveResult>;
        /** Copy an app temp export to an allowed destination; reports size and SHA-256. */
        placeOutput?(args: RelatiVMcpPlaceOutputArgs): Promise<RelatiVMcpPlaceOutputResult>;
        /** App version, platform and window counts (main process) for get_app_state. */
        getAppInfo?(): Promise<RelatiVMcpAppInfo>;
      };
      media: {
        generateProxy(args: { srcPath: string; preset: "low" | "medium" | "high" }): Promise<{ outPath: string }>;
        transcode(args: {
          srcPath: string;
          container?: "mp4" | "webm" | "mov";
          videoBitrateKbps?: number;
          audioBitrateKbps?: number;
        }): Promise<{ outPath: string }>;
        extractAudioWav(args: { srcPath: string; streamIndex?: number; channels?: number }): Promise<{ outPath: string }>;
        probeAudioStreams(args: { srcPath: string }): Promise<{
          streams: { index: number; codec: string; channels: number; sampleRate: number; language?: string }[];
        }>;
        developRawStill?(args: { srcPath: string }): Promise<{ outPath: string; width: number; height: number }>;
        fetchUrl(args: { url: string; maxBytes?: number }): Promise<{
          ok: boolean;
          status: number;
          statusText: string;
          contentType: string;
          body: ArrayBuffer;
          error?: string;
        }>;
        nativeProbe(args: { path: string }): Promise<RelatiVNativeSourceProbe | null>;
        nativeFrame(args: { path: string; time: number; width?: number; quality?: "preview" | "full"; bitDepth?: 8 | 16 }): Promise<RelatiVNativeFrame | null>;
        nativeStats(): Promise<RelatiVNativeDecodeStats>;
      };
      rigging?: {
        probeBackend(): Promise<RelatiVRiggingBackendProbe>;
        rigHumanoidModel(
          args: RelatiVRigHumanoidModelArgs,
        ): Promise<RelatiVRigHumanoidModelResult>;
      };
    };
  }
}
