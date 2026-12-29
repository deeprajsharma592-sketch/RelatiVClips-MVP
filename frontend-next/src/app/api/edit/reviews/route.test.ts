import { afterEach, describe, expect, it, vi } from "vitest";
import { scriptCuts } from "@/app/edit/studio/faceless";
import type { SavedReview } from "@/app/edit/studio/review";
import { DELETE, GET, POST } from "./route";

const { from, getUser } = vi.hoisted(() => ({
  from: vi.fn(),
  getUser: vi.fn(),
}));

vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServerClient: async () => ({ auth: { getUser }, from }),
}));

const origin = "https://www.relativclips.com";
const endpoint = `${origin}/api/edit/reviews`;
const validUuid = "11111111-2222-4333-8444-555555555555";

// Exact Studio.tsx moment + Feedback.tsx form payload shape
const studioReview = {
  time: 4.2,
  source: 6.5,
  scene: 2,
  version: 3,
  preview: true,
  projectType: "tutorial",
  tier: "go",
  effect: "assembly",
  category: "Motion graphics",
  skill: "Faceless",
  score: 4,
  note: "  Keep the exploded assembly rotating steadily.  ",
};

const cleanedStudioReview = {
  ...studioReview,
  note: "Keep the exploded assembly rotating steadily.",
};

function mockTester(
  id = "tester-user-1",
  overrides: Partial<{
    email: string;
    email_confirmed_at?: string;
    is_anonymous?: boolean;
  }> = {},
) {
  getUser.mockResolvedValue({
    data: {
      user: {
        id,
        email: "deeprajsharma592@gmail.com",
        email_confirmed_at: "2026-01-01T00:00:00Z",
        is_anonymous: false,
        ...overrides,
      },
    },
  });
}

