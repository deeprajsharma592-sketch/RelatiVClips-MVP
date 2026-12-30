"use client";
import Studio from "./Studio";
export default function Direct({ owner }: { owner: string }) {
  return <Studio mode="talking-head" owner={owner} exit={() => location.assign("/dashboard")} />;
}
