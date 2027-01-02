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
 *   # 2. Run live authenticated E2E on two or more raw takes including alternates:
 *   BASE_URL=http://localhost:3127 node scripts/e2e-talking-head-live.mjs /path/to/first.mp4 /path/to/alternate.mp4
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import os from "node:os";
import fs from "node:fs";
import path from "node:path";

const BASE_URL = (process.env.BASE_URL || "http://localhost:3127").replace(/\/+$/, "");
const AUTH_STATE = process.env.PLAYWRIGHT_AUTH_STATE || ".auth/relativ-edit.playwright-auth.json";
const args = process.argv.slice(2);
const saveAuth = args.includes("--save-auth");
const files = args.filter((a) => !a.startsWith("--"));

let chromium;
try {
  ({ chromium } = createRequire(new URL("../frontend-next/package.json", import.meta.url))("playwright"));
} catch {
  console.error(
    "Playwright is not installed in this environment. Install it locally (`npm i -D playwright` in frontend-next) before running browser auth E2E.",
  );
  process.exit(2);
}

if (saveAuth) {
  fs.mkdirSync(path.dirname(AUTH_STATE), { recursive: true });
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL, headless: false });
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto(`${BASE_URL}/login?next=/edit/talking-head`, { waitUntil: "networkidle" });
  console.log("Sign in with an authorized confirmed account in the opened browser window...");
  await page.waitForURL((u) => u.pathname.startsWith("/edit/talking-head"), { timeout: 180_000 });
  fs.writeFileSync(AUTH_STATE, JSON.stringify(await context.storageState()), { mode: 0o600 });
  fs.chmodSync(AUTH_STATE, 0o600);
  console.log(`Saved private Playwright auth state to ${AUTH_STATE} (0600, gitignored).`);
  await browser.close();
  process.exit(0);
}

if (!fs.existsSync(AUTH_STATE)) {
  console.error(`Missing private auth state file: ${AUTH_STATE}. Run with --save-auth first.`);
  process.exit(1);
}
if (files.length < 2) {
  console.error("Pass multiple raw takes including alternates to test.");
  process.exit(1);
}

const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL, headless: true });
const context = await browser.newContext({ storageState: AUTH_STATE, acceptDownloads: true, viewport: { width: 1800, height: 1200 }, deviceScaleFactor: 3 });
const page = await context.newPage();

