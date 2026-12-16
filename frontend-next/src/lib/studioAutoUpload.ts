import { cleanClipTitle, clipPostCopy } from "./clipPostCopy";
import { getDirectMediaUrl } from "./directMedia";
import { fetchVaultProjects, getClipCloudUrl } from "./projectStorage";
import {
  fetchScheduledPosts,
  fetchSocialAccounts,
  generateClipSocialCopy,
  type ConnectedAccount,
  type YouTubeUploadMode,
  type YouTubeVisibility,
} from "./socials";

type Preference = {
  account: string;
  channel: string;
  visibility: Exclude<YouTubeUploadMode, "off">;
  grant: string;
};

export interface StudioYouTubeUploadCandidate {
  clipId: string;
  title: string;
  description: string;
  hashtags: string;
  videoUrl: string;
  thumb?: string;
  visibility: YouTubeVisibility;
  channel: ConnectedAccount;
}

const key = (owner: string) => "relativ:youtube-upload:" + owner;

function read(owner: string): Preference | null {
  try {
    const value = JSON.parse(localStorage.getItem(key(owner)) || "null");
    return value?.grant && ["private", "unlisted", "public"].includes(value.visibility) ? value : null;
  } catch {
    return null;
  }
}

function matches(pref: Preference, channel: ConnectedAccount) {
  return channel.id === pref.account && channel.platform_account_id === pref.channel && channel.can_publish;
}

export function browserMode(owner: string, channel: ConnectedAccount): YouTubeUploadMode {
  const pref = read(owner);
  if (!pref) return "off";
  if (channel.youtube_auto_upload !== undefined || !matches(pref, channel)) {
    try { localStorage.removeItem(key(owner)); } catch {}
    return "off";
  }
  return pref.visibility;
}

export function setBrowserMode(owner: string, channel: ConnectedAccount, visibility: YouTubeUploadMode) {
  if (visibility === "off") {
    try { localStorage.removeItem(key(owner)); } catch {}
    return;
  }
  if (!channel.platform_account_id || !channel.can_publish) throw new Error("Reconnect YouTube first.");
  localStorage.setItem(
    key(owner),
    JSON.stringify({
      account: channel.id,
      channel: channel.platform_account_id,
      visibility,
      grant: crypto.randomUUID(),
    }),
  );
}

// Only arm a newly submitted Studio task. Opening an old project never grants permission.
export function armStudioUpload(owner: string, task: string, checkRequired = false) {
  try {
    const pref = read(owner);
    if (pref) {
      localStorage.setItem(key(owner) + ":pending", JSON.stringify({ task, grant: pref.grant, checkRequired }));
    }
  } catch {
    /* Storage restrictions must not block generation. */
  }
}

export async function finishStudioUpload(
  owner: string,
  task: string,
  ids: string[],
  notice: (s: string) => void,
  onReadyToConfirm?: (candidates: StudioYouTubeUploadCandidate[]) => void,
) {
  const pending = key(owner) + ":pending";
  const run = async () => {
    const job = JSON.parse(localStorage.getItem(pending) || "null");
    if (job?.task !== task) return;
    localStorage.removeItem(pending);
    const pref = read(owner);
    if (!pref || pref.grant !== job.grant) return;

    notice("Preparing your YouTube upload preview. Keep Studio open.");
    const wanted = [...new Set(ids.filter(Boolean))];
    // Cloud persistence can finish after the processing endpoint reports completion.
    let clips = await vaultBatch(task, wanted);
    for (let n = 0; n < 15 && clips.length < wanted.length; n++) {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      clips = await vaultBatch(task, wanted);
    }
    if (!clips.length) throw new Error("No saved clips");

    const { posts } = await fetchScheduledPosts();
    const ready: StudioYouTubeUploadCandidate[] = [];
    let held = 0;

    for (const clip of clips) {
      const report = clip.copyright_check;
      if (
        (job.checkRequired || report) &&
        (report?.hold !== false ||
          report.reported ||
          report.risk !== "lower" ||
          report.channel_id !== pref.channel ||
          !report.measured_seconds ||
          typeof clip.duration_s !== "number" ||
          Math.abs(report.measured_seconds - clip.duration_s) > 0.05)
      ) {
        held++;
        continue;
      }

      const id = clip.clip_id!;
      if (posts.some((p) => p.clip_id === id && p.platforms.includes("youtube") && p.status !== "cancelled")) {
        continue;
      }

      const url = getClipCloudUrl(clip) || (await getDirectMediaUrl(id));
      if (!url.startsWith("https://") || url.length > 1000) throw new Error("No direct video link");

      const { accounts } = await fetchSocialAccounts();
      const channel = accounts.find((a) => a.platform === "youtube");
      if (
        !channel ||
        channel.youtube_auto_upload !== undefined ||
        !matches(pref, channel) ||
        read(owner)?.grant !== pref.grant
      ) {
        notice("YouTube upload preparation stopped because your channel settings changed.");
        return;
      }

      let resolvedClip = clip;
      const initialCopy = clipPostCopy(clip);
      if (!initialCopy.description || !initialCopy.hashtags) {
        try {
          const generated = await generateClipSocialCopy(id, {
            title: clip.viral_title,
            caption: clip.caption,
          });
          resolvedClip = {
            ...clip,
            description: generated.description?.trim() || clip.description,
            hashtags: generated.hashtags?.trim() || clip.hashtags,
            viral_title: generated.viral_title?.trim() || clip.viral_title,
          };
        } catch {
          /* Fall back deterministically below if social-copy generation is unavailable. */
        }
      }

      const copy = clipPostCopy(resolvedClip);
      const title = cleanClipTitle(resolvedClip).slice(0, 100) || "RelatiV Short";
      ready.push({
        clipId: id,
        title,
        description: copy.description || (title !== "Key Takeaway" ? `${title}.` : "RelatiV Short highlight."),
        hashtags: copy.hashtags || "",
        videoUrl: url,
        thumb: resolvedClip.thumbnail_url || undefined,
        visibility: pref.visibility,
        channel,
      });
    }

    if (ready.length > 0) {
      onReadyToConfirm?.(ready);
      notice(
        `${ready.length} of ${wanted.length} ${wanted.length === 1 ? "clip" : "clips"} ready for YouTube confirmation.${
          held ? ` ${held} held for rights review in Clip Vault.` : ""
        }`,
      );
    } else if (held > 0) {
      notice(`${held} ${held === 1 ? "clip was" : "clips were"} held for rights review in Clip Vault.`);
    } else {
      notice("");
    }
  };

  try {
    if (typeof navigator !== "undefined" && navigator.locks) {
      await navigator.locks.request(pending, run);
    } else {
      await run();
    }
  } catch {
    notice("Couldn’t prepare YouTube upload confirmation. You can publish any clip from Clip Vault or Calendar.");
  }
}

async function vaultBatch(task: string, ids: string[]) {
  const projects = await fetchVaultProjects();
  return projects?.find((p) => p.taskId === task)?.clips.filter((c) => c.clip_id && ids.includes(c.clip_id)) ?? [];
}
