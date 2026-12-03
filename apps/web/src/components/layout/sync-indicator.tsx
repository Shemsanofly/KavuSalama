"use client";

import { CloudOff, CloudUpload, RefreshCw, Trash2, Wifi } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { discard, retryNow } from "@/lib/offline/sync";
import { useSync } from "@/lib/offline/sync-provider";
import { cn } from "@/lib/utils";

/** Compact online/offline + pending-sync pill that opens the outbox. */
export function SyncIndicator({ className }: { className?: string }) {
  const { online, pendingCount, items, syncing, syncNow } = useSync();
  const { t, tx, lang } = useI18n();
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold whitespace-nowrap cursor-pointer",
          online ? "border-primary/25 bg-primary-soft text-primary-dark" : "border-warning/40 bg-warning-soft text-warning-ink",
          className,
        )}
        aria-label={`${online ? t("offline.online") : t("offline.offline")}${pendingCount ? `, ${t("offline.pending", { n: pendingCount })}` : ""}`}
        data-testid="sync-indicator"
      >
        {online ? <Wifi className="size-3.5" aria-hidden /> : <CloudOff className="size-3.5" aria-hidden />}
        <span>{online ? t("offline.online") : t("offline.offline")}</span>
        {pendingCount > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full bg-warning px-1.5 text-white">
            <CloudUpload className="size-3" aria-hidden />
            {pendingCount}
          </span>
        )}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent closeLabel={t("common.close")}>
          <DialogHeader>
            <DialogTitle>{t("offline.queueTitle")}</DialogTitle>
            <DialogDescription>{online ? t("offline.online") : t("offline.banner")}</DialogDescription>
          </DialogHeader>
          {items.length === 0 ? (
            <p className="text-sm text-ink-muted">{t("offline.queueEmpty")}</p>
          ) : (
            <ul className="divide-y divide-line rounded-md border border-line" data-testid="outbox-list">
              {items.map((item) => (
                <li key={item.id} className="flex items-start justify-between gap-3 p-3 text-sm">
                  <div className="min-w-0 space-y-1">
                    <p className="font-medium">{tx(`offline.kind_${item.kind}`, { label: item.label })}</p>
                    <p className="text-xs text-ink-subtle">{formatDateTime(new Date(item.createdAt), lang)}</p>
                    {item.lastError && item.status !== "pending" && (
                      <p className="text-xs text-danger">
                        {item.errorCode === "edit_conflict" ? t("offline.editConflict") : item.lastError}
                      </p>
                    )}
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1.5">
                    <Badge tone={item.status === "pending" || item.status === "syncing" ? "warning" : "danger"}>
                      {item.status === "conflict"
                        ? t("offline.conflict")
                        : item.status === "failed"
                          ? t("offline.failed")
                          : t("offline.waiting")}
                    </Badge>
                    {(item.status === "failed" || item.status === "conflict") && (
                      <div className="flex gap-1">
                        <Button size="sm" variant="outline" onClick={() => void retryNow(item.id).then(() => syncNow(true))}>
                          <RefreshCw aria-hidden />
                          {t("common.retry")}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => void discard(item.id)} aria-label={t("offline.discard")}>
                          <Trash2 aria-hidden />
                        </Button>
                      </div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-ink-subtle">{t("offline.browserNote")}</p>
          <div className="mt-4 flex justify-end">
            <Button onClick={() => void syncNow(true)} loading={syncing} disabled={!online || items.length === 0}>
              <CloudUpload aria-hidden />
              {syncing ? t("offline.syncing") : t("offline.syncNow")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function OfflineBanner() {
  const { online } = useSync();
  const { t } = useI18n();
  if (online) return null;
  return (
    <div role="status" className="no-print flex items-center gap-2 border-b border-warning/30 bg-warning-soft px-4 py-2 text-sm text-warning-ink" data-testid="offline-banner">
      <CloudOff className="size-4 shrink-0" aria-hidden />
      {t("offline.banner")}
    </div>
  );
}
