import Dexie, { type Table } from "dexie";

import type { User } from "@/lib/api/types";

/**
 * Local IndexedDB storage. Nothing here is a credential: the session token lives only in an
 * HttpOnly cookie that JavaScript cannot read. Records are scoped by user id so a shared phone
 * never shows one farmer's cached data to another.
 */

export interface CacheEntry {
  key: string; // `${userId}:${path}`
  userId: string;
  path: string;
  data: unknown;
  savedAt: number;
}

export type OutboxKind = "create_batch" | "manual_measurement" | "update_batch" | "alert_action";
export type OutboxStatus = "pending" | "syncing" | "failed" | "conflict";

export interface OutboxItem {
  id: string; // client-generated idempotency key (also used as batch id / event_id)
  userId: string;
  kind: OutboxKind;
  method: "POST" | "PATCH";
  path: string;
  body: Record<string, unknown>;
  label: string;
  status: OutboxStatus;
  attempts: number;
  lastError: string | null;
  errorCode: string | null;
  createdAt: number;
  nextAttemptAt: number;
  /** For measurements of a batch that was itself created offline. */
  dependsOn?: string;
}

export interface MetaEntry {
  key: string;
  value: unknown;
}

class KavuSalamaDB extends Dexie {
  cache!: Table<CacheEntry, string>;
  outbox!: Table<OutboxItem, string>;
  meta!: Table<MetaEntry, string>;

  constructor() {
    super("kavusalama");
    this.version(1).stores({
      cache: "key, userId, savedAt",
      outbox: "id, userId, status, createdAt, [userId+status]",
      meta: "key",
    });
  }
}

let _db: KavuSalamaDB | null = null;

export function getDb(): KavuSalamaDB {
  if (!_db) _db = new KavuSalamaDB();
  return _db;
}

/** Profile of the last signed-in user (no credentials) so the shell works offline. */
export async function saveSessionUser(user: User | null): Promise<void> {
  const db = getDb();
  if (user) await db.meta.put({ key: "session_user", value: user });
  else await db.meta.delete("session_user");
}

export async function loadSessionUser(): Promise<User | null> {
  try {
    const row = await getDb().meta.get("session_user");
    return (row?.value as User) ?? null;
  } catch {
    return null;
  }
}

export async function clearUserData(userId: string, includeOutbox = false): Promise<void> {
  const db = getDb();
  await db.cache.where("userId").equals(userId).delete();
  if (includeOutbox) await db.outbox.where("userId").equals(userId).delete();
}
