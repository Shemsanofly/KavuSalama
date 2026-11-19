"use client";

import { BellOff, ChevronRight } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { CachedDataNotice, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { AlertStatusBadge, SeverityBadge, SimulatedBadge } from "@/components/common/status";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Select } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { qs } from "@/lib/api/client";
import type { Alert, Page, Severity } from "@/lib/api/types";
import { relativeTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { AlertDetailPanel } from "./alert-detail";

function useIsDesktop() {
  const [desktop, setDesktop] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const update = () => setDesktop(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return desktop;
}

export function AlertsView() {
  const { t, tx, pick, lang } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const selected = params.get("id");
  const [state, setState] = useState<"active" | "history">("active");
  const [severity, setSeverity] = useState<Severity | "">("");
  const desktop = useIsDesktop();
  const { data, error, isLoading, refetch, cachedAt } = useCachedQuery<Page<Alert>>(
    ["alerts", state, severity],
    `/alerts${qs({ state, severity, limit: 100 })}`,
    { refetchInterval: 60_000 },
  );
  const select = (id: string | null) => router.replace(id ? `/alerts?id=${id}` : "/alerts", { scroll: false });

  const renderList = (items: Alert[]) => (
    <div className="space-y-2">
      {items.map((a) => (
        <button
          key={a.id}
          type="button"
          onClick={() => select(a.id)}
          className={cn(
            "flex w-full items-start gap-3 rounded-lg border bg-surface p-3 text-left transition-colors cursor-pointer hover:border-line-strong",
            selected === a.id ? "border-primary ring-1 ring-primary" : "border-line",
            a.severity === "CRITICAL" ? "border-l-4 border-l-danger" : a.severity === "WARNING" ? "border-l-4 border-l-warning" : "",
          )}
          data-testid="alert-item"
        >
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <SeverityBadge severity={a.severity} />
              <AlertStatusBadge status={a.status} />
              {a.is_simulated && <SimulatedBadge />}
            </div>
            <p className="font-medium">{pick(a.title)}</p>
            <p className="line-clamp-2 text-sm text-ink-muted">{pick(a.recommended_action)}</p>
            <p className="text-xs text-ink-subtle">
              {a.batch_code ? <span className="font-mono">{a.batch_code}</span> : a.device_code} · {relativeTime(a.last_triggered_at, lang)}
              {a.occurrence_count > 1 ? ` · ×${a.occurrence_count}` : ""}
            </p>
          </div>
          <ChevronRight className="mt-1 size-4 shrink-0 text-ink-subtle" aria-hidden />
        </button>
      ))}
    </div>
  );

  return (
    <>
      <PageHeader title={t("alerts.title")} description={t("alerts.subtitle")} />
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Tabs value={state} onValueChange={(v) => setState(v as typeof state)}>
          <TabsList>
            <TabsTrigger value="active">{t("alerts.active")}</TabsTrigger>
            <TabsTrigger value="history">{t("alerts.history")}</TabsTrigger>
          </TabsList>
        </Tabs>
        <Select
          className="sm:w-48"
          value={severity}
          onChange={(e) => setSeverity(e.target.value as Severity | "")}
          aria-label={t("alerts.severityFilter")}
        >
          <option value="">
            {t("alerts.severityFilter")}: {t("common.all")}
          </option>
          {(["CRITICAL", "WARNING", "INFO"] as Severity[]).map((s) => (
            <option key={s} value={s}>
              {tx(`severity.${s}`)}
            </option>
          ))}
        </Select>
      </div>
      <CachedDataNotice cachedAt={cachedAt} />
      {isLoading ? (
        <LoadingBlock rows={4} />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState icon={<BellOff className="size-6" aria-hidden />} title={state === "active" ? t("alerts.empty") : t("alerts.emptyHistory")} />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          {renderList(data.items)}
          {desktop && (
            <Card className="sticky top-4 h-fit max-h-[calc(100dvh-2rem)] overflow-y-auto p-5">
              {selected ? <AlertDetailPanel alertId={selected} /> : <p className="text-sm text-ink-muted">{t("common.viewDetails")}</p>}
            </Card>
          )}
        </div>
      )}
      {!desktop && (
        <Dialog open={Boolean(selected)} onOpenChange={(o) => !o && select(null)}>
          <DialogContent closeLabel={t("common.close")}>
            <DialogTitle className="sr-only">{t("alerts.title")}</DialogTitle>
            {selected && <AlertDetailPanel alertId={selected} />}
          </DialogContent>
        </Dialog>
      )}
    </>
  );
}
