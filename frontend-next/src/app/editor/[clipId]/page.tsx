"use client";

import Link from "next/link";
import { use, useEffect, useMemo, useState } from "react";
import { AlertCircle, ArrowLeft } from "lucide-react";
import EditStudio from "@/components/studio/EditStudio";
import type { Clip } from "@/types";
import { DEMO_EDITS } from "@/lib/demo-edits";
import { useAuth } from "@/lib/AuthContext";
import { fetchVaultProjects, getStoredProjects, type StoredProject } from "@/lib/projectStorage";

function findClipInProjects(projects: StoredProject[], clipId: string): Clip | null {
  for (const project of projects) {
    const match = (project.clips || []).find((clip) => clip.clip_id === clipId);
    if (match) return match;
  }
  return null;
}

export default function EditorPage({ params }: { params: Promise<{ clipId: string }> }) {
  const { clipId: rawClipId } = use(params);
  const clipId = decodeURIComponent(rawClipId);
  const demo = DEMO_EDITS[clipId];
  const { user, loading: authLoading } = useAuth();
  const [clip, setClip] = useState<Clip | null>(null);
  const [ready, setReady] = useState(false);
  const [initialTime, setInitialTime] = useState(0);
  const [initialPaused, setInitialPaused] = useState(false);

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const requested = Number(query.get("t"));
    if (Number.isFinite(requested) && requested > 0) setInitialTime(requested);
    if (query.get("paused") === "1") setInitialPaused(true);
    if (demo) {
      setReady(true);
      return;
    }
    if (authLoading) return;
    let cancelled = false;
    const localMatch = findClipInProjects(getStoredProjects(user?.id), clipId);
    if (localMatch) {
      setClip(localMatch);
      setReady(true);
      return;
    }
    if (!user?.id) {
      setClip(null);
      setReady(true);
      return;
    }
    void fetchVaultProjects().then((serverProjects) => {
      if (cancelled) return;
      setClip(serverProjects ? findClipInProjects(serverProjects, clipId) : null);
      setReady(true);
    });
    return () => {
      cancelled = true;
    };
  }, [clipId, demo, authLoading, user?.id]);

  const demoClip = useMemo<Clip | null>(() => {
    if (!demo) return null;
    return {
      clip_id: demo.doc.clip_id,
      start: 0,
      end: demo.doc.duration,
      duration_s: demo.doc.duration,
      caption: "Browser composition demo",
      viral_title: "Composition demo",
      hashtags: "",
      file_path: demo.sourceUrl,
      file_size_mb: 0,
      created_at: "",
    };
  }, [demo]);

  if (!ready) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#08090C] text-[#F4F1E8]">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-white/15 border-t-amber-300" />
      </div>
    );
  }

  if (demoClip && demo) {
    return (
      <EditStudio
        clip={demoClip}
        demoDoc={demo.doc}
        demoSource={demo.sourceUrl}
        initialTime={initialTime}
        initialPaused={initialPaused}
      />
    );
  }

  if (!clip) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#08090C] px-6 text-[#F4F1E8]">
        <div className="max-w-md rounded-2xl border border-white/10 bg-[#101116] p-6">
          <div className="mb-3 grid size-10 place-items-center rounded-xl border border-rose-400/25 bg-rose-400/10">
            <AlertCircle className="size-5 text-rose-300" />
          </div>
          <h1 className="text-base font-semibold">Clip not found in this browser</h1>
          <p className="mt-2 text-sm leading-6 text-[#8B8D95]">
            The studio keeps clip metadata in local storage. Open the dashboard, select the clip, then choose
            “Open in Studio Editor”. Demo documents are available at <code className="text-amber-200">/editor/demo</code>.
          </p>
          <Link
            href="/dashboard"
            className="mt-5 inline-flex items-center gap-2 rounded-lg border border-white/10 px-3 py-2 text-xs text-[#C9CAD0] hover:bg-white/5"
          >
            <ArrowLeft className="size-3.5" /> Back to dashboard
          </Link>
        </div>
      </div>
    );
  }

  return <EditStudio clip={clip} initialTime={initialTime} initialPaused={initialPaused} />;
}
