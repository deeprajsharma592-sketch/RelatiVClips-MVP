"use client";

import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/lib/AuthContext";
import { browserMode, setBrowserMode } from "@/lib/studioAutoUpload";
import { Loader2 } from "lucide-react";
import { YoutubeIcon } from "./SocialAccountsView";
import {
  fetchSocialAccounts,
  updateSocialAccount,
  type ConnectedAccount,
  type YouTubeUploadMode,
} from "@/lib/socials";
import type { CalendarCache } from "@/lib/calendarCache";

type Props = {
  cache?: CalendarCache;
  copyrightCheck?: boolean;
  onSaving?: (saving: boolean) => void;
  onConnect?: () => void;
};

// Both Analytics and the clip setup dialog read the same channel preference.
export default function YouTubeAutoUpload({ cache, onSaving, onConnect, copyrightCheck }: Props) {
  const { user } = useAuth();
  const owner = user?.id;
  const cachedAccounts = cache?.accounts.read();
  const cachedYoutube = cachedAccounts
    ? (cachedAccounts.accounts.find((a) => a.platform === "youtube") ?? null)
    : undefined;
  const [localMode, setLocalMode] = useState<YouTubeUploadMode>(() =>
    cachedYoutube && owner ? browserMode(owner, cachedYoutube) : "off"
  );
  const [channel, setChannel] = useState<ConnectedAccount | null | undefined>(cachedYoutube);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  const request = useRef(0);
  useEffect(() => {
    const id = ++request.current;
    let active = true;
    const load = cache ? cache.accounts.refresh() : fetchSocialAccounts();
    load
      .then(({ accounts }) => {
        if (!active || id !== request.current) return;
        const account = accounts.find((a) => a.platform === "youtube") ?? null;
        setChannel(account);
        setLocalMode(account && owner ? browserMode(owner, account) : "off");
        setError("");
      })
      .catch(() => {
        if (active && id === request.current) setError("Couldn’t load YouTube settings.");
      });
    return () => {
      active = false;
    };
  }, [cache, reload, owner]);

  // A channel may have been connected from the setup dialog in a separate tab.
  useEffect(() => {
    const refresh = () => {
      if (!saving) setReload((value) => value + 1);
    };
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [saving]);

  const browserOnly = channel?.youtube_auto_upload === undefined;
  const mode = channel?.youtube_auto_upload ?? localMode;
  const enabled = mode !== "off";
  const ready = channel?.can_publish && channel.platform_account_id;

  async function save(next: YouTubeUploadMode) {
    if (!channel || !owner || saving) return;
    request.current++;
    setSaving(true);
    onSaving?.(true);
    setError("");
    try {
      if (browserOnly) {
        setBrowserMode(owner, channel, next);
        setLocalMode(browserMode(owner, channel));
        return;
      }
      const { account } = await updateSocialAccount(channel.id, {
        youtube_auto_upload: next,
        expected_channel_id: channel.platform_account_id ?? undefined,
      });
      if (account.youtube_auto_upload !== next) {
        throw new Error("YouTube settings changed. Refresh to check the current preference.");
      }
      setChannel(account);
      cache?.updateAccounts((list) => list.map((item) => (item.id === account.id ? account : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t save YouTube settings.");
    } finally {
      setSaving(false);
      onSaving?.(false);
    }
  }

  return (
    <section className="rounded-xl border border-[#141519]/10 bg-[#FAF8F3] p-3.5 text-xs text-[#141519]">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-1.5 font-semibold">
            <YoutubeIcon className="size-4 shrink-0 text-red-600" /> Auto-upload new clips to YouTube
          </h3>
          <p className="mt-1 text-[11px] leading-snug text-[#666E7D]">
            {channel === undefined
              ? error
                ? ""
                : "Checking your channel…"
              : !ready
                ? "Connect a YouTube channel with upload access to use this feature."
                : copyrightCheck
                  ? `Only lower-risk clips ${enabled ? "will open for YouTube upload" : "can be prepared for YouTube"} on ${channel.handle}. Review other clips in Clip Vault.`
                  : enabled
                    ? `Ready clips open for one-click YouTube confirmation to ${channel.handle} as soon as generation finishes.`
                    : `Prepare new clips for ${channel.handle} automatically with an AI title, description, and hashtags. Starts private.`}
          </p>
          {browserOnly && ready && (
            <p className="mt-1 text-[11px] leading-snug text-[#4B5260]">
              Saved in this browser only. Keep Studio open until generation finishes.
            </p>
          )}
        </div>
        {channel !== undefined && (ready || enabled) ? (
          <button
            type="button"
            role="switch"
            aria-label="Auto-upload new clips to YouTube"
            aria-checked={enabled}
            disabled={saving}
            onClick={() => save(enabled ? "off" : "private")}
            className={`flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full p-0.5 transition-colors disabled:opacity-60 ${
              enabled ? "bg-emerald-600" : "bg-[#D6D0C2]"
            }`}
          >
            <span
              className={`grid size-5 place-items-center rounded-full bg-white shadow-sm transition-transform ${
                enabled ? "translate-x-5" : ""
              }`}
            >
              {saving && <Loader2 size={12} className="animate-spin" />}
            </span>
          </button>
        ) : channel !== undefined ? (
          onConnect ? (
            <button type="button" onClick={onConnect} className="font-semibold text-emerald-700 cursor-pointer">
              Connect
            </button>
          ) : (
            <a
              href="/dashboard?tab=socials"
              target="_blank"
              rel="noopener noreferrer"
              className="font-semibold text-emerald-700"
            >
              Connect
            </a>
          )
        ) : null}
      </div>
      {enabled && ready && (
        <label className="mt-3 flex items-center justify-between gap-2 border-t border-black/10 pt-2">
          <span>Visibility for new uploads</span>
          <select
            value={mode}
            disabled={saving}
            onChange={(e) => save(e.target.value as YouTubeUploadMode)}
            className="min-w-0 max-w-[60%] rounded-lg border border-black/10 bg-white px-2 py-1.5"
          >
            <option value="private">Private · Only you</option>
            <option value="unlisted">Unlisted · Anyone with the link</option>
            <option value="public">Public · Everyone</option>
          </select>
        </label>
      )}
      {error && (
        <p role="alert" className="mt-2 text-rose-700">
          {error}{" "}
          <button type="button" className="underline cursor-pointer" onClick={() => setReload((n) => n + 1)}>
            Refresh
          </button>
        </p>
      )}
    </section>
  );
}
