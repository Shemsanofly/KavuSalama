"use client";

import { useQueryClient } from "@tanstack/react-query";
import { liveQuery } from "dexie";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { getDb, type OutboxItem } from "./db";
import { processOutbox, type SyncResult } from "./sync";

interface SyncContextValue {
  online: boolean;
  items: OutboxItem[];
  pendingCount: number;
  syncing: boolean;
  lastSyncAt: number | null;
  syncNow: (force?: boolean) => Promise<SyncResult | null>;
}

const SyncContext = createContext<SyncContextValue | null>(null);
const INTERVAL_MS = 30_000;

export function useOnlineStatus(): boolean {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    setOnline(navigator.onLine);
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

export function SyncProvider({ children }: { children: React.ReactNode }) {
  const online = useOnlineStatus();
  const { user } = useSession();
  const { t } = useI18n();
  const qc = useQueryClient();
  const [items, setItems] = useState<OutboxItem[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [lastSyncAt, setLastSyncAt] = useState<number | null>(null);
  const userId = user?.id;

  useEffect(() => {
    if (!userId) {
      setItems([]);
      return;
    }
    const sub = liveQuery(() =>
      getDb().outbox.where("userId").equals(userId).sortBy("createdAt"),
    ).subscribe({ next: setItems, error: () => setItems([]) });
    return () => sub.unsubscribe();
  }, [userId]);

  const syncNow = useCallback(
    async (force = false) => {
      if (!userId) return null;
      setSyncing(true);
      try {
        const result = await processOutbox(userId, { force });
        setLastSyncAt(Date.now());
        if (result.sent > 0) {
          await qc.invalidateQueries();
          toast.success(t("offline.synced"));
        }
        if (result.authRequired) toast.warning(t("offline.signInToSync"));
        return result;
      } finally {
        setSyncing(false);
      }
    },
    [userId, qc, t],
  );

  const hasPending = items.some((i) => i.status === "pending" || i.status === "syncing");

  // Sync when we come back online, periodically, and when the app becomes visible.
  useEffect(() => {
    if (!online || !userId || !hasPending) return;
    void syncNow();
    const timer = window.setInterval(() => void syncNow(), INTERVAL_MS);
    const onVisible = () => document.visibilityState === "visible" && void syncNow();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [online, userId, hasPending, syncNow]);

  const value = useMemo<SyncContextValue>(
    () => ({ online, items, pendingCount: items.length, syncing, lastSyncAt, syncNow }),
    [online, items, syncing, lastSyncAt, syncNow],
  );
  return <SyncContext.Provider value={value}>{children}</SyncContext.Provider>;
}

export function useSync(): SyncContextValue {
  const ctx = useContext(SyncContext);
  if (!ctx) throw new Error("useSync must be used inside SyncProvider");
  return ctx;
}
