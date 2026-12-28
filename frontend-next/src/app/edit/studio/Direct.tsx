"use client";
import Studio from "./Studio";
export default function Direct({ owner }: { owner: string }) {
  return <Studio owner={owner} exit={() => location.assign("/edit")} />;
}
