"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, PenSquare } from "lucide-react";
import { posts as staticPosts, type BlogPost } from "./data";
import type { CustomBlogPost } from "./write/page";

export default function BlogListClient() {
  const [allPosts, setAllPosts] = useState<BlogPost[]>(staticPosts);

  useEffect(() => {
    try {
      const raw = localStorage.getItem("relativ_custom_blogs");
      if (raw) {
        const custom: CustomBlogPost[] = JSON.parse(raw);
        // Prepend custom posts
        const merged = [...custom, ...staticPosts.filter((s) => !custom.some((c) => c.slug === s.slug))];
        setAllPosts(merged);
      }
    } catch {}
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between pb-2">
        <span className="text-xs uppercase font-mono text-[#666E7D] tracking-wider">
          All Articles ({allPosts.length})
        </span>

        <Link
          href="/blog/write"
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[#141519] text-[#FAF8F3] hover:bg-[#2546D8] text-xs font-bold transition shadow-sm"
        >
          <PenSquare className="w-3.5 h-3.5" />
          <span>Write a Blog</span>
        </Link>
      </div>

      <div className="space-y-4">
        {allPosts.map((p) => (
          <Link
            key={p.slug}
            href={`/blog/${p.slug}`}
            className="block group p-6 rounded-xl bg-white hover:bg-[#FAF8F3] border border-[#141519]/10 hover:border-[#141519]/25 transition-all shadow-xs"
          >
            <div className="flex items-baseline gap-2.5 mb-2.5 flex-wrap text-xs text-[#666E7D]">
              <time dateTime={p.date}>{p.date}</time>
              <span>·</span>
              <span>{p.readTime}</span>
              <span>·</span>
              <span className="px-2 py-0.5 rounded bg-[#F6F3EC] border border-[#141519]/10 text-[#141519] font-medium">
                {p.tag}
              </span>
            </div>
            <h2 className="text-xl sm:text-2xl font-bold tracking-tight mb-2 text-[#141519] group-hover:text-[#2546D8] transition-colors">
              {p.title}
            </h2>
            <p className="text-sm text-[#4B5260] leading-relaxed mb-4">
              {p.dek}
            </p>
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#141519] group-hover:text-[#2546D8]">
              Read article
              <ArrowRight className="h-3.5 w-3.5 group-hover:translate-x-1 transition-transform" />
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}
