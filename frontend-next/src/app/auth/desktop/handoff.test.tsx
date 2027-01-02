import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import DesktopConsent, { ConsentForm } from "./DesktopConsent";
import {
  loadProfile,
  loadSyncSnapshot,
  loginUrl,
  parseRequest,
  sanitizeAccounts,
  sanitizeAnalytics,
  sanitizeVault,
  serializeSnapshot,
} from "./handoff";

const state = "Ab0_-Z" + "x".repeat(37);
const request = { port: "1024", state };
const profile = { id: "42", name: "A Person", email: "a@example.org" };
afterEach(() => vi.unstubAllGlobals());

it("accepts both port boundaries, optional sync mode, and preserves validated login parameters", () => {
  expect(parseRequest(request)).toEqual(request);
  expect(parseRequest({ port: "65535", state })).toBeTruthy();
  expect(parseRequest({ ...request, mode: "sync" })).toEqual({ ...request, mode: "sync" });
  expect(parseRequest({ ...request, mode: "admin" })).toBeNull();
  const login = new URL(loginUrl(request), "https://relativclips.com");
  expect(login.pathname).toBe("/login");
  expect(login.searchParams.get("next")).toBe(`/auth/desktop?port=1024&state=${state}`);
  const syncLogin = new URL(loginUrl({ ...request, mode: "sync" }), "https://relativclips.com");
  expect(syncLogin.searchParams.get("next")).toBe(`/auth/desktop?port=1024&state=${state}&mode=sync`);
});

it("rejects ambiguous or malformed callbacks", () => {
  for (const port of ["1023", "65536", "1e04", "1234@host", ["1234"], undefined])
    expect(parseRequest({ port, state })).toBeNull();
  for (const invalid of [state.slice(1), state + "x", "/" + state.slice(1), [state], undefined])
    expect(parseRequest({ ...request, state: invalid })).toBeNull();
});

it("loads only profile fields and distinguishes 401 from service failures", async () => {
  vi.stubGlobal("window", {});
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ user: { ...profile, token: "secret" } }))
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetcher);
  const signal = new AbortController().signal;
  expect(await loadProfile(signal)).toEqual(profile);
  expect(fetcher).toHaveBeenCalledWith(
    "/api/proxy/api/v1/auth/me",
    expect.objectContaining({ referrerPolicy: "origin" }),
  );
  expect(await loadProfile(signal)).toBeNull();
  await expect(loadProfile(signal)).rejects.toThrow();
});

it("strips tokens, signed download URLs, and unknown platforms from sync snapshots", async () => {
  vi.stubGlobal("window", {});
  const accounts = sanitizeAccounts({
    accounts: [
      { id: "1", platform: "youtube", name: "Chan", handle: "@c", access_token: "secret", auto_publish: false },
      { id: "2", platform: "bogus", name: "Drop" },
    ],
    oauth_available: { youtube: true, instagram: false, evil: true },
  });
  expect(accounts.accounts).toHaveLength(1);
  expect(JSON.stringify(accounts)).not.toContain("secret");
  expect(accounts.oauth_available).not.toHaveProperty("evil");

  const vault = sanitizeVault({
    projects: [
      {
        id: "task-1",
        task_id: "1",
        title: "Demo",
        status: "ready",
        task_status: "complete",
        progress: 100,
        clips: [
          {
            clip_id: "c1",
            viral_title: "Clip 1",
            duration_s: 30,
            storage_url: "https://r2.example/signed?sig=secret",
            download_url: "/download/c1?ticket=secret",
            storage_key: "users/1/c1.mp4",
          },
        ],
      },
    ],
  });
  expect(JSON.stringify(vault)).not.toContain("secret");
  expect(JSON.stringify(vault)).not.toContain("storage_url");

  const analytics = sanitizeAnalytics({
    connected: true,
    accounts: [{ platform: "youtube", token: "secret" }],
    summary: { views: 5, avg_retention_pct: 12.3, published_count: 1 },
    daily: [{ date: "2027-01-01", views: 5 }, { date: "bad", views: 9 }],
    videos: [{ id: "v1", platform: "youtube", title: "Vid", views: 0, url: "https://bad" }],
  });
  expect(analytics?.daily).toEqual([{ date: "2027-01-01", views: 5, watch_time_minutes: null }]);
  expect(JSON.stringify(analytics)).not.toContain("secret");

  vi.stubGlobal("fetch", vi.fn((url: string) => {
    if (url.includes("analytics")) return Promise.resolve(Response.json({ connected: true, accounts: [{ platform: "youtube" }], daily: [], videos: [] }));
    if (url.includes("process/active")) return Promise.resolve(Response.json({ tasks: [] }));
    if (url.includes("socials/accounts")) return Promise.resolve(Response.json({ accounts: [], oauth_available: {} }));
    if (url.includes("socials/schedule")) return Promise.resolve(new Response(null, { status: 503 }));
    return Promise.resolve(Response.json({ projects: [] }));
  }));
  const snap = await loadSyncSnapshot(new AbortController().signal);
  expect(snap.analytics?.connected).toBe(true);
  expect(snap.schedule).toBeNull();
  expect(snap.jobs).toEqual([]);
  expect(snap.vault).toEqual([]);
});

it("withholds the form until verified and posts exact fields on profile vs sync consent", () => {
  expect(renderToStaticMarkup(<DesktopConsent {...request} />)).not.toContain("<form");
  const html = renderToStaticMarkup(<ConsentForm {...request} profile={profile} />);
  expect(html).toContain('action="http://127.0.0.1:1024/callback"');
  expect(html).toContain('method="post"');
  expect(html).toContain("application/x-www-form-urlencoded");
  expect(html).toContain(">Ab0_-Z<");
  expect(html).toContain('type="submit"');
  expect(Array.from(html.matchAll(/ name="([^"]+)"/g), (m) => m[1])).toEqual([
    "id",
    "name",
    "email",
    "state",
  ]);

  const snap = {
    version: 1 as const,
    synced_at: "2027-01-02T00:00:00Z",
    analytics: { connected: false, accounts: [], summary: null, daily: [], videos: [], notes: [] },
    jobs: [],
    accounts: [],
    oauth_available: null,
    schedule: [],
    vault: [],
  };
  const syncHtml = renderToStaticMarkup(
    <ConsentForm {...request} mode="sync" profile={profile} snapshot={snap} />,
  );
  expect(Array.from(syncHtml.matchAll(/ name="([^"]+)"/g), (m) => m[1])).toEqual([
    "id",
    "name",
    "email",
    "state",
    "mode",
    "snapshot",
  ]);
  expect(syncHtml).toContain("Approve &amp; Sync to Studio");
  expect(serializeSnapshot(snap).length).toBeLessThan(180 * 1024);
});
