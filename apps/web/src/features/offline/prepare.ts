"use client";

import { useEffect } from "react";

import { measurementsPath, BATCH_PAGE_MEASUREMENTS } from "@/features/batches/hooks";
import type { Alert, Batch, Page, User } from "@/lib/api/types";
import { fetchWithCache, getCache } from "@/lib/offline/cache";

/** Screens kept on the device for offline use (HTML shell; their data is cached below). */
export const OFFLINE_PAGES = [
  "/dashboard",
  "/batches",
  "/batches/new",
  "/assessment",
  "/monitoring",
  "/alerts",
  "/reports",
  "/devices",
  "/settings",
];
const MAX_BATCHES = 10;
const MAX_ALERTS = 20;
const REFRESH_MS = 30 * 60_000;
const ACTIVE = new Set(["REGISTERED", "DRYING", "READY_FOR_REVIEW", "STORED"]);

function saveData(): boolean {
  const c = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  return Boolean(c?.saveData);
}

async function stale(userId: string, path: string): Promise<boolean> {
  const cached = await getCache(userId, path);
  return !cached || cached.cachedAt === null || Date.now() - cached.cachedAt > REFRESH_MS;
}

/**
 * Save the user's active batches on this device ahead of time, so batch pages open offline
 * even if they were never visited. Runs when online, at most every 30 minutes per item, and
 * skips measurement history when the phone asks to save data.
 */
export async function prepareOffline(user: User): Promise<string[]> {
  const urls = [...OFFLINE_PAGES];
  if (user.role === "ADMIN") return urls; // administrators work online; avoid bulk downloads
  const list = await fetchWithCache<Page<Batch>>(user.id, "/batches?limit=200");
  const batches = list.data.items.filter((b) => ACTIVE.has(b.status)).slice(0, MAX_BATCHES);
  const paths = ["/crop-criteria"];
  for (const b of batches) {
    urls.push(`/batches/${b.id}`);
    paths.push(`/batches/${b.id}`, `/batches/${b.id}/insights`, `/batches/${b.id}/inspections`);
    if (!saveData()) paths.push(measurementsPath(b.id, { limit: BATCH_PAGE_MEASUREMENTS }));
  }
  // Active alerts and their details, so a farmer can read and act on them offline.
  const alerts = await fetchWithCache<Page<Alert>>(user.id, "/alerts?state=active&limit=100").catch(() => null);
  for (const a of alerts?.data.items.slice(0, MAX_ALERTS) ?? []) paths.push(`/alerts/${a.id}`);
  for (const path of paths) {
    if (!navigator.onLine) break;
    if (await stale(user.id, path)) await fetchWithCache(user.id, path).catch(() => undefined);
  }
  return urls;
}

/** Ask the service worker to keep the given screens available offline. */
function warmPages(urls: string[]) {
  if (!("serviceWorker" in navigator)) return;
  navigator.serviceWorker.ready.then((reg) => reg.active?.postMessage({ type: "WARM", urls })).catch(() => undefined);
}

export function useOfflinePreparation(user: User | null | undefined) {
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    const run = () => {
      if (!navigator.onLine) return;
      prepareOffline(user)
        .then((urls) => !cancelled && warmPages(urls))
        .catch(() => warmPages(OFFLINE_PAGES));
    };
    warmPages(OFFLINE_PAGES); // the main screens right away: the network may drop any moment
    const timer = window.setTimeout(run, 3_000); // then this farmer's records, after first paint
    window.addEventListener("online", run);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      window.removeEventListener("online", run);
    };
  }, [user]);
}
