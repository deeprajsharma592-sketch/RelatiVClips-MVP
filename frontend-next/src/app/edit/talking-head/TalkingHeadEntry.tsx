"use client";
import Studio from "../studio/Studio";

export default function TalkingHeadEntry({ owner }: { owner: string }) {
  return (
    <Studio
      owner={owner}
      mode="talking-head"
      exit={() => location.assign("/edit")}
    />
  );
}
