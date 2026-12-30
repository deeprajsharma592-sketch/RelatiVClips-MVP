"use client";
import { useEffect, useState } from "react";
import { readRecording, clearRecording } from "@/lib/editor-flight";
import Studio from "../studio/Studio";

export default function FacelessEntry({ owner }: { owner: string }) {
  const [draft] = useState(() => typeof window === "undefined" ? null :
    readRecording(new URLSearchParams(window.location.search).get("recording") ?? ""));
  useEffect(() => {
    if (draft) clearRecording(draft.id);
  }, [draft]);
  return (
    <Studio
      owner={owner}
      mode="faceless"
      brief={draft?.brief}
      startFaceless
      exit={() => location.assign("/dashboard")}
    />
  );
}
