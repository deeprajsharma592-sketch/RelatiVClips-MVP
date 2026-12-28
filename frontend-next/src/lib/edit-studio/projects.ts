import { documentGraphics } from "./renderer/edit-math";
import { apiPath } from "../apiBase";
import { EditApiError, type EditProjectPayload } from "./api-client";
import { applyDensityLevel, isValidHexAccent, type SavedLookSnapshot } from "./preferences";
import type { EditDocumentInput, EditLookId, RelatiVEditProps } from "./renderer/types";

export interface LookSettings {
  density: import("./preferences").MotionDensityLevel;
  brandAccent: string;
  sfxVolume: number;
  sfxMuted: boolean;
}

export const defaultSettings: LookSettings = {
  density: "illustrated", brandAccent: "#2546D8", sfxVolume: 1, sfxMuted: false,
};

export interface StudioProject {
  settings: LookSettings;
  id: string;
  title: string;
  revision: string;
  run: string;
  look: EditLookId;
  lowMotion: boolean;
}

export async function editRequest<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  signal?.throwIfAborted();
  const response = await fetch(apiPath("/api/v1/edit/" + path), {
    credentials: "include", cache: "no-store", signal,
    ...(body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }),
  });
  const data = await response.json().catch(() => null);
  signal?.throwIfAborted();
  if (!response.ok || !data) {
    throw new EditApiError(response.status, typeof data?.detail === "string" ? data.detail : data?.detail?.errors?.[0] || `Edit request failed (${response.status})`);
  }
  return data;
}

export async function draftDocument(run: string, signal: AbortSignal) {
  const path = "runs/" + encodeURIComponent(run);
  for (;;) {
    const {status, error} = await editRequest<{status: string; error?: string}>(path, undefined, signal);
    if (status === "done") return editRequest<EditDocumentInput>(path + "/document", undefined, signal);
    if (status !== "running" && status !== "queued") throw new Error(error || "Processing " + status);
    signal.throwIfAborted();
    await new Promise<void>((resolve, reject) => {
      const abort = () => {
        clearTimeout(timer);
        reject(signal.reason);
      };
      const timer = setTimeout(() => {
        signal.removeEventListener("abort", abort);
        resolve();
      }, 1500);
      signal.addEventListener("abort", abort, {once: true});
    });
    signal.throwIfAborted();
  }
}

export class RecordingUnavailable extends Error {
  constructor(title: string) {
    super(`Choose “${title}” again to rebuild a new project with your saved Look. The original project will stay unchanged.`);
  }
}

function missing(error: unknown) {
  return error instanceof EditApiError && (error.status === 404 || error.status === 410);
}

// Revision listings contain metadata only. Resolve the owned project first, then
// try the original run and finally the clip lookup (which can outlive a run).
export async function openStudioProject(p: StudioProject, signal: AbortSignal) {
  const {project} = await editRequest<{project: EditProjectPayload}>(
    "projects/" + encodeURIComponent(p.id), undefined, signal,
  );
  signal.throwIfAborted();
  if (project.id !== p.id || !project.clip_id) throw new Error("Invalid project link.");
  if (project.latest_revision_id !== p.revision) {
    throw new Error("A newer revision exists. Open it in the browser that saved it.");
  }
  const clip = encodeURIComponent(project.clip_id);
  const src = apiPath("/api/v1/edit/" + clip + "/source");
  let doc: EditDocumentInput;
  let run = p.run;
  try {
    doc = await draftDocument(run, signal);
    signal.throwIfAborted();
    const source = await fetch(src, {method: "HEAD", signal, credentials: "include", cache: "no-store"});
    if (!source.ok) throw new EditApiError(source.status, "Could not verify the recording. Try opening it again.");
  } catch (error) {
    signal.throwIfAborted();
    if (!missing(error)) throw error;
    const data = await editRequest<{
      clip_id: string; run_id: string; source_available: boolean; edit: EditDocumentInput;
    }>(clip, undefined, signal).catch(e => {
      if (missing(e)) throw new RecordingUnavailable(p.title);
      throw e;
    });
    signal.throwIfAborted();
    if (data.clip_id !== project.clip_id) throw new Error("This draft belongs to a different recording.");
    if (data.source_available !== true || !data.edit) throw new RecordingUnavailable(p.title);
    doc = data.edit;
    run = data.run_id || run;
  }
  if (doc.clip_id !== project.clip_id) throw new Error("This draft belongs to a different recording.");
  return {doc, src, project: {...p, run}};
}

// The public clip response redacts the server path. Revision validation needs
// a nonempty reference. Keep this public reference out of render requests,
// where the backend resolves the actual file by clip ID.
export function revisionDocument(doc: EditDocumentInput): EditDocumentInput {
  if (doc.source?.path || !doc.source) return doc;
  return {...doc, source: {...doc.source, path: "/api/v1/edit/" + encodeURIComponent(doc.clip_id) + "/source"}};
}

function validLook(look: unknown): look is EditLookId {
  return look === "illustrated" || look === "original" || look === "quiet";
}

