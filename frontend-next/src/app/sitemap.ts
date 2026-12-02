import type { MetadataRoute } from "next";
import { BLOG_POSTS } from "./blog/data";

export default function sitemap(): MetadataRoute.Sitemap {
  const baseUrl = "https://relativclips.com";
  const now = new Date();

  const staticPaths = [
    "",
    "/campaigns",
    "/plans",
    "/about",
    "/contact",
    "/brands",
    "/creators",
    "/clippers",
    "/clippers/apply",
    "/blog",
    "/changelog",
    "/services",
    "/help-center",
    "/learning-center",
    "/api-access",
    "/press",
    "/process",
  ];

  const publicRoutes: MetadataRoute.Sitemap = staticPaths.map((path) => ({
    url: `${baseUrl}${path}`,
    lastModified: now,
    changeFrequency: "weekly" as const,
    priority: path === "" ? 1.0 : path === "/plans" || path === "/creators" || path === "/clippers" ? 0.9 : 0.7,
  }));

  const blogRoutes: MetadataRoute.Sitemap = BLOG_POSTS.map((post) => ({
    url: `${baseUrl}/blog/${post.slug}`,
    lastModified: now,
    changeFrequency: "monthly" as const,
    priority: 0.8,
  }));

  return [...publicRoutes, ...blogRoutes];
}
