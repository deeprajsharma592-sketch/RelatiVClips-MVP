// Run after the Next production build to check the HTML Google receives.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (file) => readFileSync(new URL("../.next/server/app/" + file, import.meta.url), "utf8");
const origin = "https://www.relativclips.com";
const robots = read("robots.txt.body");
assert.ok(robots.includes("Sitemap: " + origin + "/sitemap.xml"));
const blocked = [...robots.split(/\n\s*\n/)[0].matchAll(/^Disallow: (.+)$/gm)].map((m) => m[1]);
const urls = [...read("sitemap.xml.body").matchAll(/<loc>(.*?)<\/loc>/g)].map((m) => m[1]);
assert.ok(urls.includes(origin));
assert.equal(new Set(urls).size, urls.length);
for (const url of urls) {
  const { origin: host, pathname } = new URL(url);
  assert.equal(host, origin);
  assert.notEqual(pathname, "/changelog");
  assert.ok(!blocked.some((prefix) => pathname.startsWith(prefix)), url);
  const html = read((pathname.slice(1) || "index") + ".html");
  const canonical = [...html.matchAll(/<link rel="canonical" href="([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(canonical, [url], url);
  assert.doesNotMatch(html, /<meta [^>]*name="(?:robots|googlebot)"[^>]*noindex/i, url);
}
console.log("Verified " + urls.length + " sitemap pages");
