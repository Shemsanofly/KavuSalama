"use client";

import { CloudUpload, Plus, Search, Wheat } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { CachedDataNotice, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import {
  BatchStatusBadge,
  ConnectionBadge,
  FreshnessIndicator,
  MonitoringStatusBadge,
  SimulatedBadge,
} from "@/components/common/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useBatches } from "@/features/batches/hooks";
import { ManualMeasurementDialog } from "@/features/batches/manual-measurement-dialog";
import type { Batch, BatchStatus } from "@/lib/api/types";
import { formatDate, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useSync } from "@/lib/offline/sync-provider";
import { useSession } from "@/lib/session";

const FILTERS: (BatchStatus | "")[] = ["", "DRYING", "READY_FOR_REVIEW", "STORED", "REGISTERED", "CLOSED"];

function BatchCard({ batch }: { batch: Batch }) {
  const { t, tx, lang } = useI18n();
  const l = batch.latest;
  return (
    <Card className="flex flex-col transition-colors hover:border-line-strong">
      <Link href={`/batches/${batch.id}`} className="flex-1 space-y-3 p-4" data-testid="batch-card">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-mono text-sm font-semibold text-primary-dark">{batch.batch_code}</p>
            <p className="truncate text-sm text-ink-muted">{batch.storage_location}</p>
          </div>
          <BatchStatusBadge status={batch.status} />
        </div>
        <MonitoringStatusBadge status={batch.monitoring_status} withHint />
        <dl className="grid grid-cols-3 gap-2 rounded-md bg-neutral-soft/60 p-2 text-center">
          <div>
            <dt className="text-[11px] text-ink-subtle">{t("measure.grainMoisture")}</dt>
            <dd className="tabular font-semibold">{formatPct(l?.grain_moisture_pct)}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-ink-subtle">{t("measure.temperature")}</dt>
            <dd className="tabular font-semibold">{formatTemp(l?.temperature_c)}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-ink-subtle">{t("measure.humidity")}</dt>
            <dd className="tabular font-semibold">{formatPct(l?.relative_humidity_pct, 0)}</dd>
          </div>
        </dl>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <FreshnessIndicator at={l?.last_received_at} label={t("freshness.lastMeasurement")} />
          {(l?.grain_moisture_is_simulated || l?.environment_is_simulated) && <SimulatedBadge />}
        </div>
      </Link>
      <div className="flex items-center justify-between gap-2 border-t border-line px-4 py-2 text-xs text-ink-muted">
        <span>
          {t("batches.harvestDate")}: {formatDate(batch.harvest_date, lang)}
        </span>
        <span className="flex items-center gap-2">
          {batch.open_alert_count > 0 && <Badge tone="danger">{batch.open_alert_count}</Badge>}
          {batch.device ? <ConnectionBadge status={batch.device.connection_status} /> : <span>{tx("connection.NONE")}</span>}
        </span>
      </div>
    </Card>
  );
}

export default function BatchesPage() {
  const { t, tx, lang } = useI18n();
  const { user } = useSession();
  const { items: outbox } = useSync();
  const [status, setStatus] = useState<BatchStatus | "">("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const { data, error, isLoading, refetch, cachedAt } = useBatches({ status, q: search });
  const canCreate = user?.role !== "OFFICER";
  const queued = outbox.filter((i) => i.kind === "create_batch");

  return (
    <>
      <PageHeader
        title={t("batches.title")}
        description={t("batches.subtitle")}
        actions={
          canCreate && (
            <Button asChild>
              <Link href="/batches/new">
                <Plus aria-hidden />
                {t("batches.new")}
              </Link>
            </Button>
          )
        }
      />
      <div className="mb-4 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <Tabs value={status} onValueChange={(v) => setStatus(v as BatchStatus | "")}>
          <TabsList>
            {FILTERS.map((f) => (
              <TabsTrigger key={f || "all"} value={f}>
                {f ? tx(`batchStatus.${f}`) : t("common.all")}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <form
          className="relative md:w-72"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(q);
          }}
          role="search"
        >
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-subtle" aria-hidden />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onBlur={() => setSearch(q)}
            placeholder={t("batches.searchPlaceholder")}
            aria-label={t("common.search")}
            className="pl-9"
          />
        </form>
      </div>
      <CachedDataNotice cachedAt={cachedAt} />

      {queued.length > 0 && (
        <div className="mt-3 mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3" data-testid="queued-batches">
          {queued.map((item) => (
            <Card key={item.id} className="space-y-2 border-dashed border-warning/50 p-4">
              <div className="flex items-start justify-between gap-2">
                <p className="truncate font-medium">{String(item.body.storage_location)}</p>
                <Badge tone="warning">
                  <CloudUpload aria-hidden />
                  {t("batches.pendingSync")}
                </Badge>
              </div>
              <p className="text-xs text-ink-subtle">
                {t("batches.harvestDate")}: {formatDate(String(item.body.harvest_date), lang)}
              </p>
              {item.lastError && item.status !== "pending" && <p className="text-xs text-danger">{item.lastError}</p>}
              <ManualMeasurementDialog batchId={item.id} cropType={(item.body as { crop_type?: string } | undefined)?.crop_type} dependsOn={item.id} />
            </Card>
          ))}
        </div>
      )}

      <div className="mt-3">
        {isLoading ? (
          <LoadingBlock rows={4} />
        ) : error ? (
          <ErrorState error={error} onRetry={() => void refetch()} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<Wheat className="size-6" aria-hidden />}
            title={t("batches.empty")}
            description={canCreate ? t("batches.emptyHint") : undefined}
            action={
              canCreate && (
                <Button asChild>
                  <Link href="/batches/new">{t("batches.new")}</Link>
                </Button>
              )
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {data.items.map((b) => (
              <BatchCard key={b.id} batch={b} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