function makeWriteRequest(
  method: "POST" | "DELETE",
  body: Record<string, unknown> | string = {
    id: validUuid,
    ...(method === "POST" ? { review: studioReview } : {}),
  },
  {
    reqOrigin = origin,
    contentType = "application/json",
  }: { reqOrigin?: string | null; contentType?: string | null } = {},
) {
  const headers: Record<string, string> = {};
  if (reqOrigin !== null) headers.origin = reqOrigin;
  if (contentType !== null) headers["content-type"] = contentType;
  return new Request(endpoint, {
    method,
    headers,
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

function mockSelectQuery(result: { data: unknown; error: unknown }) {
  const query = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    order: vi.fn().mockReturnThis(),
    limit: vi.fn(async () => result),
  };
  from.mockReturnValue(query);
  return query;
}

function mockInsertTable(result: { error: unknown }) {
  const table = {
    insert: vi.fn(async () => result),
  };
  from.mockReturnValue(table);
  return table;
}

function mockDeleteTable(result: { error: unknown }) {
  const eqId = vi.fn(async () => result);
  const eqOwner = vi.fn(() => ({ eq: eqId }));
  const del = vi.fn(() => ({ eq: eqOwner }));
  const table = { delete: del };
  from.mockReturnValue(table);
  return { table, del, eqOwner, eqId };
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("/api/edit/reviews origin, content-type, and auth gates", () => {
  it("rejects mismatched/missing origin and non-JSON content-type on POST and DELETE before auth", async () => {
    for (const [method, handler] of [
      ["POST", POST],
      ["DELETE", DELETE],
    ] as const) {
      const badOrigin = await handler(
        makeWriteRequest(method, undefined, {
          reqOrigin: "https://evil.example",
        }),
      );
      expect(badOrigin.status).toBe(403);
      expect(await badOrigin.json()).toEqual({
        error: "Could not sync feedback.",
      });

      const missingOrigin = await handler(
        makeWriteRequest(method, undefined, { reqOrigin: null }),
      );
      expect(missingOrigin.status).toBe(403);

      for (const contentType of [null, "text/plain", "multipart/form-data"]) {
        const badType = await handler(
          makeWriteRequest(method, undefined, { contentType }),
        );
        expect(badType.status).toBe(403);
      }
    }

    expect(getUser).not.toHaveBeenCalled();
    expect(from).not.toHaveBeenCalled();
  });

  it("accepts case-insensitive application/json with charset parameters on POST and DELETE", async () => {
    mockTester();
    mockInsertTable({ error: null });
    const postRes = await POST(
      makeWriteRequest("POST", undefined, {
        contentType: "Application/JSON; charset=utf-8",
      }),
    );
    expect(postRes.status).toBe(200);
    expect(await postRes.json()).toEqual({ ok: true });

    mockDeleteTable({ error: null });
    const delRes = await DELETE(
      makeWriteRequest("DELETE", undefined, {
        contentType: "APPLICATION/JSON;charset=UTF-8",
      }),
    );
    expect(delRes.status).toBe(200);
    expect(await delRes.json()).toEqual({ ok: true });
  });

  it("rejects unauthenticated, unconfirmed, anonymous, and non-tester users across GET, POST, and DELETE", async () => {
    const deniedUsers = [
      null,
      {
        id: "u1",
        email: "deeprajsharma592@gmail.com",
        email_confirmed_at: undefined,
        is_anonymous: false,
      },
      {
        id: "u2",
        email: "deeprajsharma592@gmail.com",
        email_confirmed_at: "2026-01-01T00:00:00Z",
        is_anonymous: true,
      },
      {
        id: "u3",
        email: "outsider@example.com",
        email_confirmed_at: "2026-01-01T00:00:00Z",
        is_anonymous: false,
      },
    ];

    for (const user of deniedUsers) {
      getUser.mockResolvedValue({ data: { user } });

      const getRes = await GET(new Request(endpoint, { method: "GET" }));
      expect(getRes.status).toBe(403);
      expect(await getRes.json()).toEqual({
        error: "Could not sync feedback.",
      });

      const postRes = await POST(makeWriteRequest("POST"));
      expect(postRes.status).toBe(403);

      const delRes = await DELETE(makeWriteRequest("DELETE"));
      expect(delRes.status).toBe(403);
    }

    expect(from).not.toHaveBeenCalled();
  });
});

describe("/api/edit/reviews GET contract for Studio and Feedback", () => {
  it("supports headerless Studio GET and Feedback JSON GET, scopes by owner_id, sanitizes rows, and sets private no-store", async () => {
    mockTester("studio-owner-7");
    const query = mockSelectQuery({
      data: [
        {
          id: validUuid,
          review: {
            ...studioReview,
            owner_id: "spoofed-owner",
            brief: "private brief",
          },
        },
        {
          id: "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
          review: {
            ...studioReview,
            category: "NotAValidArea",
          },
        },
        {
          id: "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff",
          review: null,
        },
      ],
      error: null,
    });

    // Studio.tsx illustrateScript() GET has no origin or content-type header
    const studioRes = await GET(
      new Request(endpoint, { method: "GET", cache: "no-store" }),
    );
    expect(studioRes.status).toBe(200);
    expect(studioRes.headers.get("Cache-Control")).toBe("private, no-store");
    const rows = (await studioRes.json()) as SavedReview[];
    expect(rows).toEqual([{ id: validUuid, review: cleanedStudioReview }]);

    expect(from).toHaveBeenCalledWith("riv_reviews");
    expect(query.select).toHaveBeenCalledWith("id,review");
    expect(query.eq).toHaveBeenCalledWith("owner_id", "studio-owner-7");
    expect(query.order).toHaveBeenCalledWith("created_at", {
      ascending: false,
    });
    expect(query.limit).toHaveBeenCalledWith(60);

    // Verify response shape works directly with Studio.tsx scriptCuts()
    const cuts = scriptCuts(
      [{ start: 0, end: 8, zoom: 1, muted: false, title: "" }],
      0,
      "[0] The corridor narrows\n[4] Freight trains pass through",
      rows,
      { note: "", votes: {} },
      "tutorial",
    );
    expect(cuts.length).toBeGreaterThanOrEqual(2);

    // Feedback.tsx remote("GET") sends Content-Type: application/json
    const feedbackRes = await GET(
      new Request(endpoint, {
        method: "GET",
        headers: { "Content-Type": "application/json" },
      }),
    );
    expect(feedbackRes.status).toBe(200);
    expect(await feedbackRes.json()).toEqual(rows);
  });

  it("returns 503 when riv_reviews select fails", async () => {
    mockTester("studio-owner-err");
    mockSelectQuery({
      data: null,
      error: { message: "connection terminated" },
    });

    const res = await GET(new Request(endpoint, { method: "GET" }));
    expect(res.status).toBe(503);
    expect(await res.json()).toEqual({ error: "Could not sync feedback." });
  });
});

describe("/api/edit/reviews POST contract, validation, idempotency, and DB failures", () => {
  it("stores sanitized Feedback.tsx payload and strips extra fields before insert", async () => {
    mockTester("tester-post-1");
    const table = mockInsertTable({ error: null });

    const res = await POST(
      makeWriteRequest("POST", {
        id: validUuid,
        owner_id: "spoofed-owner",
        review: {
          ...studioReview,
          skill: "",
          effect: "none",
          owner_id: "spoofed-nested",
          messages: ["private chat"],
        },
      }),
    );

    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(from).toHaveBeenCalledWith("riv_reviews");
    expect(table.insert).toHaveBeenCalledWith({
      id: validUuid,
      review: {
        ...cleanedStudioReview,
        skill: "",
        effect: "none",
      },
    });
  });

  it("treats duplicate UUID insert (23505) as idempotent success for Feedback.tsx retries", async () => {
    mockTester("tester-post-retry");
    mockInsertTable({
      error: { code: "23505", message: "duplicate key value" },
    });

    const res = await POST(makeWriteRequest("POST"));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
  });

  it("returns 503 on non-duplicate DB insert errors", async () => {
    mockTester("tester-post-db-err");
    mockInsertTable({
      error: { code: "42501", message: "new row violates RLS policy" },
    });

    const res = await POST(makeWriteRequest("POST"));
    expect(res.status).toBe(503);
    expect(await res.json()).toEqual({ error: "Could not sync feedback." });
  });

  it("returns 413 when raw UTF-8 byte length exceeds 16000 bytes", async () => {
    mockTester("tester-post-big");
    // 5000 4-byte emoji = 10000 UTF-16 code units (<16000), 20000 UTF-8 bytes (>16000)
    const multiByteBody = JSON.stringify({
      id: validUuid,
      review: { ...studioReview, note: "😀".repeat(5000) },
    });
    expect(multiByteBody.length).toBeLessThan(16000);
    expect(new TextEncoder().encode(multiByteBody).byteLength).toBeGreaterThan(
      16000,
    );

    const res = await POST(makeWriteRequest("POST", multiByteBody));
    expect(res.status).toBe(413);
    expect(await res.json()).toEqual({ error: "Could not sync feedback." });
    expect(from).not.toHaveBeenCalled();
  });

  it("returns 400 for malformed JSON, non-UUID ids, and invalid review fields without touching DB", async () => {
    mockTester("tester-post-bad");

    const invalidBodies: Array<Record<string, unknown> | string> = [
      "{bad-json",
      "null",
      "[]",
      { review: studioReview },
      { id: "not-a-uuid", review: studioReview },
      { id: validUuid, review: null },
      { id: validUuid, review: { ...studioReview, category: "Unknown" } },
      { id: validUuid, review: { ...studioReview, skill: "TH9" } },
      { id: validUuid, review: { ...studioReview, note: "   " } },
      { id: validUuid, review: { ...studioReview, note: "bad\0null" } },
      { id: validUuid, review: { ...studioReview, note: "a".repeat(1201) } },
      { id: validUuid, review: { ...studioReview, score: 0 } },
      { id: validUuid, review: { ...studioReview, score: 4.5 } },
      { id: validUuid, review: { ...studioReview, score: 6 } },
      { id: validUuid, review: { ...studioReview, tier: "ultra" } },
      { id: validUuid, review: { ...studioReview, projectType: "bad-type!" } },
      { id: validUuid, review: { ...studioReview, effect: "BadEffect" } },
      { id: validUuid, review: { ...studioReview, time: -1 } },
      { id: validUuid, review: { ...studioReview, source: 302 } },
      { id: validUuid, review: { ...studioReview, scene: 0 } },
      { id: validUuid, review: { ...studioReview, version: 101 } },
      { id: validUuid, review: { ...studioReview, preview: "yes" } },
    ];

    for (const payload of invalidBodies) {
      const res = await POST(makeWriteRequest("POST", payload));
      expect(res.status).toBe(400);
      expect(await res.json()).toEqual({ error: "Could not sync feedback." });
    }

    expect(from).not.toHaveBeenCalled();
  });
});

describe("/api/edit/reviews DELETE contract and DB failures", () => {
  it("deletes Feedback.tsx row scoped strictly to authenticated owner_id and id", async () => {
    mockTester("tester-del-1");
    const { del, eqOwner, eqId } = mockDeleteTable({ error: null });

    // Feedback.tsx sends { id: row.id } (review: undefined is omitted by JSON.stringify)
    const res = await DELETE(
      makeWriteRequest("DELETE", {
        id: validUuid,
        owner_id: "spoofed-owner",
      }),
    );

    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(from).toHaveBeenCalledWith("riv_reviews");
    expect(del).toHaveBeenCalledTimes(1);
    expect(eqOwner).toHaveBeenCalledWith("owner_id", "tester-del-1");
    expect(eqId).toHaveBeenCalledWith("id", validUuid);
  });

  it("validates UUID and payload size on DELETE and returns 503 on DB error", async () => {
    mockTester("tester-del-err");

    const badId = await DELETE(
      makeWriteRequest("DELETE", { id: "not-a-uuid" }),
    );
    expect(badId.status).toBe(400);

    const tooLarge = await DELETE(
      makeWriteRequest("DELETE", JSON.stringify({ id: validUuid, pad: "x".repeat(16000) })),
    );
    expect(tooLarge.status).toBe(413);
    expect(from).not.toHaveBeenCalled();

    mockDeleteTable({ error: { message: "db unavailable" } });
    const failed = await DELETE(makeWriteRequest("DELETE", { id: validUuid }));
    expect(failed.status).toBe(503);
    expect(await failed.json()).toEqual({ error: "Could not sync feedback." });
  });
});
