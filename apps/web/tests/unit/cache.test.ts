import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";
import { fetchWithCache } from "@/lib/offline/cache";
import { getDb } from "@/lib/offline/db";

describe("fetchWithCache", () => {
  const fetchMock = vi.fn();
  beforeEach(async () => {
    await getDb().cache.clear();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("returns network data and saves it per user", async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ total: 2 }), { headers: { "content-type": "application/json" } }));
    const r = await fetchWithCache("u1", "/batches");
    expect(r).toEqual({ data: { total: 2 }, cachedAt: null });
    await new Promise((res) => setTimeout(res, 10));
    expect((await getDb().cache.get("u1:/batches"))?.data).toEqual({ total: 2 });
  });

  it("falls back to the saved copy when offline and reports when it was saved", async () => {
    await getDb().cache.put({ key: "u1:/batches", userId: "u1", path: "/batches", data: { total: 5 }, savedAt: 1234 });
    fetchMock.mockRejectedValue(new TypeError("offline"));
    expect(await fetchWithCache("u1", "/batches")).toEqual({ data: { total: 5 }, cachedAt: 1234 });
  });

  it("never serves another user's cache", async () => {
    await getDb().cache.put({ key: "u2:/batches", userId: "u2", path: "/batches", data: { total: 9 }, savedAt: 1 });
    fetchMock.mockRejectedValue(new TypeError("offline"));
    await expect(fetchWithCache("u1", "/batches")).rejects.toThrow();
  });

  it("does not hide authorization errors behind cached data", async () => {
    await getDb().cache.put({ key: "u1:/x", userId: "u1", path: "/x", data: 1, savedAt: 1 });
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ error: { code: "not_authenticated", message: "no" } }), { status: 401, headers: { "content-type": "application/json" } }));
    await expect(fetchWithCache("u1", "/x")).rejects.toBeInstanceOf(ApiError);
  });
});
