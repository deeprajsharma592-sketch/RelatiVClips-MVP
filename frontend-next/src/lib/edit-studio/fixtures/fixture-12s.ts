import {
  adaptFixtureToEditProps,
  type AdaptedFixtureResult,
  type EditFixtureExpected,
} from "../renderer/fixture-adapter";
import type { EditDocumentInput, EditLookId } from "../renderer/types";

/**
 * Local read-only mirror of Deepraj's Wave D0 12-second fixture
 * (`tests/fixtures/relativ-edit/{edit.json,expected.json}`).
 * SHA-256 edit.json: 453ec6e6aa407aa7def79c363753bab82caa1910efa4366c5b4b5e3a7f35145a
 * SHA-256 expected.json: 6be603e9a9049304b42ec9bd485ee57f5c80d93a8a41d04c09630f61d30f4429
 */
export const FIXTURE_12S_VERSION = "d0-relativ-edit-12s-v1";

export const FIXTURE_12S_DOC: EditDocumentInput = {
  clip_id: "cut-example",
  fps: 30,
  duration: 12,
  size: [1080, 1920],
  style: "p1",
  source: {
    path: "source.mp4",
    sha256: "0000000000000000000000000000000000000000000000000000000000000000",
  },
  layout_segments: [
    {
      t0: 0,
      t1: 12,
      type: "single_face",
      crops: [
        {
          track_id: 0,
          keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }],
        },
      ],
    },
  ],
  captions: [
    {
      t0: 0.0,
      t1: 2.0,
      anim: "pop",
      emphasis: [],
      words: [{ w: "Revisions", t0: 0.0, t1: 2.0 }],
    },
    {
      t0: 2.0,
      t1: 3.3333333333333335,
      anim: "pop",
      emphasis: [],
      words: [{ w: "Claim", t0: 2.0, t1: 3.3333333333333335 }],
    },
    {
      t0: 3.3333333333333335,
      t1: 5.0,
      anim: "pop",
      emphasis: [],
      words: [
        { w: "Claim", t0: 3.3333333333333335, t1: 4.166666666666667 },
        { w: "Proof", t0: 4.166666666666667, t1: 5.0 },
      ],
    },
    {
      t0: 5.0,
      t1: 6.0,
      anim: "pop",
      emphasis: [],
      words: [
        { w: "Claim", t0: 5.0, t1: 5.333333333333333 },
        { w: "Proof", t0: 5.333333333333333, t1: 5.666666666666667 },
        { w: "Cut", t0: 5.666666666666667, t1: 6.0 },
      ],
    },
    {
      t0: 9.0,
      t1: 11.666666666666666,
      anim: "pop",
      emphasis: [],
      words: [
        { w: "It", t0: 9.0, t1: 9.866666666666667 },
        { w: "makes", t0: 9.866666666666667, t1: 10.766666666666667 },
        { w: "sense", t0: 10.766666666666667, t1: 11.666666666666666 },
      ],
    },
  ],
  meta: {
    schema_version: "1.0.0",
    style_overrides: {
      broll_cutaways: [
        {
          src: "proof",
          t0: 6,
          t1: 9,
          mode: "fullscreen",
          muted: true,
        },
      ],
    },
  },
};

export const FIXTURE_12S_EXPECTED: EditFixtureExpected = {
  version: 1,
  project_id: "project-example",
  revision_id: "revision-1",
  owner_id: "owner-1",
  look: {
    id: "illustrated",
    version: 1,
    seed: 1214,
  },
  frame_count: 360,
  scenes: [
    { id: "intro", frames: [0, 60], locked: true },
    { id: "list", frames: [60, 180], locked: false },
    { id: "proof", frames: [180, 270], locked: false },
    { id: "return", frames: [270, 360], locked: true },
  ],
  graphic: {
    id: "list-1",
    spec_id: "gfx_list_reveal",
    kind: "overlay",
    scene_id: "list",
    anchors: [
      { word_id: "w0", text: "Claim", source_seconds: 2.0, frame: 60 },
      { word_id: "w1", text: "Proof", source_seconds: 3.3333333333333335, frame: 100 },
      { word_id: "w2", text: "Cut", source_seconds: 5.0, frame: 150 },
    ],
  },
  asset: {
    id: "proof",
    owner_id: "owner-1",
    version: 1,
    missing_fallback: "speaker",
  },
  tracks: [
    {
      id: "speaker",
      frames: [0, 360],
      face: [0.25, 0.2, 0.5, 0.32],
      mouth: [0.4, 0.44, 0.2, 0.04],
    },
  ],
  mattes: [],
};

