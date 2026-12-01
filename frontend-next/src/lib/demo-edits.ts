/**
 * Demo edit documents used by /editor/demo and the unit tests.
 *
 * They are ordinary edit.json payloads (docs/AGENTIC_EDIT.md §0.1), not a
 * second format. The demo page exists so the browser composition can be
 * inspected without a signed media ticket.
 */

import type { EditDocument } from "./edit-document";

export const DEMO_SOURCE_URL = "/videos/audience-network.mp4";

const meta = { schema_version: "1.0.0", hashes: {} };

export const DEMO_SINGLE_FACE: EditDocument = {
  clip_id: "demo_single_face",
  fps: 30,
  size: [1080, 1920],
  duration: 5.04,
  source: { path: "public/videos/audience-network.mp4", sha256: "demo" },
  layout_segments: [
    {
      t0: 0,
      t1: 2.6,
      type: "single_face",
      crops: [
        {
          track_id: 1,
          keyframes: [
            { t: 0, x: 0.31, y: 0.06, w: 0.29, h: 0.92 },
            { t: 2.6, x: 0.34, y: 0.05, w: 0.29, h: 0.92 },
          ],
        },
      ],
    },
    {
      t0: 2.6,
      t1: 5.04,
      type: "single_face",
      crops: [
        {
          track_id: 1,
          keyframes: [
            { t: 2.6, x: 0.33, y: 0.04, w: 0.29, h: 0.92 },
            { t: 5.04, x: 0.3, y: 0.06, w: 0.29, h: 0.92 },
          ],
        },
      ],
    },
  ],
  captions: [
    {
      t0: 0.15,
      t1: 0.95,
      words: [
        { w: "nobody", t0: 0.15, t1: 0.45 },
        { w: "told", t0: 0.45, t1: 0.68 },
        { w: "you", t0: 0.68, t1: 0.95 },
      ],
      emphasis: [0],
      anim: "pop",
      style: "hormozi",
    },
    {
      t0: 1.1,
      t1: 2.1,
      words: [
        { w: "$10,000", t0: 1.1, t1: 1.55 },
        { w: "in", t0: 1.55, t1: 1.72 },
        { w: "30 days", t0: 1.72, t1: 2.1 },
      ],
      emphasis: [0],
      anim: "bounce_scale",
      style: "hormozi",
    },
    {
      t0: 2.45,
      t1: 3.55,
      words: [
        { w: "this", t0: 2.45, t1: 2.7 },
        { w: "is", t0: 2.7, t1: 2.85 },
        { w: "the hook", t0: 2.85, t1: 3.55 },
      ],
      emphasis: [2],
      anim: "swipe_up",
      style: "hormozi",
    },
    {
      t0: 3.8,
      t1: 5.0,
      words: [
        { w: "watch", t0: 3.8, t1: 4.15 },
        { w: "the", t0: 4.15, t1: 4.35 },
        { w: "crop", t0: 4.35, t1: 5.0 },
      ],
      emphasis: [2],
      anim: "blur_scale",
      style: "hormozi",
    },
  ],
  matte_ranges: [],
  hero_text: [],
  fx: [
    { t: 0.2, type: "shake", intensity: 0.5, dur: 0.65, seed: 7 },
    { t: 1.2, type: "punch_zoom", intensity: 0.7, dur: 0.55, seed: 3 },
    { t: 2.9, type: "punch_zoom", intensity: 0.45, dur: 0.4, seed: 4 },
  ],
  sfx: [
    { t: 0.2, id: "hit", lufs: -16 },
    { t: 1.2, id: "whoosh", lufs: -22 },
    { t: 2.5, id: "whoosh", lufs: -24 },
  ],
  meta,
};

export const DEMO_STACK: EditDocument = {
  clip_id: "demo_stack_2",
  fps: 30,
  size: [1080, 1920],
  duration: 5.04,
  source: { path: "public/videos/audience-network.mp4", sha256: "demo" },
  layout_segments: [
    {
      t0: 0,
      t1: 5.04,
      type: "stack_2",
      crops: [
        {
          track_id: 1,
          keyframes: [{ t: 0, x: 0.02, y: 0.08, w: 0.36, h: 0.62 }],
        },
        {
          track_id: 2,
          keyframes: [{ t: 0, x: 0.58, y: 0.12, w: 0.36, h: 0.62 }],
        },
      ],
    },
  ],
  captions: [
    {
      t0: 0.2,
      t1: 1.2,
      words: [
        { w: "two", t0: 0.2, t1: 0.55 },
        { w: "people", t0: 0.55, t1: 1.0 },
        { w: "stacked", t0: 1.0, t1: 1.2 },
      ],
      emphasis: [2],
      anim: "swipe_left",
      style: "clean",
    },
    {
      t0: 2.2,
      t1: 3.4,
      words: [
        { w: "different", t0: 2.2, t1: 2.7 },
        { w: "tracks", t0: 2.7, t1: 3.1 },
        { w: "no dupes", t0: 3.1, t1: 3.4 },
      ],
      emphasis: [2],
      anim: "pop",
      style: "clean",
    },
  ],
  matte_ranges: [],
  hero_text: [],
  fx: [{ t: 1.9, type: "punch_zoom", intensity: 0.6, dur: 0.45, seed: 5 }],
  sfx: [{ t: 1.9, id: "whoosh", lufs: -22 }],
  meta,
};

export const DEMO_BLUR_FIT: EditDocument = {
  clip_id: "demo_blur_fit",
  fps: 30,
  size: [1080, 1920],
  duration: 5.04,
  source: { path: "public/videos/audience-network.mp4", sha256: "demo" },
  layout_segments: [
    {
      t0: 0,
      t1: 5.04,
      type: "blur_fit",
      crops: [
        {
          track_id: 1,
          keyframes: [{ t: 0, x: 0, y: 0, w: 1, h: 1 }],
        },
      ],
    },
  ],
  captions: [
    {
      t0: 0.2,
      t1: 1.4,
      words: [
        { w: "no", t0: 0.2, t1: 0.45 },
        { w: "faces", t0: 0.45, t1: 0.9 },
        { w: "no bars", t0: 0.9, t1: 1.4 },
      ],
      emphasis: [2],
      anim: "swipe_up",
      style: "karaoke",
    },
    {
      t0: 2.3,
      t1: 3.5,
      words: [
        { w: "blur", t0: 2.3, t1: 2.7 },
        { w: "fit", t0: 2.7, t1: 3.0 },
        { w: "fills 9:16", t0: 3.0, t1: 3.5 },
      ],
      emphasis: [2],
      anim: "pop",
      style: "karaoke",
    },
  ],
  matte_ranges: [],
  hero_text: [],
  fx: [{ t: 0.2, type: "shake", intensity: 0.35, dur: 0.5, seed: 11 }],
  sfx: [{ t: 0.2, id: "hit", lufs: -18 }],
  meta,
};

export const DEMO_EDITS: Record<string, { doc: EditDocument; sourceUrl: string }> = {
  demo: { doc: DEMO_SINGLE_FACE, sourceUrl: DEMO_SOURCE_URL },
  demo_single_face: { doc: DEMO_SINGLE_FACE, sourceUrl: DEMO_SOURCE_URL },
  demo_stack: { doc: DEMO_STACK, sourceUrl: DEMO_SOURCE_URL },
  demo_blur: { doc: DEMO_BLUR_FIT, sourceUrl: DEMO_SOURCE_URL },
};
