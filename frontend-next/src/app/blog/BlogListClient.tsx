"use client";

import { useSyncExternalStore } from "react";
import Link from "next/link";
import { PenSquare } from "lucide-react";
import type { CustomBlogPost } from "./write/page";

function subscribe(notify: () => void) {
  window.addEventListener("storage", notify);
  return () => window.removeEventListener("storage", notify);
}

function snapshot() {
  try {
    return localStorage.getItem("relativ_custom_blogs");
  } catch {
    return null;
  }
}

function readDrafts(raw: string | null): CustomBlogPost[] {
  try {
    const saved = JSON.parse(raw || "[]");
    return Array.isArray(saved)
      ? saved.filter(post => typeof post?.title === "string" && typeof post?.content === "string")
      : [];
  } catch {
    return [];
  }
}

export default function BlogListClient() {
  const drafts = readDrafts(useSyncExternalStore(subscribe, snapshot, () => null));

  return (
    <aside className="mt-10 text-sm text-[#4B5260]">
      {drafts.length > 0 && <h2 className="mb-3 font-semibold">Saved on this device</h2>}
      {drafts.map(post => (
        <details key={post.slug} className="mb-4">
          <summary className="cursor-pointer">{post.title}</summary>
          <p className="mt-3 max-w-prose whitespace-pre-wrap">{post.content}</p>
        </details>
      ))}
      <Link href="/blog/write" className="inline-flex items-center gap-2 hover:underline">
        <PenSquare size={15} /> Write a local draft
      </Link>
    </aside>
  );
}
