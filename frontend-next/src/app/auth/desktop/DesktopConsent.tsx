"use client";

import React, { useEffect, useState } from "react";
import {
  loadProfile,
  loadSyncSnapshot,
  loginUrl,
  serializeSnapshot,
  type DesktopRequest,
  type DesktopSnapshot,
  type Profile,
} from "./handoff";

function SyncSummary({ snapshot }: { snapshot: DesktopSnapshot }) {
  const items = [
    snapshot.analytics ? `Analytics (${snapshot.analytics.videos.length} uploads)` : "Analytics unavailable",
    snapshot.jobs ? `Jobs (${snapshot.jobs.length} active)` : "Jobs unavailable",
    snapshot.accounts ? `Social accounts (${snapshot.accounts.length} connected)` : "Social accounts unavailable",
    snapshot.schedule ? `Calendar (${snapshot.schedule.length} posts)` : "Calendar unavailable",
    snapshot.vault ? `Clip Vault (${snapshot.vault.length} projects)` : "Clip Vault unavailable",
  ];
  return (
    <ul className="space-y-1 rounded-md border border-black/10 bg-white/70 px-4 py-3 text-sm">
      {items.map((label) => (
        <li key={label}>{label}</li>
      ))}
    </ul>
  );
}

export function ConsentForm({
  port,
  state,
  mode,
  profile,
  snapshot,
}: DesktopRequest & { profile: Profile; snapshot?: DesktopSnapshot }) {
  const isSync = mode === "sync" && snapshot !== undefined;
  return (
    <form
      method="post"
      action={`http://127.0.0.1:${port}/callback`}
      encType="application/x-www-form-urlencoded"
      className="space-y-5"
    >
      <p>
        {isSync
          ? "Sync a read-only copy of your RelatiV workspace to RelatiV Studio on this computer?"
          : "Share your account ID, name and email with RelatiV Desktop on this computer?"}
      </p>
      <p className="break-words">
        <strong>{profile.name}</strong>
        <br />
        {profile.email}
      </p>
      {isSync && <SyncSummary snapshot={snapshot} />}
      {isSync && (
        <p className="text-xs text-[#4a4d57]">
          No passwords, sign-in tokens, download links, or publishing permissions leave your browser.
        </p>
      )}
      <p>Only connect if you started this request and the desktop app shows the same code.</p>
      <p className="text-center font-mono text-3xl tracking-widest">{state.slice(0, 6)}</p>
      <input type="hidden" name="id" value={profile.id} />
      <input type="hidden" name="name" value={profile.name} />
      <input type="hidden" name="email" value={profile.email} />
      <input type="hidden" name="state" value={state} />
      {isSync && (
        <>
          <input type="hidden" name="mode" value="sync" />
          <input type="hidden" name="snapshot" value={serializeSnapshot(snapshot)} />
        </>
      )}
      <button type="submit" className="w-full rounded-md bg-[#2546D8] p-3 font-medium text-white">
        {isSync ? "Approve & Sync to Studio" : "Connect RelatiV Desktop"}
      </button>
      <button
        type="button"
        className="w-full underline"
        onClick={() => window.location.replace("/")}
      >
        Cancel
      </button>
    </form>
  );
}

export default function DesktopConsent({ port, state, mode }: DesktopRequest) {
  const [result, setResult] = useState<
    { profile: Profile; snapshot?: DesktopSnapshot } | "syncing" | "error" | null
  >(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function check() {
      if (window.top !== window.self) throw new Error("Embedded request");
      const profile = await loadProfile(signal);
      if (signal.aborted) return;
      if (!profile) {
        window.location.replace(loginUrl({ port, state, mode }));
        return;
      }
      if (mode === "sync") {
        setResult("syncing");
        const snapshot = await loadSyncSnapshot(signal);
        if (signal.aborted) return;
        setResult({ profile, snapshot });
      } else {
        setResult({ profile });
      }
    }
    void check().catch(() => {
      if (!signal.aborted) setResult("error");
    });
    return () => controller.abort();
  }, [port, state, mode]);

  if (!result) return <p role="status">Checking your account…</p>;
  if (result === "syncing") return <p role="status">Loading your RelatiV workspace…</p>;
  if (result === "error") {
    return <p role="alert">Couldn’t verify your account. Start again in RelatiV Desktop.</p>;
  }
  return (
    <ConsentForm
      port={port}
      state={state}
      mode={mode}
      profile={result.profile}
      snapshot={result.snapshot}
    />
  );
}
