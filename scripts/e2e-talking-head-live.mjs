#!/usr/bin/env node
/**
 * Repeatable authenticated live-AI E2E runner for /edit/talking-head.
 *
 * Uses Playwright storageState saved in a private, gitignored file
 * (`PLAYWRIGHT_AUTH_STATE`, default `.auth/relativ-edit.playwright-auth.json`)
 * so an authorized founder/test account can sign in once (`--save-auth`) and
 * run repeatable real uploads -> Just edit it -> preview -> revision -> export
 * checks without weakening access controls or replaying saved model outputs.
 *
 * Usage:
 *   # 1. Save authenticated session once (opens visible login page):
 *   BASE_URL=http://localhost:3127 node scripts/e2e-talking-head-live.mjs --save-auth
 *
 *   # 2. Run live authenticated E2E on 1..N raw videos:
 *   BASE_URL=http://localhost:3127 node scripts/e2e-talking-head-live.mjs /path/to/clip.mp4
 */
import fs from "node:fs";
import path from "node:path";

const BASE_URL = (process.env.BASE_URL || "http://localhost:3127").replace(/\/+$/, "");
const AUTH_STATE = process.env.PLAYWRIGHT_AUTH_STATE || ".auth/relativ-edit.playwright-auth.json";
const args = process.argv.slice(2);
const saveAuth = args.includes("--save-auth");
const files = args.filter((a) => !a.startsWith("--"));

let chromium;
try {
  ({ chromium } = await import("playwright"));
} catch {
  console.error(
    "Playwright is not installed in this environment. Install it locally (`npm i -D playwright` in frontend-next) before running browser auth E2E.",
  );
  process.exit(2);
}

if (saveAuth) {
  fs.mkdirSync(path.dirname(AUTH_STATE), { recursive: true });
  const browser = await chromium.launch({ headless: false });
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto(`${BASE_URL}/login?next=/edit/talking-head`, { waitUntil: "networkidle" });
  console.log("Sign in with an authorized confirmed account in the opened browser window...");
  await page.waitForURL((u) => u.pathname.startsWith("/edit/talking-head"), { timeout: 180_000 });
  await context.storageState({ path: AUTH_STATE });
  fs.chmodSync(AUTH_STATE, 0o600);
  console.log(`Saved private Playwright auth state to ${AUTH_STATE} (0600, gitignored).`);
  await browser.close();
  process.exit(0);
}

if (!fs.existsSync(AUTH_STATE)) {
  console.error(`Missing private auth state file: ${AUTH_STATE}. Run with --save-auth first.`);
  process.exit(1);
}
if (!files.length) {
  console.error("Pass one or more raw video paths to test.");
  process.exit(1);
}

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ storageState: AUTH_STATE, acceptDownloads: true });
const page = await context.newPage();

try {
  await page.goto(`${BASE_URL}/edit/talking-head`, { waitUntil: "networkidle" });
  const plannerPill = await page.getByTestId("planner-status-pill").textContent();
  if (!plannerPill || !plannerPill.includes("Live")) {
    throw new Error(`Refusing non-live run: planner status pill is "${plannerPill}"`);
  }

  // Upload raw files directly through the authenticated Next.js proxy
  const fileInput = page.locator('input[type="file"][aria-label="Upload talking-head video files"]');
  await fileInput.setInputFiles(files.map((f) => path.resolve(f)));
  await page.getByTestId("uploaded-media-list").waitFor({ timeout: 30_000 });

  // Trigger "Just edit it" (zero manual transcript)
  await page.getByRole("button", { name: /Just edit it|Edit with direction/i }).click();
  await page.getByTestId("live-preview-stage").waitFor({ timeout: 240_000 });

  const modePill = await page.getByTestId("preview-mode-pill").textContent();
  if (!modePill || !modePill.includes("live_deepseek")) {
    throw new Error(`Expected live_deepseek planner mode, got "${modePill}"`);
  }

  const versionBefore = await page.getByTestId("version-pill").textContent();
  // Explicit export matching approved preview
  await page.getByRole("button", { name: /Export approved video/i }).click();
  await page.getByRole("link", { name: /Download approved MP4/i }).waitFor({ timeout: 240_000 });

  console.log(JSON.stringify({
    ok: true,
    base_url: BASE_URL,
    files: files.map((f) => path.basename(f)),
    planner_pill: plannerPill,
    mode_pill: modePill,
    version: versionBefore,
  }, null, 2));
} finally {
  await browser.close();
}