try {
  await page.goto(`${BASE_URL}/edit/talking-head`, { waitUntil: "networkidle" });
  const plannerPill = await page.getByTestId("planner-status-pill").textContent();
  if (!plannerPill || !plannerPill.startsWith("Live ·")) {
    throw new Error(`Refusing non-live run: planner status pill is "${plannerPill}"`);
  }

  // Upload raw files directly through the authenticated Next.js proxy
  const fileInput = page.locator('input[type="file"][aria-label="Upload talking-head video files"]');
  await fileInput.setInputFiles(files.map((f) => path.resolve(f)));
  await page.getByTestId("uploaded-media-list").waitFor({ timeout: 30_000 });

  const button = name => page.getByRole("button", { name, exact: true }).first();
  const stage = page.getByTestId("live-preview-stage");
  async function action(suffix, locator, method = "POST") {
    const response = page.waitForResponse(r => r.request().method() === method &&
      new URL(r.url()).pathname.endsWith("/" + suffix), { timeout: 240000 });
    await locator.click();
    const r = await response;
    assert(r.ok(), suffix + " failed " + r.status());
    return r.json();
  }

  const job = await action("jobs", page.getByRole("button", {name:/Just edit it|Edit with direction/i}));
  const completed = await page.waitForResponse(async r => {
    if (!r.url().endsWith("/jobs/" + job.job_id)) return false;
    return ["completed","failed"].includes((await r.json()).status);
  }, {timeout: 310000});
  const session = (await completed.json()).result;
  assert.equal(session?.model_mode, "live_deepseek");
  assert.match(session.model_used, /deepseek-v4\.1-flash-(1214|1017)/);
  const vision = session.semantic_vision;
  assert(vision.available && !vision.partial && vision.status === "live_vlm" && !vision.cache_hit);
  assert(vision.model.includes("qwen") && vision.observations.length > 0);
  assert(session.transcription_meta.length === files.length && session.transcription_meta.every(t =>
    t.word_count > 0 && /whisper/i.test(t.provider + t.model)));
  await stage.waitFor({state:"visible"});
  const [locked, target] = session.timeline.scenes;
  assert(target && session.alternate_takes.length);
  await action("lock", button("Lock scene " + locked.id));
  await page.getByRole("complementary", {name:"Scenes and cut plan"}).getByRole("button", {name:/^2\./}).click();
  await page.getByLabel("Revision instruction").fill("Change only this scene to a gentle speaker push-in with zoom_amount 0.035. Preserve timing.");
  const revised = await action("revise", button("Apply to preview"));
  assert.deepEqual(revised.changed_scene_ids, [target.id]);
  assert.deepEqual(revised.timeline.scenes[0], locked);
  assert.notDeepEqual(revised.timeline.scenes[1], target);
  await action("lock", button("Unlock scene " + locked.id));
  const restored = await action("restore-take", button("Restore take"));
  assert.notEqual(restored.source_map_hash, revised.source_map_hash);
  assert(restored.semantic_vision.refreshed_count > 0 && !restored.semantic_vision.partial);
  const approved = await action("undo", button("Undo revision"));
  assert.equal(approved.source_map_hash, revised.source_map_hash);
  assert.deepEqual(approved.timeline.scenes, revised.timeline.scenes);
  assert.deepEqual(approved.semantic_vision.observations, revised.semantic_vision.observations);

  await page.getByRole("tab", { name: "Preferences" }).click();
  await page.getByLabel("Memory scope").selectOption("creator_defaults");
  await page.getByLabel("Preference key").fill("caption_y");
  await page.getByLabel("Preference value").fill("0.76");
  const saved = await action("memory", button("Save preference"), "PUT");
  assert.equal(saved.creator_defaults.caption_y, 0.76);
  await page.getByRole("tab", { name: "Director & Export" }).click();

  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rv-live-"));
  const duration = approved.timeline.duration;
  const seek = async t => {
    await page.getByLabel("Seek timeline").evaluate((el, value) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
      el.dispatchEvent(new Event("input", {bubbles:true}));
    }, t);
    await page.waitForFunction(target => {
      const stage = document.querySelector('[data-testid="live-preview-stage"]');
      const active = stage?.querySelector(`video[data-source-id="${stage.dataset.activeSourceId}"]`);
      return active && !active.seeking && active.readyState >= 2 &&
        Math.abs(Number(stage.dataset.cutTime) - target) < .02 &&
        Math.abs(active.currentTime - Number(stage.dataset.sourceTime)) < .05;
    }, t, { timeout: 10000 });
    const original = page.getByRole("button", {name:"Show original footage"});
    const before = await stage.evaluate(el => {
      const video = el.querySelector(`video[data-source-id="${el.dataset.activeSourceId}"]`);
      return {time: video.currentTime, count: el.querySelectorAll("video").length, id: video.dataset.sourceId};
    });
    for (const view of ["original", "edit"]) {
      await original.click();
      assert.equal(await stage.evaluate((el, {view, before}) => {
        const videos = [...el.querySelectorAll("video")];
        const active = videos.find(v => v.dataset.sourceId === before.id);
        return el.dataset.view === view && active && !active.seeking &&
          videos.length === before.count && videos.filter(v => !v.muted).length <= 1 &&
          Math.abs(active.currentTime - before.time) < .02 &&
          (view !== "original" || (getComputedStyle(active).objectFit === "contain" &&
           !el.querySelector('[data-testid="preview-incoming-layer"]')));
      }, {view, before}), true);
    }
    // Allow Chrome to paint the newly decoded frame before taking a screenshot.
    await page.evaluate(() => new Promise(resolve =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));

  };
  // captureStream cannot attach audio meters before a take has loaded.
  await page.waitForFunction(ids => {
    const videos = [...document.querySelectorAll('[data-testid="live-preview-stage"] video')];
    return ids.every(id => videos.some(v => v.dataset.sourceId === id && v.readyState >= 2));
  }, approved.source_map.spans.map(span => span.source_id), { timeout: 30000 });
  await seek(0);
  await button("Play preview").click();
  const samples = await stage.evaluate(async (el, seconds) => {
    const videos = [...el.querySelectorAll("video")];
    const ctx = new AudioContext();
    await ctx.resume();
    const meters = videos.map(v => {
      const analyser = ctx.createAnalyser();
      const stream = v.captureStream();
      if (!stream.getAudioTracks().length) return null;
      ctx.createMediaStreamSource(stream).connect(analyser);
      return analyser;
    });
    const out = [];
    const start = performance.now();
    while ((performance.now()-start)/1000 < seconds - 0.25) {
      const active = videos.findIndex(v => !v.muted && !v.paused && v.readyState >= 2);
      const buf = new Float32Array(2048);
      meters[active]?.getFloatTimeDomainData(buf);
      out.push({t:(performance.now()-start)/1000, active, rms:Math.sqrt(buf.reduce((a,x)=>a+x*x,0)/buf.length)});
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    await ctx.close();
    return out;
  }, duration);
  if (await button("Pause preview").isVisible()) await button("Pause preview").click();
  // Tenths are representable by both the 0.01s scrubber and the 30fps export.
  const times = [...new Set([.15,.5,.85].map(f => Math.round(duration*f*10)/10))];
  await page.evaluate(() => document.fonts.ready);
  for (const t of times) {
    await seek(t);
    await stage.evaluate(el => el.scrollIntoView({block:"center"}));
    const visible = await stage.evaluate(el => {
      const box = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + 4));
    });
    assert(visible, "Toolbar obscures preview");
    await stage.screenshot({
      style:'[data-testid="live-preview-stage"]{position:fixed!important;top:80px!important;left:200px!important;z-index:9999!important;width:360px!important;height:640px!important;border:0!important;border-radius:0!important}',
      path:path.join(dir, t+".png"),
    });
  }
  const exportJob = await action("export-jobs", button("Export approved video"));
  assert(exportJob.job_id);
  const link = page.getByRole("link", { name: /Download approved MP4/i });
  await link.waitFor({timeout: 310000});
  const download = page.waitForEvent("download");
  await link.click();
  await (await download).saveAs(path.join(dir, "export.mp4"));
  fs.writeFileSync(path.join(dir, "preview.json"), JSON.stringify({duration, times, samples}));
  const retained = await action("memory", button("New edit"), "GET");
  assert.equal(retained.creator_defaults.caption_y, 0.76);
  await fileInput.waitFor({state:"attached"});
  assert.equal(await fileInput.evaluate(el => el.files.length), 0);
  assert.equal(await page.getByTestId("uploaded-media-list").count(), 0);
  console.log("Private capture", dir);
  const metrics = JSON.parse(execFileSync("python3", [path.resolve("scripts/verify-live-edit.py"), dir], {encoding:"utf8"}));
  console.log(JSON.stringify({ok:true, dir, model:session.model_used, revision:revised.model_used,
    vision:vision.status, observations:vision.observations.length, metrics}, null, 2));
} finally {
  await browser.close();
}
