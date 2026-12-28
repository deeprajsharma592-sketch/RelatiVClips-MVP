import { describe, expect, it, vi } from "vitest";
import EditPage from "./page";
import Direct from "./studio/Direct";
import EditLanding from "@/components/edit-workspace/EditLanding";
import EditWorkspace from "@/components/edit-workspace/EditWorkspace";
import { safeAuthDestination } from "@/lib/auth-destination";

const getUser = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase/config", () => ({
  getSupabasePublicConfig: () => ({}),
}));
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: () => ({ auth: { getUser } }),
}));
vi.mock("./studio/Direct", () => ({ default: () => null }));
vi.mock("@/components/edit-workspace/EditLanding", () => ({
  default: () => null,
}));
vi.mock("@/components/edit-workspace/EditWorkspace", () => ({
  default: () => null,
}));

const user = {
  id: "creator",
  email: "creator@example.com",
  email_confirmed_at: "2026-12-01",
};
async function open(account: unknown, workspace?: string) {
  getUser.mockResolvedValueOnce({ data: { user: account } });
  return EditPage({ searchParams: Promise.resolve({ workspace }) });
}

describe("production editor access", () => {
  it("returns from sign-in to Edit", () =>
    expect(safeAuthDestination("/edit")).toBe("/edit"));
  it("keeps signed-out, anonymous and unverified users on the landing page", async () => {
    for (const account of [
      null,
      { ...user, is_anonymous: true },
      { ...user, email_confirmed_at: null },
    ])
      expect((await open(account, "studio")).type).toBe(EditLanding);
  });
  it("keeps local editing separate from tester controls", async () => {
    for (const workspace of [undefined, "studio", "playground"]) {
      const page = await open(user, workspace);
      expect(page.type).toBe(Direct);
      expect(page.props).toMatchObject({ owner: user.id, tester: false });
    }
  });
  it("preserves tester and classic entry points", async () => {
    const tester = { ...user, email: "siddharthc050505@gmail.com" };
    expect((await open(tester)).props).toMatchObject({
      interactive: true,
      playground: true,
    });
    expect((await open(tester, "studio")).props).toMatchObject({
      tester: true,
    });
    const classic = await open(user, "classic");
    expect(classic.type).toBe(EditWorkspace);
    expect(classic.props).toMatchObject({
      playground: false,
      interactive: false,
      loq: false,
    });
  });
});
