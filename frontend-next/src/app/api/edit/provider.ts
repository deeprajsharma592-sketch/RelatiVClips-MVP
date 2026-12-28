import { getVercelOidcTokenSync } from "@vercel/oidc";
import { models } from "@/app/edit/playground/plan";

export async function requestEdit(
  model: string,
  payload: object,
  signal?: AbortSignal,
) {
  const jarvis = model === models.deepseek;
  const token = jarvis
    ? process.env.RIV_JARVISLABS_API_KEY?.trim()
    : process.env.AI_GATEWAY_API_KEY || getVercelOidcTokenSync();
  if (!token) {
    console.error("Edit provider credential missing", model);
    throw new Error("Missing provider credential");
  }
  const response = await fetch(
    jarvis
      ? "https://models.jarvislabs.net/v1/chat/completions"
      : "https://ai-gateway.vercel.sh/v1/chat/completions",
    {
      method: "POST",
      redirect: "error",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      signal,
      cache: "no-store",
      body: JSON.stringify({
        ...payload,
        model,
        ...(jarvis ? { reasoning_effort: "none" } : {}),
      }),
    },
  );
  if (!response.ok)
    console.error("Edit provider rejected request", model, response.status);
  return response;
}
