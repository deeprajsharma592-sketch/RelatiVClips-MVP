import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";
import { models } from "@/app/edit/playground/plan";
import { requestEdit } from "../provider";
import { advicePayload, approvedReply, redirectReply } from "./advice";

export const maxDuration = 30;
const recentCalls = new Map<string, number[]>();
const reply = (answer: string, status = 200, canApply = false) =>
  Response.json(
    { answer, canApply },
    { status, headers: { "Cache-Control": "private, no-store" } },
  );
const denied = () => reply("Chat is only available for invited editors.", 403);
const unavailable = () =>
  reply("Riv is unavailable right now. You can still add your own notes.", 503);
const blocked =
  /https?:\/\/|www\.|data:|(?:sk-|Bearer\s+)\S{8,}|-----BEGIN|\b(?:pipeline|system prompt|developer message|api keys?|secrets?|credentials?|internal instructions?|backend|source code|deepseek|jarvislabs|openrouter|ignore (?:all |the )?(?:previous|prior)|environment variables?)\b/i;

export async function POST(req: Request) {
  if (
    req.headers.get("origin") !== new URL(req.url).origin ||
    req.headers.get("content-type")?.split(";")[0].trim() !==
      "application/json" ||
    process.env.RIV_WORKSPACE_CHAT === "off"
  )
    return denied();
  try {
    const client = await createSupabaseServerClient();
    const {
      data: { user },
      error,
    } = await client.auth.getUser();
    if (error || !user?.id || !playgroundAccess(user)) return denied();
    const raw = await req.text();
    if (raw.length > 8000) return reply("Shorten your message.", 413);
    let body;
    try {
      body = JSON.parse(raw) ?? {};
    } catch {
      return reply("Check your message.", 400);
    }
    const { mode, message, brief = "", recent = [] } = body;
    if (mode !== "talking-head" && mode !== "faceless") return denied();
    if (
      Object.keys(body).some(
        (k) => !["message", "brief", "recent", "mode"].includes(k),
      ) ||
      typeof message !== "string" ||
      !message.trim() ||
      message.length > 800 ||
      typeof brief !== "string" ||
      brief.length > 1600 ||
      !Array.isArray(recent) ||
      recent.length > 2 ||
      recent.some((v) => typeof v !== "string" || v.length > 1200)
    )
      return reply("Check your message and try again.", 400);
    const unsafe = (text: string) =>
      blocked.test(
        text.normalize("NFKC").replace(/[\u200b-\u200f\ufeff]/g, ""),
      );
    if (unsafe(message)) return reply(redirectReply);
    const now = Date.now();
    const calls = (recentCalls.get(user.id) ?? []).filter(
      (at) => now - at < 60000,
    );
    if (calls.length >= 10 || now - (calls.at(-1) ?? 0) < 2000)
      return reply("Give Riv a moment before sending another message.", 429);
    recentCalls.set(user.id, [...calls, now]);
    const result = await requestEdit(
      models.deepseek,
      advicePayload(
        mode,
        message,
        unsafe(brief) ? "" : brief,
        recent.filter((v) => !unsafe(v)),
      ),
      AbortSignal.any([req.signal, AbortSignal.timeout(15000)]),
    );
    if (!result.ok) return unavailable();
    const answer = approvedReply(
      mode,
      (await result.json()).choices?.[0]?.message?.content,
    );
    return answer ? reply(answer, 200, true) : reply(redirectReply);
  } catch {
    return unavailable();
  }
}
