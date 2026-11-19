import { api, isNetworkError } from "@/lib/api/client";
import { getDb } from "./db";

export interface Cached<T> {
  data: T;
  /** null when the data came from the network just now; else when it was saved locally. */
  cachedAt: number | null;
}

const MAX_ENTRIES_PER_USER = 200;

export async function putCache(userId: string, path: string, data: unknown): Promise<void> {
  try {
    const db = getDb();
    await db.cache.put({ key: `${userId}:${path}`, userId, path, data, savedAt: Date.now() });
    const count = await db.cache.where("userId").equals(userId).count();
    if (count > MAX_ENTRIES_PER_USER) {
      const oldest = await db.cache.where("userId").equals(userId).sortBy("savedAt");
      await db.cache.bulkDelete(oldest.slice(0, count - MAX_ENTRIES_PER_USER).map((e) => e.key));
    }
  } catch {
    /* IndexedDB unavailable (private mode etc.): caching is best effort */
  }
}

export async function getCache<T>(userId: string, path: string): Promise<Cached<T> | null> {
  try {
    const row = await getDb().cache.get(`${userId}:${path}`);
    return row ? { data: row.data as T, cachedAt: row.savedAt } : null;
  } catch {
    return null;
  }
}

/**
 * Network first; on network failure fall back to the last copy saved on this device and
 * report when it was saved, so the UI can clearly label it as cached (possibly outdated).
 */
export async function fetchWithCache<T>(userId: string | undefined, path: string): Promise<Cached<T>> {
  try {
    const data = await api.get<T>(path);
    if (userId) void putCache(userId, path, data);
    return { data, cachedAt: null };
  } catch (err) {
    if (userId && isNetworkError(err)) {
      const cached = await getCache<T>(userId, path);
      if (cached) return cached;
    }
    throw err;
  }
}
