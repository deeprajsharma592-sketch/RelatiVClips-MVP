"use client";
import { useEffect, useState } from "react";
import { readRecording, clearRecording } from "@/lib/editor-flight";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";
import UnifiedTalkingHeadWorkspace from "./UnifiedTalkingHeadWorkspace";
import Studio from "../studio/Studio";

export default function TalkingHeadEntry({ owner }: { owner: string }) {
  const [classic, setClassic] = useState(false);
  const [recording] = useState(() => typeof window === "undefined" ? null :
    readRecording(new URLSearchParams(window.location.search).get("recording") ?? ""));
  useEffect(() => {
    if (recording) clearRecording(recording.id);
  }, [recording]);
  if (recording) return <EditWorkspace key={owner} draft={recording} />;
  if (!classic) return <UnifiedTalkingHeadWorkspace owner={owner} onSwitchClassic={() => setClassic(true)} />;
  return (
    <Studio
      owner={owner}
      mode="talking-head"
      exit={() => location.assign("/dashboard")}
    />
  );
}
