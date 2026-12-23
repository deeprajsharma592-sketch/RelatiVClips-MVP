import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { MetadataRoute } from "next";
import { BENCHMARK_STATUS } from "@/lib/benchmark";
import { DEMO_SOURCES } from "@/lib/demo-clips";
import { posts } from "./blog/data";
import { USE_CASES } from "@/lib/useCases";

export default function sitemap(): MetadataRoute.Sitemap {
  const baseUrl = PUBLIC_ORIGIN;

  const staticPaths = [
    "",
    "/demos",
    "/tools/youtube-shorts-maker",
    "/campaigns",
    "/plans",
    "/about",
    "/contact",
    "/brands",
    "/creators",
    "/clippers",
    "/clippers/apply",
    "/blog",
    "/services",
    "/help-center",
    "/learning-center",
    "/api-access",
    "/press",
    ...(BENCHMARK_STATUS === "published" ? ["/benchmark"] : []),
    "/features/creator-taste",
    "/personalization",
    "/use-cases",
    "/privacy",
    "/terms",
    "/youtube-api-services",
  ];

  const publicRoutes: MetadataRoute.Sitemap = staticPaths.map((path) => ({
    url: `${baseUrl}${path}`,
    ...(path === "" || path === "/blog" ? { lastModified: new Date(posts[0].date) } : {}),
    ...(path === "/features/creator-taste" ? { lastModified: new Date("2026-12-23") } : {}),
    changeFrequency: "weekly" as const,
    priority: path === "" ? 1.0 : path === "/plans" || path === "/creators" || path === "/clippers" ? 0.9 : 0.7,
  }));

  const blogRoutes: MetadataRoute.Sitemap = posts.map((post) => ({
    url: `${baseUrl}/blog/${post.slug}`,
    lastModified: new Date(post.modified ?? post.date),
    changeFrequency: "monthly" as const,
    priority: 0.8,
  }));

  const demoRoutes: MetadataRoute.Sitemap = DEMO_SOURCES.map((source) => ({
    url: `${baseUrl}/demos/${source.id}`,
    changeFrequency: "weekly" as const,
    priority: 0.8,
  }));

  const useCaseRoutes: MetadataRoute.Sitemap = USE_CASES.map((useCase) => ({
    url: `${baseUrl}/use-cases/${useCase.slug}`,
    changeFrequency: "monthly" as const,
    priority: 0.8,
  }));

  return [...publicRoutes, ...demoRoutes, ...useCaseRoutes, ...blogRoutes];
}
