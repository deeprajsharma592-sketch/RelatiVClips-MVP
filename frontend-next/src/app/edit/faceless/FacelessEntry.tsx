"use client";
import Studio from "../studio/Studio";

export default function FacelessEntry({ owner }: { owner: string }) {
  return (
    <Studio
      owner={owner}
      mode="faceless"
      startFaceless
      exit={() => location.assign("/edit")}
    />
  );
}
