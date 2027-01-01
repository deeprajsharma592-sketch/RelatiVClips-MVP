import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import DesktopConsent, { ConsentForm } from "./DesktopConsent";
import { loadProfile, loginUrl, parseRequest } from "./handoff";

const state = "Ab0_-Z" + "x".repeat(37);
const request = { port: "1024", state };
const profile = { id: "42", name: "A Person", email: "a@example.org" };
afterEach(() => vi.unstubAllGlobals());

it("accepts both port boundaries and preserves only validated login parameters", () => {
  expect(parseRequest(request)).toEqual(request);
  expect(parseRequest({ port: "65535", state })).toBeTruthy();
  const login = new URL(loginUrl(request), "https://relativclips.com");
  expect(login.pathname).toBe("/login");
  expect(login.searchParams.get("next")).toBe(`/auth/desktop?port=1024&state=${state}`);
});

it("rejects ambiguous or malformed callbacks", () => {
  for (const port of ["1023", "65536", "1e04", "1234@host", ["1234"], undefined])
    expect(parseRequest({ port, state })).toBeNull();
  for (const invalid of [state.slice(1), state + "x", "/" + state.slice(1), [state], undefined])
    expect(parseRequest({ ...request, state: invalid })).toBeNull();
});

it("loads only profile fields and distinguishes 401 from service failures", async () => {
  vi.stubGlobal("window", {});
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ user: { ...profile, token: "secret" } }))
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetcher);
  const signal = new AbortController().signal;
  expect(await loadProfile(signal)).toEqual(profile);
  expect(fetcher).toHaveBeenCalledWith("/api/proxy/api/v1/auth/me", expect.objectContaining({ referrerPolicy: "origin" }));
  expect(await loadProfile(signal)).toBeNull();
  await expect(loadProfile(signal)).rejects.toThrow();
});

it("withholds the form until verified and posts exactly four fields on consent", () => {
  expect(renderToStaticMarkup(<DesktopConsent {...request} />)).not.toContain("<form");
  const html = renderToStaticMarkup(<ConsentForm {...request} profile={profile} />);
  expect(html).toContain('action="http://127.0.0.1:1024/callback"');
  expect(html).toContain('method="post"');
  expect(html).toContain("application/x-www-form-urlencoded");
  expect(html).toContain(">Ab0_-Z<");
  expect(html).toContain('type="submit"');
  expect(Array.from(html.matchAll(/ name="([^"]+)"/g), m => m[1])).toEqual(["id", "name", "email", "state"]);
});