function cleanSettings(settings?: Partial<LookSettings>): LookSettings {
  const {density, brandAccent, sfxVolume, sfxMuted} = settings || {};
  return {
    density: density === "minimal" || density === "balanced" ? density : "illustrated",
    brandAccent: typeof brandAccent === "string" && isValidHexAccent(brandAccent) ? brandAccent.trim() : defaultSettings.brandAccent,
    sfxVolume: typeof sfxVolume === "number" && sfxVolume >= 0 && sfxVolume <= 1 ? sfxVolume : 1,
    sfxMuted: sfxMuted === true,
  };
}

// Whitelist bookmark fields on both read and write. Never persist documents,
// object URLs, source paths, or recordings alongside the project links.
export function projectLinks(value: unknown): StudioProject[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap(p => {
    if (!p || ![p.id, p.run, p.revision].every(id => typeof id === "string" && /^[a-zA-Z0-9_-]+$/.test(id))
        || typeof p.title !== "string" || !validLook(p.look)) return [];
    return [{id: p.id, title: p.title, revision: p.revision, run: p.run,
      look: p.look, lowMotion: p.lowMotion === true, settings: cleanSettings(p.settings)}];
  });
}

export function studioLibrary(owner: string, storage: Pick<Storage, "getItem" | "setItem">) {
  const projectsKey = "relativ.edit.projects." + owner;
  const looksKey = "relativ.edit.looks." + owner;
  return {
    projects: () => projectLinks(JSON.parse(storage.getItem(projectsKey) || "[]")),
    saveProjects: (list: StudioProject[]) => storage.setItem(projectsKey, JSON.stringify(projectLinks(list))),
    looks(): SavedLookSnapshot[] {
      const list = JSON.parse(storage.getItem(looksKey) || "[]");
      if (!Array.isArray(list)) return [];
      return list.filter(item => item && validLook(item.lookId) && typeof item.name === "string" && typeof item.id === "string")
        .map(item => ({...item, ...cleanSettings(item)}));
    },
    saveLooks: (list: SavedLookSnapshot[]) => storage.setItem(looksKey, JSON.stringify(list)),
  };
}

// Keep the base document intact so switching back to Illustrated restores every layer.
export function lookDocument(base: EditDocumentInput, look: EditLookId, lowMotion: boolean, settings = defaultSettings): EditDocumentInput {
  const illustrated = look === "illustrated";
  return {
    ...base,
    ...(base.graphics ? {graphics: applyDensityLevel(base, settings.density).graphics} : {}),
    ...(illustrated ? {} : {hero_text: [], fx: [], sfx: [], matte_ranges: []}),
    ...(settings.sfxMuted ? {sfx: []} : {}),
    ...(look === "original" ? {captions: []} : {}),
    ...(look === "quiet" ? {style: "p3"} : {}),
    meta: {...base.meta, style_overrides: {
      ...base.meta?.style_overrides,
      ...(!illustrated ? {broll_cutaways: []} : {}),
      ...(look === "quiet" ? {style: "p3"} : {}),
      motion_density: settings.density, brand_accent: settings.brandAccent,
      sfx_volume: settings.sfxVolume, sfx_muted: settings.sfxMuted,
      studio_look: look, low_motion: lowMotion,
    }},
  };
}

export function recordingDuration(url: string, signal: AbortSignal) {
  return new Promise<number>((resolve, reject) => {
    const video = document.createElement("video");
    const finish = () => {
      const duration = video.duration;
      signal.removeEventListener("abort", finish);
      video.onloadedmetadata = video.onerror = null;
      video.removeAttribute("src");
      video.load();
      if (signal.aborted) reject(signal.reason);
      else if (Number.isFinite(duration) && duration > 0.1) resolve(duration);
      else reject(new Error("Cannot read recording duration. Try an MP4 with H.264 video."));
    };
    signal.addEventListener("abort", finish, {once: true});
    video.onloadedmetadata = video.onerror = finish;
    video.preload = "metadata";
    video.src = url;
  });
}

export function draftPreview(doc: EditDocumentInput, sourceSrc: string): RelatiVEditProps {
  const fps = doc.fps || 30;
  const scenes = doc.scenes?.length ? doc.scenes : doc.layout_segments.map((segment, i) => ({
    id: "segment-" + i, label: "Scene " + (i + 1), locked: false,
    frames: [Math.round(segment.t0 * fps), Math.round(segment.t1 * fps)] as [number, number],
  }));
  return {
    doc: {...doc, scenes, graphics: documentGraphics(doc)}, sourceSrc,
    brollUrls: Object.fromEntries((doc.meta?.style_overrides?.broll_cutaways || [])
      .filter(({src}) => /^[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*$/.test(src))
      .map(({src}) => [src, apiPath("/api/v1/edit/broll/" + encodeURIComponent(src))])),
    matteUrls: Object.fromEntries((doc.matte_ranges || []).flatMap(({proxy_path: path, enabled}) =>
      enabled && path && /^\/api\/v1\/edit\/matte\/[a-f0-9]{64}\/cutout_\d+_proxy\.webm$/i.test(path)
        ? [[path, apiPath(path)]] : [])),
    sfxUrls: Object.fromEntries((doc.sfx || []).map(({id}) =>
      [id, apiPath("/api/v1/edit/sfx/" + encodeURIComponent(id))])),
  };
}
