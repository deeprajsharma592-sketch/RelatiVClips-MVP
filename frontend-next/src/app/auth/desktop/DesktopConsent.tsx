"use client";

import React, { useEffect, useState } from "react";
import { loadProfile, loginUrl, type DesktopRequest, type Profile } from "./handoff";

export function ConsentForm({ port, state, profile }: DesktopRequest & { profile: Profile }) {
  return (
    <form method="post" action={`http://127.0.0.1:${port}/callback`}
      encType="application/x-www-form-urlencoded" className="space-y-5">
      <p>Share your account ID, name and email with RelatiV Desktop on this computer?</p>
      <p className="break-words"><strong>{profile.name}</strong><br />{profile.email}</p>
      <p>Only connect if you started this request and the desktop app shows the same code.</p>
      <p className="text-center font-mono text-3xl tracking-widest">{state.slice(0, 6)}</p>
      <input type="hidden" name="id" value={profile.id} />
      <input type="hidden" name="name" value={profile.name} />
      <input type="hidden" name="email" value={profile.email} />
      <input type="hidden" name="state" value={state} />
      <button type="submit" className="w-full rounded-md bg-[#2546D8] p-3 font-medium text-white">
        Connect RelatiV Desktop
      </button>
      <button type="button" className="w-full underline" onClick={() => window.location.replace("/")}>Cancel</button>
    </form>
  );
}

export default function DesktopConsent({ port, state }: DesktopRequest) {
  const [result, setResult] = useState<Profile | "error" | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function check() {
      if (window.top !== window.self) throw new Error("Embedded request");
      const profile = await loadProfile(signal);
      if (signal.aborted) return;
      if (profile) setResult(profile);
      else window.location.replace(loginUrl({ port, state }));
    }
    void check().catch(() => { if (!signal.aborted) setResult("error"); });
    return () => controller.abort();
  }, [port, state]);

  if (!result) return <p role="status">Checking your account…</p>;
  if (result === "error") return <p role="alert">Couldn’t verify your account. Start again in RelatiV Desktop.</p>;
  return <ConsentForm port={port} state={state} profile={result} />;
}
