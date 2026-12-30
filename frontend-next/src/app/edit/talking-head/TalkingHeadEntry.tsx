"use client";
import { useEffect, useState } from "react";
import { readRecording, clearRecording } from "@/lib/editor-flight";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";
import Studio from "../studio/Studio";

export default function TalkingHeadEntry({ owner }: { owner: string }) {
  const [recording] = useState(() => typeof window === "undefined" ? null :
    readRecording(new URLSearchParams(window.location.search).get("recording") ?? ""));
  useEffect(() => {
    if (recording) clearRecording(recording.id);
  }, [recording]);
  if (recording) return <EditWorkspace key={owner} draft={recording} />;
  return (
    <Studio
      owner={owner}
      mode="talking-head"
      exit={() => location.assign("/dashboard")}
    />
  );
}
