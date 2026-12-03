"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BarChart3, ClipboardCheck, Gauge, Pencil, ShieldAlert, Trash2, UserPlus, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import {
  BackLink,
  CachedDataNotice,
  DefinitionList,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PageHeader,
} from "@/components/common/states";
import {
  BatchStatusBadge,
  ConnectionBadge,
  FreshnessIndicator,
  MonitoringStatusBadge,
  SimulatedBadge,
  SourceBadge,
} from "@/components/common/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  BATCH_PAGE_MEASUREMENTS,
  useBatch,
  useDeleteBatch,
  useInspections,
  useMeasurements,
  useUpdateBatch,
} from "@/features/batches/hooks";
import { ManualMeasurementDialog } from "@/features/batches/manual-measurement-dialog";
import { MeasurementsTable } from "@/features/batches/measurements-table";
import { AssistantCard } from "@/features/insights/assistant-card";
import { InsightsCard } from "@/features/insights/insights-card";
import { api, ApiError } from "@/lib/api/client";
import type { BatchDetail } from "@/lib/api/types";
import { formatDate, formatDateTime, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { num } from "@/lib/utils";

function EvaluationCard({ batch }: { batch: BatchDetail }) {
  const { t, pick } = useI18n();
  const ev = batch.moisture_evaluation;
  const tone = !ev ? "info" : ev.severity === "INFO" ? "success" : "warning";
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("batches.evaluation")}</CardTitle>
        <div>
          <MonitoringStatusBadge status={batch.monitoring_status} withHint />
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {ev ? (
          <Callout tone={tone} title={pick(ev.title)}>
            <p>{pick(ev.explanation)}</p>
            <p className="mt-1 font-semibold">{pick(ev.recommended_action)}</p>
          </Callout>
        ) : (
          <Callout tone="info">{t("measure.noMoisture")}</Callout>
        )}
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
          {batch.criteria_max_moisture_pct !== null && (
            <Badge tone="outline">{t("batches.criterionLabel", { value: num(batch.criteria_max_moisture_pct) ?? "" })}</Badge>
          )}
          {batch.criteria_validated === false && <span>{t("batches.criterionNotValidated")}</span>}
          {ev && (
            <span className="font-mono">
              {t("alerts.ruleVersion")}: {ev.rule_version}
            </span>
          )}
        </div>
        <p className="flex items-start gap-2 text-xs text-ink-subtle">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {t("disclaimer.full")}
        </p>
      </CardContent>
    </Card>
  );
}

function LatestCard({ batch }: { batch: BatchDetail }) {
  const { t, tx, lang } = useI18n();
  const l = batch.latest;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("measure.latest")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-md border border-line p-3">
            <p className="text-xs text-ink-subtle">{t("kind.periodic")}</p>
            <p className="tabular text-2xl font-bold">{formatPct(l?.grain_moisture_pct)}</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {l?.grain_moisture_source && <SourceBadge source={l.grain_moisture_source} simulated={l.grain_moisture_is_simulated} />}
              {l?.grain_moisture_method && !l.grain_moisture_is_simulated && (
                <Badge tone="outline">{tx(`method.${l.grain_moisture_method}`)}</Badge>
              )}
            </div>
            <p className="mt-1 text-xs text-ink-subtle">{formatDateTime(l?.grain_moisture_measured_at, lang)}</p>
          </div>
          <div className="rounded-md border border-line p-3">
            <p className="text-xs text-ink-subtle">{t("measure.temperature")}</p>
            <p className="tabular text-2xl font-bold">{formatTemp(l?.temperature_c)}</p>
            <p className="mt-1 text-xs text-ink-subtle">{t("kind.continuous")}</p>
          </div>
          <div className="rounded-md border border-line p-3">
            <p className="text-xs text-ink-subtle">{t("measure.humidity")}</p>
            <p className="tabular text-2xl font-bold">{formatPct(l?.relative_humidity_pct, 0)}</p>
            <p className="mt-1 text-xs text-ink-subtle">{formatDateTime(l?.environment_measured_at, lang)}</p>
          </div>
        </div>
        {l?.environment_is_simulated && <Callout tone="sim">{t("sim.notice")}</Callout>}
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className="text-ink-muted">{t("batches.device")}:</span>
          {batch.device ? (
            <>
              <span className="font-mono font-medium">{batch.device.device_code}</span>
              <ConnectionBadge status={batch.device.connection_status} />
              {batch.device.is_simulator && <SimulatedBadge />}
            </>
          ) : (
            <span>{t("batches.noDevice")}</span>
          )}
          <FreshnessIndicator at={l?.last_received_at} label={t("freshness.lastMeasurement")} />
        </div>
      </CardContent>
    </Card>
  );
}

