import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getDb } from "@/lib/offline/db";
import { enqueue, pendingItems, processOutbox } from "@/lib/offline/sync";

const USER = "user-1";

function respond(status: number, body: unknown = {}) {
  return Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
  );
}

async function queueBatch(id: string, createdAt = Date.now()) {
  const item = await enqueue({
    id,
    userId: USER,
    kind: "create_batch",
    path: "/batches",
    body: { id, harvest_date: "2026-10-01", storage_location: "Store" },
    label: "Store",
  });
  await getDb().outbox.update(id, { createdAt });
  return item;
}

describe("offline outbox sync", () => {
  const fetchMock = vi.fn();
  beforeEach(async () => {
    await getDb().outbox.clear();
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = "ks_csrf=test-csrf";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("sends queued items with CSRF header and removes them on success", async () => {
    await queueBatch("b1");
    fetchMock.mockImplementation(() => respond(201, { id: "b1" }));
    const result = await processOutbox(USER);
    expect(result).toMatchObject({ sent: 1, remaining: 0 });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/batches");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("test-csrf");
    expect(JSON.parse(init.body).id).toBe("b1"); // client id = idempotency key
  });

  it("treats an idempotent replay (200 existing record) as synced", async () => {
    await queueBatch("b1");
    fetchMock.mockImplementation(() => respond(200, { id: "b1" }));
    expect((await processOutbox(USER)).sent).toBe(1);
  });

  it("keeps items pending with backoff when the network is down", async () => {
    await queueBatch("b1", 1);
    await queueBatch("b2", 2);
    fetchMock.mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")));
    const result = await processOutbox(USER);
    expect(result.sent).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(1); // stops after the first network failure
    const [first] = await pendingItems(USER);
    expect(first.status).toBe("pending");
    expect(first.attempts).toBe(1);
    expect(first.nextAttemptAt).toBeGreaterThan(Date.now());
    // Not retried before the backoff elapses unless forced.
    fetchMock.mockClear();
    await processOutbox(USER);
    expect(fetchMock).toHaveBeenCalledTimes(1); // b2 still attempted (no backoff yet)
  });

  it("marks 409 responses as conflicts and validation errors as failed", async () => {
    await queueBatch("conflict", 1);
    await queueBatch("invalid", 2);
    fetchMock
      .mockImplementationOnce(() => respond(409, { error: { code: "id_conflict", message: "exists" } }))
      .mockImplementationOnce(() => respond(422, { error: { code: "validation_error", message: "bad" } }));
    const result = await processOutbox(USER);
    expect(result).toMatchObject({ conflicts: 1, failed: 1, remaining: 2 });
    const items = await pendingItems(USER);
    expect(items.map((i) => i.status)).toEqual(["conflict", "failed"]);
    expect(items[0].errorCode).toBe("id_conflict");
  });

  it("pauses when the session expired", async () => {
    await queueBatch("b1");
    fetchMock.mockImplementation(() => respond(401, { error: { code: "not_authenticated", message: "x" } }));
    const result = await processOutbox(USER);
    expect(result.authRequired).toBe(true);
    expect((await pendingItems(USER))[0].status).toBe("pending");
  });

  it("sends a measurement only after its offline-created batch", async () => {
    await queueBatch("batch-x", 1);
    await enqueue({
      id: "m1",
      userId: USER,
      kind: "manual_measurement",
      path: "/batches/batch-x/measurements/manual",
      body: { event_id: "m1" },
      label: "15%",
      dependsOn: "batch-x",
    });
    await getDb().outbox.update("m1", { createdAt: 2 });
    fetchMock.mockImplementation(() => respond(201, {}));
    await processOutbox(USER);
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "/api/v1/batches",
      "/api/v1/batches/batch-x/measurements/manual",
    ]);

    // If the batch fails, the dependent measurement waits instead of failing blindly.
    await queueBatch("batch-y", 3);
    await enqueue({ id: "m2", userId: USER, kind: "manual_measurement", path: "/x", body: {}, label: "", dependsOn: "batch-y" });
    fetchMock.mockReset();
    fetchMock.mockImplementation(() => respond(422, { error: { code: "validation_error", message: "bad" } }));
    await processOutbox(USER);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect((await getDb().outbox.get("m2"))?.status).toBe("pending");
  });

  it("replays queued batch edits as PATCH with their base version, and surfaces conflicts", async () => {
    await enqueue({
      id: "edit-1",
      userId: USER,
      kind: "update_batch",
      method: "PATCH",
      path: "/batches/b1",
      body: { notes: "offline note", expected_updated_at: "2026-12-01T10:00:00Z" },
      label: "MZ-1",
    });
    fetchMock.mockImplementationOnce(() => respond(409, { error: { code: "edit_conflict", message: "changed" } }));
    const result = await processOutbox(USER);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/batches/b1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body).expected_updated_at).toBe("2026-12-01T10:00:00Z");
    expect(result.conflicts).toBe(1);
    const [item] = await pendingItems(USER);
    expect(item).toMatchObject({ status: "conflict", errorCode: "edit_conflict" });
    // A conflict is not retried automatically (the user decides).
    fetchMock.mockClear();
    await processOutbox(USER);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("only processes the current user's items", async () => {
    await enqueue({ id: "other", userId: "user-2", kind: "create_batch", path: "/batches", body: {}, label: "" });
    fetchMock.mockImplementation(() => respond(201));
    expect((await processOutbox(USER)).sent).toBe(0);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
