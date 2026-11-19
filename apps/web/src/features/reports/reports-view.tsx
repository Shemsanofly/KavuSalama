"use client";

import { Download, Printer, ShieldAlert } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { CachedDataNotice, DefinitionList, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { AlertStatusBadge, BatchStatusBadge, SeverityBadge } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useBatches } from "@/features/batches/hooks";
import { MeasurementsTable } from "@/features/batches/measurements-table";
import { MarkerLegend, SERIES_COLORS, TimeSeriesChart } from "@/features/monitoring/charts";
import { API_BASE, qs } from "@/lib/api/client";
import type { BatchReport } from "@/lib/api/types";
import { formatDate, formatDateTime, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { num } from "@/lib/utils";

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

function StatsRow({ label, stats, format }: { label: string; stats: BatchReport["summary"]["grain_moisture"]; format: (v: string | number) => string }) {
  return (
    <TR>
      <TD className="font-medium">{label}</TD>
      <TD className="tabular">{stats ? format(stats.min) : "—"}</TD>
      <TD className="tabular">{stats ? format(stats.mean) : "—"}</TD>
      <TD className="tabular">{stats ? format(stats.max) : "—"}</TD>
      <TD className="tabular">{stats ? stats.count : 0}</TD>
    </TR>
  );
}

export function ReportsView() {
  const { t, tx, pick, lang } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const batches = useBatches({ limit: 200 });
  const batchId = params.get("batch") ?? batches.data?.items[0]?.id ?? null;
  const [from, setFrom] = useState(() => isoDay(new Date(Date.now() - 30 * 86_400_000)));
  const [to, setTo] = useState(() => isoDay(new Date()));
  const [showAll, setShowAll] = useState(false);
  const range = useMemo(
    () => ({ from: new Date(`${from}T00:00:00`).toISOString(), to: new Date(`${to}T23:59:59`).toISOString() }),
    [from, to],
  );
  const report = useCachedQuery<BatchReport>(
    ["report", batchId, range.from, range.to],
    batchId ? `/reports/batches/${batchId}${qs(range)}` : null,
  );
  const r = report.data;
  const exportHref = batchId ? `${API_BASE}/reports/batches/${batchId}/export${qs({ ...range, lang })}` : "#";
  const measurementsDesc = useMemo(() => [...(r?.measurements ?? [])].reverse(), [r]);

  if (batches.isLoading) return <LoadingBlock rows={4} />;
  if (batches.error) return <ErrorState error={batches.error} onRetry={() => void batches.refetch()} />;
  if (!batches.data?.items.length) return <EmptyState title={t("reports.noBatch")} />;

  return (
    <>
      <PageHeader
        title={t("reports.title")}
        description={t("reports.subtitle")}
        actions={
          <>
            <Button variant="outline" asChild disabled={!r}>
              <a href={exportHref} download>
                <Download aria-hidden />
                {t("common.exportCsv")}
              </a>
            </Button>
            <Button variant="outline" onClick={() => window.print()} disabled={!r}>
              <Printer aria-hidden />
              {t("common.print")}
            </Button>
          </>
        }
      />
      <Card className="no-print mb-4">
        <CardContent className="grid grid-cols-1 gap-3 pt-4 sm:grid-cols-[2fr_1fr_1fr] sm:pt-5">
          <Field id="report-batch" label={t("reports.selectBatch")}>
            <Select value={batchId ?? ""} onChange={(e) => router.replace(`/reports?batch=${e.target.value}`)}>
              {batches.data.items.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.batch_code} — {b.storage_location}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="report-from" label={t("common.from")}>
            <Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
          </Field>
          <Field id="report-to" label={t("common.to")}>
            <Input type="date" value={to} min={from} max={isoDay(new Date())} onChange={(e) => setTo(e.target.value)} />
          </Field>
        </CardContent>
      </Card>
      <CachedDataNotice cachedAt={report.cachedAt} />

      {report.isLoading ? (
        <LoadingBlock rows={4} />
      ) : report.error ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : r ? (
        <article className="space-y-4" aria-label={t("reports.title")}>
          <header className="print-only mb-2 border-b border-line pb-2">
            <p className="text-lg font-bold">KavuSalama — {t("reports.title")}</p>
            <p className="text-xs">{t("reports.generatedAt", { time: formatDateTime(new Date(), lang) })}</p>
          </header>
          <Card className="print-break-avoid">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="font-mono text-lg">{r.batch.batch_code}</CardTitle>
                <BatchStatusBadge status={r.batch.status} />
              </div>
            </CardHeader>
            <CardContent>
              <DefinitionList
                items={[
                  { label: t("batches.location"), value: r.batch.storage_location },
                  { label: t("batches.owner"), value: r.batch.owner_name ?? "—" },
                  { label: t("batches.harvestDate"), value: formatDate(r.batch.harvest_date, lang) },
                  { label: t("reports.period"), value: `${formatDate(r.period.from, lang)} – ${formatDate(r.period.to, lang)}` },
                  { label: t("measure.criterion"), value: `≤ ${formatPct(r.criteria.max_storage_moisture_pct)}` },
                  {
                    label: t("batches.quantity"),
                    value: r.batch.quantity_value !== null ? `${num(r.batch.quantity_value)} ${tx(`units.${r.batch.quantity_unit}`)}` : "—",
                  },
                ]}
              />
            </CardContent>
          </Card>

          <Card className="print-break-avoid">
            <CardHeader>
              <CardTitle>{t("reports.summary")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  [t("reports.measurementCount"), r.summary.measurement_count],
                  [t("reports.latest"), formatPct(r.summary.latest_grain_moisture_pct)],
                  [t("reports.manualCount"), r.summary.manual_count],
                  [t("reports.warnings"), r.summary.alert_count],
                ].map(([label, value]) => (
                  <div key={String(label)} className="rounded-md border border-line p-3">
                    <p className="text-xs text-ink-subtle">{label}</p>
                    <p className="tabular text-xl font-bold">{value}</p>
                  </div>
                ))}
              </div>
              {r.summary.simulated_count > 0 && (
                <Callout tone="sim">
                  {t("reports.simulatedCount")}: {r.summary.simulated_count}. {t("sim.notice")}
                </Callout>
              )}
              <Table>
                <THead>
                  <TR>
                    <TH />
                    <TH>{t("reports.min")}</TH>
                    <TH>{t("reports.mean")}</TH>
                    <TH>{t("reports.max")}</TH>
                    <TH>{t("reports.measurementCount")}</TH>
                  </TR>
                </THead>
                <TBody>
                  <StatsRow label={t("measure.grainMoisture")} stats={r.summary.grain_moisture} format={(v) => formatPct(v)} />
                  <StatsRow label={t("measure.temperature")} stats={r.summary.temperature_c} format={(v) => formatTemp(v)} />
                  <StatsRow label={t("measure.humidity")} stats={r.summary.relative_humidity_pct} format={(v) => formatPct(v, 0)} />
                </TBody>
              </Table>
              {r.summary.excluded_quality_count > 0 && (
                <p className="text-xs text-ink-subtle">
                  {t("reports.excluded")}: {r.summary.excluded_quality_count}
                </p>
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card className="print-break-avoid">
              <CardHeader>
                <CardTitle>{t("reports.moistureSection")}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <TimeSeriesChart
                  measurements={r.measurements}
                  field="grain_moisture_pct"
                  unit="%"
                  reference={num(r.criteria.max_storage_moisture_pct)}
                  referenceLabel={t("batches.criterionLabel", { value: num(r.criteria.max_storage_moisture_pct) ?? "" })}
                  ariaLabel={t("reports.moistureSection")}
                  showMarkers
                />
                <MarkerLegend
                  includeManual={r.summary.manual_count > 0}
                  includeSimulated={r.summary.simulated_count > 0}
                />
              </CardContent>
            </Card>
            <Card className="print-break-avoid">
              <CardHeader>
                <CardTitle>{t("reports.environmentSection")}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-ink-subtle">{t("monitoring.humidityChart")}</p>
                <TimeSeriesChart
                  measurements={r.measurements}
                  field="relative_humidity_pct"
                  unit="%"
                  color={SERIES_COLORS[1]}
                  reference={num(r.criteria.humidity_warning_pct)}
                  height={150}
                  ariaLabel={t("monitoring.humidityChart")}
                />
                <p className="text-xs text-ink-subtle">{t("monitoring.temperatureChart")}</p>
                <TimeSeriesChart
                  measurements={r.measurements}
                  field="temperature_c"
                  unit="°C"
                  color={SERIES_COLORS[2]}
                  height={150}
                  ariaLabel={t("monitoring.temperatureChart")}
                />
              </CardContent>
            </Card>
          </div>

          <Card className="print-break-avoid">
            <CardHeader>
              <CardTitle>{t("reports.warnings")}</CardTitle>
            </CardHeader>
            {r.alerts.length === 0 ? (
              <CardContent>
                <p className="text-sm text-ink-muted">{t("alerts.emptyHistory")}</p>
              </CardContent>
            ) : (
              <Table>
                <THead>
                  <TR>
                    <TH>{t("alerts.firstSeen")}</TH>
                    <TH>{t("alerts.title")}</TH>
                    <TH>{t("common.status")}</TH>
                  </TR>
                </THead>
                <TBody>
                  {r.alerts.map((a) => (
                    <TR key={a.id}>
                      <TD className="whitespace-nowrap">{formatDateTime(a.first_triggered_at, lang)}</TD>
                      <TD>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <SeverityBadge severity={a.severity} />
                          <span>{pick(a.title)}</span>
                        </div>
                      </TD>
                      <TD>
                        <AlertStatusBadge status={a.status} />
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </Card>

          {r.inspections.length > 0 && (
            <Card className="print-break-avoid">
              <CardHeader>
                <CardTitle>{t("reports.inspections")}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {r.inspections.map((i) => (
                  <div key={i.id} className="rounded-md border border-line p-3 text-sm">
                    <p className="text-xs text-ink-subtle">
                      {i.author_name} · {formatDateTime(i.created_at, lang)}
                    </p>
                    <p>{i.notes}</p>
                    {i.recommendation && (
                      <p className="mt-1 font-medium">
                        {t("batches.recommendation")}: {i.recommendation}
                      </p>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>{t("reports.measurementsTable")}</CardTitle>
            </CardHeader>
            <MeasurementsTable items={showAll ? measurementsDesc : measurementsDesc.slice(0, 50)} />
            {!showAll && measurementsDesc.length > 50 && (
              <div className="no-print border-t border-line p-3 text-center">
                <Button variant="link" onClick={() => setShowAll(true)}>
                  {t("reports.showAllRows", { n: measurementsDesc.length })}
                </Button>
              </div>
            )}
          </Card>

          <Callout tone="info" title={t("reports.criteriaSource")}>
            <p className="text-xs">{r.criteria.source_reference}</p>
            {!r.criteria.is_validated && <p className="mt-1 text-xs font-semibold">{t("reports.notValidated")}</p>}
          </Callout>
          <p className="flex items-start gap-2 text-xs text-ink-subtle">
            <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            {pick(r.disclaimer)}
          </p>
        </article>
      ) : null}
    </>
  );
}
