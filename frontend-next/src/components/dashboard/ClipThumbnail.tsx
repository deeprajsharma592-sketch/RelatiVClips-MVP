"use client";

import { useState } from "react";
import type { Clip } from "@/types";
import { apiPath } from "@/lib/apiBase";

function normalizeThumbnailUrl(value: string) {
  if (/^https?:\/\//i.test(value)) return value;
  const path = value.startsWith("/") ? value : `/${value}`;
  return path.startsWith("/api/proxy/") ? path : apiPath(path);
}

export default function ClipThumbnail({
  clip,
  sourceUrl,
  alt = "",
  className,
}: {
  clip: Clip | null | undefined;
  sourceUrl?: string;
  alt?: string;
  className: string;
}) {
  const urls = [
    sourceUrl ? normalizeThumbnailUrl(sourceUrl) : "",
    clip?.thumbnail_url ? normalizeThumbnailUrl(clip.thumbnail_url) : "",
    clip?.clip_id ? apiPath(`/thumbnail/${encodeURIComponent(clip.clip_id)}`) : "",
  ];
  const candidates = [...new Set(urls.filter(Boolean))];
  const candidatesKey = candidates.join("|");
  const [failedState, setFailedState] = useState<{ key: string; index: number }>({
    key: candidatesKey,
    index: 0,
  });

  const candidateIndex = failedState.key === candidatesKey ? failedState.index : 0;
  const src = candidates[candidateIndex];
  if (!src) return null;
  return (
    <img
      src={src}
      alt={alt}
      className={className}
      loading="lazy"
      onError={() =>
        setFailedState((prev) => ({
          key: candidatesKey,
          index: prev.key === candidatesKey ? prev.index + 1 : 1,
        }))
      }
    />
  );
}