function StatusCard({ batch }: { batch: BatchDetail }) {
  const { t, tx } = useI18n();
  const update = useUpdateBatch(batch.id, { label: batch.batch_code });
  if (!batch.can_edit || batch.allowed_transitions.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("batches.changeStatus")}</CardTitle>
        <CardDescription>{t("batches.statusNote")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {batch.allowed_transitions.map((s) => (
          <Button
            key={s}
            variant={s === "CLOSED" ? "outline" : "secondary"}
            size="sm"
            loading={update.isPending && update.variables?.status === s}
            onClick={async () => {
              try {
                const outcome = await update.mutateAsync({ status: s, expected_updated_at: batch.updated_at });
                if (outcome.kind === "queued") toast.info(t("offline.savedOffline"));
                else toast.success(t("batches.statusChanged"));
              } catch (err) {
                toast.error(err instanceof ApiError ? err.message : t("common.unknownError"));
              }
            }}
          >
            <ArrowRight aria-hidden />
            {t("batches.moveTo", { status: tx(`batchStatus.${s}`) })}
          </Button>
        ))}
      </CardContent>
    </Card>
  );
}

function Inspections({ batch }: { batch: BatchDetail }) {
  const { t, lang } = useI18n();
  const { user } = useSession();
  const qc = useQueryClient();
  const { data, isLoading } = useInspections(batch.id);
  const [notes, setNotes] = useState("");
  const [recommendation, setRecommendation] = useState("");
  const [observed, setObserved] = useState("");
  const add = useMutation({
    mutationFn: () =>
      api.post(`/batches/${batch.id}/inspections`, {
        notes,
        recommendation: recommendation || null,
        observed_moisture_pct: observed ? Number(observed) : null,
      }),
    onSuccess: () => {
      toast.success(t("batches.inspectionSaved"));
      setNotes("");
      setRecommendation("");
      setObserved("");
      void qc.invalidateQueries({ queryKey: ["inspections", batch.id] });
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });
  const canAdd = user?.role === "OFFICER" || user?.role === "ADMIN";
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_22rem]">
      <div className="space-y-3">
        {isLoading ? (
          <LoadingBlock rows={2} />
        ) : !data?.length ? (
          <EmptyState title={t("batches.inspectionNone")} />
        ) : (
          data.map((i) => (
            <Card key={i.id} className="space-y-2 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-subtle">
                <span className="font-semibold text-ink">{i.author_name}</span>
                <span>{formatDateTime(i.created_at, lang)}</span>
              </div>
              <p className="text-sm whitespace-pre-wrap">{i.notes}</p>
              {i.recommendation && (
                <Callout tone="info" title={t("batches.recommendation")}>
                  {i.recommendation}
                </Callout>
              )}
              {i.observed_moisture_pct !== null && (
                <p className="text-xs text-ink-muted">
                  {t("batches.observedMoisture")}: {formatPct(i.observed_moisture_pct)}
                </p>
              )}
            </Card>
          ))
        )}
      </div>
      {canAdd && (
        <Card className="h-fit">
          <CardHeader>
            <CardTitle>{t("batches.inspectionAdd")}</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                if (notes.trim().length >= 2) add.mutate();
              }}
            >
              <Field id="insp-notes" label={t("batches.inspectionNotes")}>
                <Textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} required />
              </Field>
              <Field id="insp-rec" label={t("batches.recommendation")} optionalLabel={t("common.optional")}>
                <Textarea rows={2} value={recommendation} onChange={(e) => setRecommendation(e.target.value)} />
              </Field>
              <Field id="insp-moist" label={t("batches.observedMoisture")} optionalLabel={t("common.optional")}>
                <Input inputMode="decimal" value={observed} onChange={(e) => setObserved(e.target.value)} />
              </Field>
              <Button type="submit" className="w-full" loading={add.isPending}>
                {t("common.save")}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function Sharing({ batch }: { batch: BatchDetail }) {
  const { t, lang } = useI18n();
  const qc = useQueryClient();
  const [identifier, setIdentifier] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["batch", batch.id] });
  const share = useMutation({
    mutationFn: () => api.post(`/batches/${batch.id}/shares`, { officer_identifier: identifier.trim() }),
    onSuccess: () => {
      toast.success(t("batches.shared"));
      setIdentifier("");
      void refresh();
    },
    onError: (err) => toast.error(err instanceof ApiError && err.status === 404 ? t("common.notFound") : t("common.unknownError")),
  });
  const unshare = useMutation({
    mutationFn: (officerId: string) => api.delete(`/batches/${batch.id}/shares/${officerId}`),
    onSuccess: () => void refresh(),
  });
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>{t("batches.sharing")}</CardTitle>
          <CardDescription>{t("batches.shareHint")}</CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="flex flex-col gap-2 sm:flex-row sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              if (identifier.trim().length >= 3) share.mutate();
            }}
          >
            <Field id="officer" label={t("batches.shareIdentifier")} className="flex-1">
              <Input value={identifier} onChange={(e) => setIdentifier(e.target.value)} />
            </Field>
            <Button type="submit" loading={share.isPending}>
              <UserPlus aria-hidden />
              {t("batches.shareSubmit")}
            </Button>
          </form>
        </CardContent>
      </Card>
      <Card>
        <CardContent className="pt-4 sm:pt-5">
          {batch.shared_with.length === 0 ? (
            <p className="text-sm text-ink-muted">{t("batches.shareNone")}</p>
          ) : (
            <ul className="divide-y divide-line">
              {batch.shared_with.map((s) => (
                <li key={s.officer_id} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <span>
                    <span className="font-medium">{s.officer_name}</span>
                    <span className="block text-xs text-ink-subtle">{formatDate(s.shared_at, lang)}</span>
                  </span>
                  <Button variant="ghost" size="sm" onClick={() => unshare.mutate(s.officer_id)}>
                    <X aria-hidden />
                    {t("batches.shareRemove")}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function BatchDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { t, tx, lang } = useI18n();
  const router = useRouter();
  const { data: batch, error, isLoading, refetch, cachedAt } = useBatch(id);
  const measurements = useMeasurements(id, { limit: BATCH_PAGE_MEASUREMENTS });
  const del = useDeleteBatch();

  if (isLoading) return <LoadingBlock rows={5} />;
  if (error || !batch) return <ErrorState error={error} onRetry={() => void refetch()} />;

  return (
    <>
      <BackLink href="/batches" label={t("nav.batches")} />
      <PageHeader
        title={batch.batch_code}
        description={batch.storage_location}
        actions={
          <>
            <Button variant="outline" size="sm" asChild>
              <Link href={`/monitoring?batch=${batch.id}`}>
                <Gauge aria-hidden />
                {t("batches.monitor")}
              </Link>
            </Button>
            <Button variant="outline" size="sm" asChild>
              <Link href={`/reports?batch=${batch.id}`}>
                <BarChart3 aria-hidden />
                {t("batches.viewReport")}
              </Link>
            </Button>
            {batch.can_edit && batch.status !== "CLOSED" && (
              <>
                <Button variant="outline" size="sm" asChild>
                  <Link href={`/batches/${batch.id}/edit`}>
                    <Pencil aria-hidden />
                    {t("common.edit")}
                  </Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link href={`/assessment?batch=${batch.id}`}>
                    <ClipboardCheck aria-hidden />
                    {t("assessment.openAssessment")}
                  </Link>
                </Button>
                <ManualMeasurementDialog batchId={batch.id} cropType={batch.crop_type} />
              </>
            )}
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <BatchStatusBadge status={batch.status} />
          <Badge tone="outline">{t("crop.MAIZE")}</Badge>
          {batch.open_alert_count > 0 && (
            <Link href="/alerts">
              <Badge tone="danger">
                {t("nav.alerts")}: {batch.open_alert_count}
              </Badge>
            </Link>
          )}
        </div>
      </PageHeader>
      <CachedDataNotice cachedAt={cachedAt} />

      <Tabs defaultValue="overview" className="mt-2">
        <TabsList>
          <TabsTrigger value="overview">{t("batches.overview")}</TabsTrigger>
          <TabsTrigger value="measurements">{t("batches.measurements")}</TabsTrigger>
          <TabsTrigger value="inspections">{t("batches.inspections")}</TabsTrigger>
          {batch.can_edit && <TabsTrigger value="sharing">{t("batches.sharing")}</TabsTrigger>}
        </TabsList>
        <TabsContent value="overview" className="space-y-4">
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <EvaluationCard batch={batch} />
            <LatestCard batch={batch} />
          </div>
          {batch.status !== "CLOSED" && <InsightsCard batchId={batch.id} />}
          <AssistantCard batchId={batch.id} />
          <StatusCard batch={batch} />
          <Card>
            <CardContent className="pt-4 sm:pt-5">
              <DefinitionList
                items={[
                  { label: t("batches.crop"), value: t("crop.MAIZE") },
                  { label: t("batches.harvestDate"), value: formatDate(batch.harvest_date, lang) },
                  {
                    label: t("batches.quantity"),
                    value: batch.quantity_value !== null ? `${num(batch.quantity_value)} ${tx(`units.${batch.quantity_unit}`)}` : "—",
                  },
                  { label: t("batches.owner"), value: batch.owner_name ?? "—" },
                  { label: t("batches.createdAt"), value: formatDateTime(batch.created_at, lang) },
                  { label: t("batches.notes"), value: batch.notes || "—" },
                ]}
              />
            </CardContent>
          </Card>
          {batch.can_edit && batch.status === "REGISTERED" && (
            <div className="flex justify-end">
              <Button
                variant="ghost"
                className="text-danger"
                loading={del.isPending}
                onClick={async () => {
                  if (!window.confirm(t("batches.deleteConfirm"))) return;
                  try {
                    await del.mutateAsync(batch.id);
                    toast.success(t("batches.deleted"));
                    router.replace("/batches");
                  } catch (err) {
                    toast.error(err instanceof ApiError ? tx(`batches.${err.code}`) : t("common.unknownError"));
                  }
                }}
              >
                <Trash2 aria-hidden />
                {t("common.delete")}
              </Button>
            </div>
          )}
        </TabsContent>
        <TabsContent value="measurements">
          <Card>
            {measurements.isLoading ? (
              <LoadingBlock rows={3} className="p-4" />
            ) : measurements.error ? (
              <ErrorState error={measurements.error} />
            ) : (
              <MeasurementsTable items={measurements.data?.items ?? []} />
            )}
          </Card>
        </TabsContent>
        <TabsContent value="inspections">
          <Inspections batch={batch} />
        </TabsContent>
        {batch.can_edit && (
          <TabsContent value="sharing">
            <Sharing batch={batch} />
          </TabsContent>
        )}
      </Tabs>
    </>
  );
}
