import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import sitemap from "../sitemap";
import { posts, postBodies } from "./data";
import { discoveryPosts } from "./discovery-posts";

it.each(discoveryPosts)("publishes $slug with matching discovery metadata", (post) => {
  const path = "/blog/" + post.slug;
  expect(posts.filter(item => item.slug === post.slug)).toEqual([post]);
  expect(postBodies[post.slug]).toBeTruthy();
  const entries = sitemap().filter(item => item.url.endsWith(path));
  expect(entries).toHaveLength(1);
  expect(entries[0].lastModified).toEqual(new Date(post.date));
  expect(readFileSync("public/llms.txt", "utf8")).toContain(entries[0].url);
  expect(readFileSync("public" + post.cover).toString("ascii", 8, 12)).toBe("WEBP");
});
