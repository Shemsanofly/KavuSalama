"use client";

import {
  Activity,
  Bell,
  ClipboardCheck,
  Cpu,
  Droplets,
  Package,
  Plus,
  ShieldAlert,
  Warehouse,
  Wheat,
} from "lucide-react";
import Link from "next/link";

import {
  CachedDataNotice,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PageHeader,
  StatCard,
} from "@/components/common/states";
import {
  FreshnessIndicator,
  MonitoringStatusBadge,
  SeverityBadge,
  SimulatedBadge,
  SourceBadge,
} from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useCriteria } from "@/features/batches/hooks";
import { AttentionPanel } from "@/features/dashboard/attention-panel";
import { MultiBatchMoistureChart } from "@/features/monitoring/charts";
import type { Dashboard, MonitoringStatus } from "@/lib/api/types";
import { formatPct, formatTemp, relativeTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { num } from "@/lib/utils";

/** Time-of-day greeting in East Africa Time. */
function greetingKey(): "dashboard.greetMorning" | "dashboard.greetAfternoon" | "dashboard.greetEvening" {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: "Africa/Dar_es_Salaam" }).format(new Date()),
  );
  if (hour < 12) return "dashboard.greetMorning";
  if (hour < 17) return "dashboard.greetAfternoon";
  return "dashboard.greetEvening";
}

const STATUS_ORDER: MonitoringStatus[] = [
  "DEVICE_OFFLINE",
  "INSPECTION_REQUIRED",
  "CONTINUE_DRYING",
  "MEASUREMENT_UNAVAILABLE",
  "PROCEED_WITH_CHECKS",
];

