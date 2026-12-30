import { describe, expect, it, vi } from "vitest";
import EditPage from "./page";
import Direct from "./studio/Direct";
import TalkingHeadPage from "./talking-head/page";
import TalkingHeadEntry from "./talking-head/TalkingHeadEntry";
import FacelessEntry from "./faceless/FacelessEntry";
import FacelessPage from "./faceless/page";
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
vi.mock("./faceless/FacelessEntry", () => ({ default: () => null }));
vi.mock("./studio/Direct", () => ({ default: () => null }));
vi.mock("./talking-head/TalkingHeadEntry", () => ({ default: () => null }));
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
  it("returns from sign-in to Edit modes", () => {
    expect(safeAuthDestination("/edit")).toBe("/edit");
    expect(safeAuthDestination("/edit/talking-head")).toBe("/edit/talking-head");
    expect(safeAuthDestination("/edit/faceless")).toBe("/edit/faceless");
  });

  it.each(["deeprajsharma592@gmail.com", "siddharthc050505@gmail.com"])(
    "allows %s into Talking Head, Faceless and explicit workspaces",
    async (email) => {
      const tester = { ...user, email };

      getUser.mockResolvedValueOnce({ data: { user: tester } });
      const talkingHead = await TalkingHeadPage();
      expect(talkingHead.type).toBe(TalkingHeadEntry);
      expect(talkingHead.props.owner).toBe(user.id);

      getUser.mockResolvedValueOnce({ data: { user: tester } });
      const faceless = await FacelessPage();
      expect(faceless.type).toBe(FacelessEntry);
      expect(faceless.props.owner).toBe(user.id);

      const studio = await open(tester, "studio");
      expect(studio.type).toBe(Direct);
      expect(studio.props.owner).toBe(user.id);

      const classic = await open(tester, "classic");
      expect(classic.type).toBe(EditWorkspace);
      expect(classic.props).toMatchObject({
        interactive: false,
        playground: true,
        loq: false,
      });

      const interactive = await open(tester, "interactive");
      expect(interactive.type).toBe(EditWorkspace);
      expect(interactive.props).toMatchObject({
        interactive: true,
        playground: true,
      });
    },
  );

  it("keeps the old chooser removed and denies Faceless outside the tester list", async () => {
    await expect(EditPage({ searchParams: Promise.resolve({}) })).rejects.toMatchObject({
      digest: expect.stringContaining(";/dashboard;"),
    });
    const tester = { ...user, email: "deeprajsharma592@gmail.com" };
    for (const account of [null, user, { ...tester, is_anonymous: true }, { ...tester, email_confirmed_at: null }]) {
      getUser.mockResolvedValueOnce({ data: { user: account } });
      await expect(FacelessPage()).rejects.toMatchObject({
        digest: expect.stringContaining(";/dashboard;"),
      });
    }
  });

  it.each(["studio", "classic", "other"])(
    "keeps every other account outside /edit (%s)",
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

  it("keeps unauthorized accounts outside /edit/talking-head", async () => {
    for (const account of [null, user]) {
      getUser.mockResolvedValueOnce({ data: { user: account } });
      expect((await TalkingHeadPage()).type).toBe(EditComingSoon);

    }
  });

  it("keeps the editor closed when auth fails", async () => {
    getUser.mockRejectedValueOnce(new Error("offline"));
    expect((await EditPage({ searchParams: Promise.resolve({ workspace: "studio" }) })).type).toBe(
      EditComingSoon,
    );
  });
});
