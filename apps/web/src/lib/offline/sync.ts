/**
 * Outbox synchronisation.
 *
 * Offline actions (batch creation, manual measurements) are stored in IndexedDB with a
 * client-generated id that the API uses as an idempotency key (batch `id`, measurement
 * `event_id`). Replaying an item that already reached the server is therefore safe: the API
 * answers 200 with the existing record instead of creating a duplicate.
 *
 * Outcomes per item:
 *  - 2xx                     -> removed from the outbox (synced)
 *  - network error / 5xx     -> stays pending, retried with exponential backoff
 *  - 401                     -> sync pauses until the user signs in again
 *  - 409                     -> "conflict" (e.g. batch closed meanwhile); the user decides
 *  - other 4xx (validation)  -> "failed" with the server message; the user can discard
 *
 * Sync runs on reconnect, on an interval, when the app becomes visible, after enqueueing,
 * and manually. Background Sync is not relied upon (not supported by all browsers).
 */

import { ApiError, apiFetch, NetworkError } from "@/lib/api/client";
import { getDb, type OutboxItem, type OutboxKind } from "./db";

const BASE_BACKOFF_MS = 5_000;
const MAX_BACKOFF_MS = 5 * 60_000;

export interface SyncResult {
  sent: number;
  failed: number;
  conflicts: number;
  remaining: number;
  authRequired: boolean;
}

export async function enqueue(params: {
  id: string;
  userId: string;
  kind: OutboxKind;
  path: string;
  body: Record<string, unknown>;
  label: string;
  dependsOn?: string;
  method?: "POST" | "PATCH";
}): Promise<OutboxItem> {
  const item: OutboxItem = {
    ...params,
    method: params.method ?? "POST",
    status: "pending",
    attempts: 0,
    lastError: null,
    errorCode: null,
    createdAt: Date.now(),
    nextAttemptAt: 0,
  };
  await getDb().outbox.put(item);
  return item;
}

export async function pendingItems(userId: string): Promise<OutboxItem[]> {
  return getDb().outbox.where("userId").equals(userId).sortBy("createdAt");
}

export async function discard(id: string): Promise<void> {
  await getDb().outbox.delete(id);
}

export async function retryNow(id: string): Promise<void> {
  await getDb().outbox.update(id, { status: "pending", nextAttemptAt: 0 });
}

function backoff(attempts: number): number {
  return Math.min(MAX_BACKOFF_MS, BASE_BACKOFF_MS * 2 ** Math.max(0, attempts - 1));
}

let running: Promise<SyncResult> | null = null;

/** Process the outbox for one user. Concurrent calls share the same run. */
export function processOutbox(userId: string, opts: { force?: boolean } = {}): Promise<SyncResult> {
  if (running) return running;
  running = run(userId, opts.force ?? false).finally(() => {
    running = null;
  });
  return running;
}

async function run(userId: string, force: boolean): Promise<SyncResult> {
  const db = getDb();
  const result: SyncResult = { sent: 0, failed: 0, conflicts: 0, remaining: 0, authRequired: false };
  const items = await pendingItems(userId);
  const now = Date.now();

  for (const item of items) {
    if (item.status === "failed" || item.status === "conflict") {
      continue;
    }
    // Keep causal order: a measurement waits for its offline-created batch.
    if (item.dependsOn && (await db.outbox.get(item.dependsOn))) {
      continue;
    }
    if (!force && item.nextAttemptAt > now) {
      continue;
    }
    await db.outbox.update(item.id, { status: "syncing" });
    try {
      await apiFetch(item.path, { method: item.method, body: item.body });
      await db.outbox.delete(item.id);
      result.sent += 1;
    } catch (err) {
      const attempts = item.attempts + 1;
      if (err instanceof NetworkError || (err instanceof ApiError && err.status >= 500)) {
        await db.outbox.update(item.id, {
          status: "pending",
          attempts,
          lastError: err.message,
          errorCode: "network",
          nextAttemptAt: Date.now() + backoff(attempts),
        });
        // Server unreachable: stop this run, the rest would fail the same way.
        if (err instanceof NetworkError) break;
      } else if (err instanceof ApiError && err.status === 401) {
        await db.outbox.update(item.id, { status: "pending", errorCode: "auth", lastError: err.message });
        result.authRequired = true;
        break;
      } else if (err instanceof ApiError && err.status === 409) {
        await db.outbox.update(item.id, {
          status: "conflict",
          attempts,
          lastError: err.message,
          errorCode: err.code,
        });
        result.conflicts += 1;
      } else {
        const e = err as ApiError;
        await db.outbox.update(item.id, {
          status: "failed",
          attempts,
          lastError: e.message ?? "Request failed",
          errorCode: e.code ?? "error",
        });
        result.failed += 1;
      }
    }
  }
  result.remaining = await db.outbox.where("userId").equals(userId).count();
  return result;
}