export default function DashboardPage() {
  const { t, tx, pick, lang } = useI18n();
  const { user } = useSession();
  const { data, error, isLoading, refetch, cachedAt } =
    useCachedQuery<Dashboard>(["dashboard"], "/dashboard", {
      refetchInterval: 60_000,
    });
  const criteria = useCriteria();
  const criterion = num(
    criteria.data?.find((c) => c.crop_type === "MAIZE")
      ?.max_storage_moisture_pct,
  );
  const canCreate = user?.role !== "OFFICER";

  if (isLoading) return <LoadingBlock rows={5} />;
  if (error || !data)
    return <ErrorState error={error} onRetry={() => void refetch()} />;

  const hasSimulated =
    data.moisture_trend.some((r) => r.is_simulated) ||
    data.active_batches.some(
      (b) =>
        b.latest?.grain_moisture_is_simulated ||
        b.latest?.environment_is_simulated,
    );

  return (
    <>
      <PageHeader
        title={t(greetingKey(), {
          name: user?.full_name.split(" ")[0] ?? "",
        })}
        description={t("dashboard.subtitle")}
        actions={
          canCreate && (
            <>
              <Button variant="outline" asChild>
                <Link href="/assessment">
                  <ClipboardCheck aria-hidden />
                  {t("assessment.openAssessment")}
                </Link>
              </Button>
              <Button asChild>
                <Link href="/batches/new">
                  <Plus aria-hidden />
                  {t("batches.new")}
                </Link>
              </Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        <CachedDataNotice cachedAt={cachedAt} />
        {hasSimulated && <Callout tone="sim">{t("sim.notice")}</Callout>}
        {data.batches.total > 0 && <AttentionPanel />}

        <section
          className="grid grid-cols-2 gap-3 lg:grid-cols-5"
          aria-label={t("dashboard.title")}
        >
          <StatCard
            label={t("dashboard.totalBatches")}
            value={data.batches.total}
            icon={<Package />}
            href="/batches"
          />
          <StatCard
            label={t("dashboard.activeDrying")}
            value={data.batches.drying}
            icon={<Droplets />}
            tone="warning"
          />
          <StatCard
            label={t("dashboard.stored")}
            value={data.batches.stored}
            icon={<Warehouse />}
            tone="success"
          />
          <StatCard
            label={t("dashboard.activeWarnings")}
            value={data.alerts.active}
            hint={
              data.alerts.critical
                ? `${tx("severity.CRITICAL")}: ${data.alerts.critical}`
                : undefined
            }
            icon={<Bell />}
            tone={data.alerts.active ? "danger" : "default"}
            href="/alerts"
          />
          <div className="col-span-2 lg:col-span-1">
            <StatCard
              label={t("dashboard.connectedDevices")}
              value={data.devices.online}
              hint={t("dashboard.ofTotal", { n: data.devices.total })}
              icon={<Cpu />}
              tone={data.devices.offline ? "warning" : "default"}
              href={user?.role !== "OFFICER" ? "/devices" : undefined}
            />
          </div>
        </section>

        {data.batches.total === 0 ? (
          <EmptyState
            icon={<Wheat className="size-6" aria-hidden />}
            title={t("dashboard.noBatches")}
            action={
              canCreate && (
                <Button asChild>
                  <Link href="/batches/new">{t("dashboard.createFirst")}</Link>
                </Button>
              )
            }
          />
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
              <Card>
                <CardHeader>
                  <CardTitle>{t("dashboard.moistureTrend")}</CardTitle>
                  <CardDescription>
                    {t("dashboard.moistureTrendHint")}
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <MultiBatchMoistureChart
                    rows={data.moisture_trend}
                    criterion={criterion}
                  />
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{t("dashboard.statusOverview")}</CardTitle>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-2">
                    {STATUS_ORDER.map((s) => (
                      <li
                        key={s}
                        className="flex items-center justify-between gap-2"
                      >
                        <MonitoringStatusBadge status={s} />
                        <span className="tabular text-lg font-bold">
                          {data.monitoring_status[s] ?? 0}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-4 flex items-start gap-2 text-xs text-ink-subtle">
                    <ShieldAlert
                      className="mt-0.5 size-3.5 shrink-0"
                      aria-hidden
                    />
                    {t("disclaimer.short")}
                  </p>
                </CardContent>
              </Card>
            </div>

            <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
              <Card>
                <CardHeader>
                  <CardTitle>{t("dashboard.latestReadings")}</CardTitle>
                </CardHeader>
                <Table>
                  <THead>
                    <TR>
                      <TH>{t("batches.code")}</TH>
                      <TH>{t("common.status")}</TH>
                      <TH>{t("measure.grainMoisture")}</TH>
                      <TH>{t("measure.environment")}</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {data.active_batches.map((b) => (
                      <TR key={b.id}>
                        <TD>
                          <Link
                            href={`/batches/${b.id}`}
                            className="font-mono font-semibold text-primary-dark hover:underline"
                          >
                            {b.batch_code}
                          </Link>
                          <span className="block max-w-40 truncate text-xs text-ink-subtle">
                            {b.storage_location}
                          </span>
                        </TD>
                        <TD>
                          <MonitoringStatusBadge status={b.monitoring_status} />
                        </TD>
                        <TD className="tabular">
                          <span className="font-semibold">
                            {formatPct(b.latest?.grain_moisture_pct)}
                          </span>
                          {b.latest?.grain_moisture_is_simulated && (
                            <SimulatedBadge className="ml-1" />
                          )}
                          <span className="block">
                            <FreshnessIndicator
                              at={b.latest?.grain_moisture_measured_at}
                            />
                          </span>
                        </TD>
                        <TD className="tabular whitespace-nowrap">
                          {formatTemp(b.latest?.temperature_c)}
                          <span className="block text-xs text-ink-muted">
                            {t("measure.humidity")}{" "}
                            {formatPct(b.latest?.relative_humidity_pct, 0)}
                          </span>
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Activity className="size-4 text-primary" aria-hidden />
                    {t("dashboard.recentActivity")}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {data.recent_activity.length === 0 ? (
                    <p className="text-sm text-ink-muted">
                      {t("dashboard.noActivity")}
                    </p>
                  ) : (
                    <ol className="space-y-3">
                      {data.recent_activity.slice(0, 6).map((a, i) => (
                        <li key={i} className="flex gap-3 text-sm">
                          <span
                            className={`mt-1.5 size-2 shrink-0 rounded-full ${a.type === "alert" ? "bg-danger" : "bg-primary"}`}
                            aria-hidden
                          />
                          <div className="min-w-0 flex-1">
                            {a.type === "alert" ? (
                              <>
                                <Link
                                  href={`/alerts?id=${a.alert_id}`}
                                  className="font-medium hover:underline"
                                >
                                  {pick(a.title)}
                                </Link>
                                <div className="mt-0.5 flex flex-wrap items-center gap-1">
                                  <SeverityBadge severity={a.severity} />
                                  {a.is_simulated && <SimulatedBadge />}
                                </div>
                              </>
                            ) : (
                              <>
                                <p className="font-medium">
                                  {t("dashboard.activityMeasurement", {
                                    batch: a.batch_code,
                                  })}
                                </p>
                                <p className="tabular text-xs text-ink-muted">
                                  {[
                                    a.grain_moisture_pct !== null
                                      ? formatPct(a.grain_moisture_pct)
                                      : null,
                                    a.temperature_c !== null
                                      ? formatTemp(a.temperature_c)
                                      : null,
                                    a.relative_humidity_pct !== null
                                      ? `${t("measure.humidity")} ${formatPct(a.relative_humidity_pct, 0)}`
                                      : null,
                                  ]
                                    .filter(Boolean)
                                    .join(" · ")}
                                </p>
                                <div className="mt-0.5">
                                  <SourceBadge
                                    source={a.source}
                                    simulated={a.is_simulated}
                                  />
                                </div>
                              </>
                            )}
                            <p className="text-xs text-ink-subtle">
                              {relativeTime(a.at, lang)}
                            </p>
                          </div>
                        </li>
                      ))}
                    </ol>
                  )}
                </CardContent>
              </Card>
            </div>
          </>
        )}
      </div>
    </>
  );
}
