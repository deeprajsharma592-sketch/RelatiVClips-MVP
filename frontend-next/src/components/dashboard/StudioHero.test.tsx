import { it, expect, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import StudioHero from "./StudioHero";
import { EditOwner } from "./EditAccess";

vi.mock("next/navigation", () => ({ useRouter: () => ({}) }));
vi.mock("@/lib/AuthContext", () => ({ useAuth: () => ({user: {id: "tester"}}) }));
vi.mock("./PreGenConfigModal", () => ({default: () => null}));

it.each(["", "another", "tester"])("checks the session against the server's editor owner %s", owner => {
  const html = renderToStaticMarkup(<EditOwner value={owner}><StudioHero/></EditOwner>);
  const modes = html.match(/<button[^>]+aria-pressed="false".*?<\/button>/g)!;
  expect(html).not.toContain("Product feedback");
  expect(modes).toHaveLength(3);
  expect(modes[1]).toContain("Clip a video");
  expect(modes[1]).not.toContain("disabled");
  for (const n of [0, 2]) {
    expect(modes[n].includes("disabled")).toBe(n === 2 || owner !== "tester");
    expect(modes[n].includes("Very soon")).toBe(n === 2 || owner !== "tester");
  }
  expect(html.includes('id="home-upload"')).toBe(owner === "tester");
  if (owner !== "tester") expect(html).toContain('aria-label="YouTube video URL"');
});
