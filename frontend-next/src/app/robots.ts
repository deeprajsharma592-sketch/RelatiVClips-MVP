import { PUBLIC_ORIGIN } from "@/lib/public-origin";
import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  const disallow = [
    "/api/",
    "/account",
    "/admin",
    "/brands/dashboard",
    "/brands/campaigns",
    "/clippers/dashboard",
    "/clippers/clips",
    "/clippers/campaigns",
    "/creators/dashboard",
    "/login",
    "/signup",
    "/reset-password",
    "/forgot-password",
    "/verify-email",
    "/auth/",
    "/dashboard",
    "/editor/",
    "/process",
    "/checkout",
  ];

  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        disallow,
      },
      {
        userAgent: [
          "GPTBot",
          "OAI-SearchBot",
          "ChatGPT-User",
          "ClaudeBot",
          "anthropic-ai",
          "PerplexityBot",
          "Google-Extended",
        ],
        allow: "/",
        disallow,
      },
    ],
    sitemap: `${PUBLIC_ORIGIN}/sitemap.xml`,
  };
}
