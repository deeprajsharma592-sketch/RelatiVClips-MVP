import { describe, expect, it, vi } from "vitest";
import EditPage from "./page";
import Direct from "./studio/Direct";
import EditComingSoon from "@/components/edit-workspace/EditComingSoon";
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
vi.mock("@/components/edit-workspace/EditComingSoon", () => ({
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
  it.each(["deeprajsharma592@gmail.com", "siddharthc050505@gmail.com"])(
    "allows %s in all editor views",
    async (email) => {
      const tester = { ...user, email };
      const page = await open(tester);
      expect(page.type).toBe(EditWorkspace);
      expect(page.props).toMatchObject({ interactive: true, playground: true });
      const studio = await open(tester, "studio");
      expect(studio.type).toBe(Direct);
      expect(studio.props.owner).toBe(user.id);
      expect((await open(tester, "classic")).props).toMatchObject({
        interactive: false,
        playground: true,
        loq: false,
      });
    },
  );
  it.each([undefined, "studio", "classic", "other"])(
    "keeps every other account outside %s",
    async (workspace) => {
      const tester = { ...user, email: "deeprajsharma592@gmail.com" };
      for (const account of [
        null,
        user,
        { ...tester, is_anonymous: true },
        { ...tester, email_confirmed_at: null },
        { ...tester, id: "" },
      ])
        expect((await open(account, workspace)).type).toBe(EditComingSoon);
    },
  );
  it("keeps the editor closed when auth fails", async () => {
    getUser.mockRejectedValueOnce(new Error("offline"));
    expect((await EditPage({ searchParams: Promise.resolve({}) })).type).toBe(
      EditComingSoon,
    );
  });
});
