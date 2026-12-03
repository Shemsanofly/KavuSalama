"use client";

import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { CachedDataNotice, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import {
  ConnectionBadge,
  FreshnessIndicator,
  MonitoringStatusBadge,
  SimulatedBadge,
} from "@/components/common/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useBatch, useBatches, useCriteria, useMeasurements } from "@/features/batches/hooks";
import { ManualMeasurementDialog } from "@/features/batches/manual-measurement-dialog";
import { MeasurementsTable } from "@/features/batches/measurements-table";
import { DeviceIndicatorPreview } from "@/features/devices/device-indicator";
import { formatDateTime, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { num } from "@/lib/utils";
import { MarkerLegend, SERIES_COLORS, TimeSeriesChart } from "./charts";

const POLL_SECONDS = 30;
const RANGES = { "24h": 1, "7d": 7, "30d": 30 } as const;
type Range = keyof typeof RANGES;

export function MonitoringView() {
  const { t, lang } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const batches = useBatches({ limit: 200 });
  const active = useMemo(() => (batches.data?.items ?? []).filter((b) => b.status !== "CLOSED"), [batches.data]);
  const batchId = params.get("batch") ?? active[0]?.id ?? null;
  const [range, setRange] = useState<Range>("7d");
  // Rounded to the minute so the query key stays stable between polls.
  const from = useMemo(() => {
    const d = new Date(Date.now() - RANGES[range] * 86_400_000);
    d.setSeconds(0, 0);
    return d.toISOString();
  }, [range]);

  const batch = useBatch(batchId);
  const measurements = useMeasurements(batchId, { from, limit: 5000, refetchInterval: POLL_SECONDS * 1000 });
  const criteria = useCriteria();
  const crit = criteria.data?.find((c) => c.crop_type === "MAIZE");
  const items = measurements.data?.items ?? [];
  const b = batch.data;

  const hasManual = items.some((m) => m.source === "MANUAL");
  const hasSim = items.some((m) => m.is_simulated);

  if (batches.isLoading) return <LoadingBlock rows={4} />;
  if (batches.error) return <ErrorState error={batches.error} onRetry={() => void batches.refetch()} />;

  return (
    <>
      <PageHeader
        title={t("monitoring.title")}
        description={t("monitoring.subtitle")}
        actions={
          <Button variant="outline" size="sm" onClick={() => void measurements.refetch()} loading={measurements.isFetching}>
            <RefreshCw aria-hidden />
            {t("common.refresh")}
          </Button>
        }
      />
      {active.length === 0 ? (
        <EmptyState title={t("monitoring.noBatch")} />
      ) : (
        <div className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div className="flex flex-col gap-1.5 sm:w-80">
              <Label htmlFor="batch-select">{t("monitoring.selectBatch")}</Label>
              <Select
                id="batch-select"
                value={batchId ?? ""}
                onChange={(e) => router.replace(`/monitoring?batch=${e.target.value}`)}
              >
                {active.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.batch_code} — {x.storage_location}
                  </option>
                ))}
              </Select>
            </div>
            <Tabs value={range} onValueChange={(v) => setRange(v as Range)}>
              <TabsList aria-label={t("monitoring.range")}>
                <TabsTrigger value="24h">{t("monitoring.range24h")}</TabsTrigger>
                <TabsTrigger value="7d">{t("monitoring.range7d")}</TabsTrigger>
                <TabsTrigger value="30d">{t("monitoring.range30d")}</TabsTrigger>
              </TabsList>
            </Tabs>
          </div>
          <CachedDataNotice cachedAt={measurements.cachedAt} />

          {b && (
            <Card>
              <CardContent className="grid grid-cols-1 gap-4 pt-4 sm:grid-cols-2 sm:pt-5 lg:grid-cols-4">
                <div className="space-y-1">
                  <p className="text-xs text-ink-subtle">{t("common.status")}</p>
                  <MonitoringStatusBadge status={b.monitoring_status} withHint />
                </div>
                <div className="space-y-1">
                  <p className="text-xs text-ink-subtle">{t("monitoring.connection")}</p>
                  {b.device ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm">{b.device.device_code}</span>
                      <ConnectionBadge status={b.device.connection_status} />
                      {b.device.is_simulator && <SimulatedBadge />}
                    </div>
                  ) : (
                    <p className="text-sm text-ink-muted">{t("batches.noDevice")}</p>
                  )}
                </div>
                <div className="space-y-1">
                  <p className="text-xs text-ink-subtle">{t("monitoring.lastMeasurement")}</p>
                  <FreshnessIndicator at={b.latest?.last_received_at} staleMinutes={crit?.stale_after_minutes} />
                  <p className="text-xs text-ink-subtle">{formatDateTime(b.latest?.last_received_at, lang)}</p>
                </div>
                <div className="space-y-1">
                  <p className="text-xs text-ink-subtle">{t("monitoring.lastSync")}</p>
                  <p className="text-sm">
                    {measurements.dataUpdatedAt ? formatDateTime(new Date(measurements.dataUpdatedAt), lang) : "—"}
                  </p>
                  <p className="text-xs text-ink-subtle">{t("monitoring.autoRefresh", { n: POLL_SECONDS })}</p>
                </div>
              </CardContent>
            </Card>
          )}
          {b?.device && <DeviceIndicatorPreview deviceId={b.device.id} />}
          {b && !b.device && (
            <Callout tone="info">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>{t("monitoring.noDeviceAssigned")}</span>
                {b.can_edit && <ManualMeasurementDialog batchId={b.id} />}
              </div>
            </Callout>
          )}
          {hasSim && <Callout tone="sim">{t("sim.notice")}</Callout>}

          {measurements.isLoading ? (
            <LoadingBlock rows={3} />
          ) : measurements.error ? (
            <ErrorState error={measurements.error} onRetry={() => void measurements.refetch()} />
          ) : (
            <>
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle>{t("monitoring.moistureHistory")}</CardTitle>
                    <span className="tabular text-lg font-bold">{formatPct(b?.latest?.grain_moisture_pct)}</span>
                  </div>
                  <CardDescription>{t("kind.periodic")}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  <TimeSeriesChart
                    measurements={items}
                    field="grain_moisture_pct"
                    unit="%"
                    reference={num(crit?.max_storage_moisture_pct)}
                    referenceLabel={crit ? t("batches.criterionLabel", { value: num(crit.max_storage_moisture_pct) ?? "" }) : undefined}
                    ariaLabel={t("monitoring.moistureHistory")}
                    showMarkers
                  />
                  <MarkerLegend includeManual={hasManual} includeSimulated={hasSim} />
                </CardContent>
              </Card>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle>{t("monitoring.temperatureChart")}</CardTitle>
                      <span className="tabular font-bold">{formatTemp(b?.latest?.temperature_c)}</span>
                    </div>
                    <CardDescription>{t("kind.continuous")}</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <TimeSeriesChart
                      measurements={items}
                      field="temperature_c"
                      unit="°C"
                      color={SERIES_COLORS[2]}
                      reference={num(crit?.max_storage_temp_c)}
                      ariaLabel={t("monitoring.temperatureChart")}
                    />
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle>{t("monitoring.humidityChart")}</CardTitle>
                      <span className="tabular font-bold">{formatPct(b?.latest?.relative_humidity_pct, 0)}</span>
                    </div>
                    <CardDescription>{t("kind.continuous")}</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <TimeSeriesChart
                      measurements={items}
                      field="relative_humidity_pct"
                      unit="%"
                      color={SERIES_COLORS[1]}
                      reference={num(crit?.humidity_warning_pct)}
                      referenceLabel={crit ? t("monitoring.humidityThreshold", { value: num(crit.humidity_warning_pct) ?? "" }) : undefined}
                      ariaLabel={t("monitoring.humidityChart")}
                    />
                  </CardContent>
                </Card>
              </div>
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>{t("batches.measurements")}</CardTitle>
                    <div className="flex items-center gap-2">
                      <Badge tone="outline">{measurements.data?.total ?? 0}</Badge>
                      {b && (
                        <Link href={`/batches/${b.id}`} className="text-sm font-medium text-primary hover:underline">
                          {t("common.viewDetails")}
                        </Link>
                      )}
                    </div>
                  </div>
                </CardHeader>
                <div className="max-h-96 overflow-y-auto">
                  <MeasurementsTable items={items.slice(0, 100)} />
                </div>
              </Card>
            </>
          )}
        </div>
      )}
    </>
  );
}