/** Offline SVG poster matching the synthetic speaker silhouette & mouth box geometry. */
export function buildFixturePosterDataUrl(): string {
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920" width="1080" height="1920">` +
    `<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">` +
    `<stop offset="0%" stop-color="#20374F"/><stop offset="100%" stop-color="#142334"/></linearGradient></defs>` +
    `<rect width="1080" height="1920" fill="url(#bg)"/>` +
    `<rect x="190" y="990" width="700" height="930" rx="180" fill="#182230"/>` +
    `<rect x="270" y="384" width="540" height="614" rx="220" fill="#E4B992"/>` +
    `<rect x="432" y="845" width="216" height="76" rx="34" fill="#803D38"/>` +
    `</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function loadFixture12s(options?: {
  sourceSrc?: string;
  brollUrls?: Record<string, string>;
  lookOverride?: EditLookId;
  lowMotion?: boolean;
}): AdaptedFixtureResult {
  return adaptFixtureToEditProps({
    doc: FIXTURE_12S_DOC,
    expected: FIXTURE_12S_EXPECTED,
    sourceSrc: options?.sourceSrc ?? "",
    posterSrc: buildFixturePosterDataUrl(),
    brollUrls: options?.brollUrls ?? {},
    lookOverride: options?.lookOverride,
    lowMotion: options?.lowMotion,
  });
}

/** Build a clean A-roll draft for a locally uploaded video file (no backend needed for preview). */
export function buildLocalUploadProps(input: {
  fileName: string;
  objectUrl: string;
  durationSec?: number;
  width?: number;
  height?: number;
  look?: EditLookId;
  degraded?: boolean;
}): AdaptedFixtureResult {
  const duration =
    typeof input.durationSec === "number" && Number.isFinite(input.durationSec) && input.durationSec > 0.2
      ? input.durationSec
      : 12;
  const fps = 30;
  const frameCount = Math.max(1, Math.round(duration * fps));
  const width = input.width && input.width > 0 ? input.width : 1080;
  const height = input.height && input.height > 0 ? input.height : 1920;

  const doc: EditDocumentInput = {
    clip_id: `local-${input.fileName.replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 24) || "upload"}`,
    fps,
    duration,
    size: [width >= height ? 1920 : 1080, width >= height ? 1080 : 1920],
    style: "p3",
    layout_segments: [
      {
        t0: 0,
        t1: duration,
        type: "single_face",
        crops: [{ track_id: 0, keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }] }],
      },
    ],
    captions: input.degraded
      ? []
      : [
          {
            t0: 0,
            t1: Math.min(duration, 3.0),
            anim: "pop",
            emphasis: [],
            words: [
              { w: "Local", t0: 0, t1: 0.9 },
              { w: "preview", t0: 0.9, t1: 1.8 },
              { w: "ready", t0: 1.8, t1: Math.min(duration, 3.0) },
            ],
          },
        ],
    scenes: [
      {
        id: "aroll",
        frames: [0, frameCount],
        locked: false,
        label: "A-roll cut",
      },
    ],
    look: {
      id: input.look || (input.degraded ? "original" : "quiet"),
      version: 1,
      seed: 1214,
    },
  };

  return adaptFixtureToEditProps({
    doc,
    sourceSrc: input.objectUrl,
    lookOverride: input.look || (input.degraded ? "original" : "quiet"),
  });
}
