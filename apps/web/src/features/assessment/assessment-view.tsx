"use client";

import { ClipboardCheck, Info, Minus, Plus, RotateCcw, Wheat } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { useBatches, useCriteria, useManualMeasurement } from "@/features/batches/hooks";
import { ProvisionalNotice } from "@/features/offline/provisional-notice";
import { provisionalResult, useOfflineRulesPack, type ShownResult } from "@/features/offline/provisional";
import { ApiError } from "@/lib/api/client";
import { formatPct, toLocalInput } from "@/lib/format";
import { useI18n, type TKey } from "@/lib/i18n";
import { cn, num } from "@/lib/utils";

const MAX_SAMPLES = 10;
const POSITIONS: TKey[] = ["assessment.posTop", "assessment.posMiddle", "assessment.posBottom"];
const METERS = ["Kett PM650", "Kett PM450", "Kett Riceter f", "DICKEY-john mini GAC", "Wile 55"];

function parse(v: string): number | null {
  if (v.trim() === "") return null;
  const n = Number(v.replace(",", "."));
  return Number.isFinite(n) ? n : NaN;
}

/** Samples plotted on a moisture scale with the storage criterion marked. */
function SampleScale({ values, criterion }: { values: number[]; criterion: number | null }) {
  const lo = 8;
  const hi = 26;
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))}%`;
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  return (
    <div className="pt-6 pb-5" aria-hidden>
      <div className="relative h-2 rounded-full bg-gradient-to-r from-primary/30 via-warning/40 to-danger/40">
        {criterion !== null && (
          <div className="absolute -top-5 bottom-[-6px] w-0.5 bg-ink" style={{ left: pos(criterion) }}>
            <span className="absolute -top-0.5 left-1 text-[10px] font-semibold whitespace-nowrap text-ink">≤ {criterion}%</span>
          </div>
        )}
        {values.map((v, i) => (
          <span key={i} className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-info" style={{ left: pos(v) }} />
        ))}
        <span className="absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rotate-45 border-2 border-surface bg-primary-dark" style={{ left: pos(mean) }} />
      </div>
      <div className="mt-2 flex justify-between text-[10px] text-ink-subtle">
        <span>{lo}%</span>
        <span>{hi}%</span>
      </div>
    </div>
  );
}

export function AssessmentView() {
  const { t, tx, pick } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const batches = useBatches({ limit: 200 });
  const criteria = useCriteria();
  const criterion = num(criteria.data?.find((c) => c.crop_type === "MAIZE")?.max_storage_moisture_pct);
  const active = useMemo(() => (batches.data?.items ?? []).filter((b) => b.status !== "CLOSED"), [batches.data]);
  const batchId = params.get("batch") ?? active[0]?.id ?? "";
  const batch = active.find((b) => b.id === batchId);

  const [samples, setSamples] = useState<string[]>(["", "", ""]);
  const [meter, setMeter] = useState("Kett PM650");
  const [measuredAt, setMeasuredAt] = useState(toLocalInput());
  // Until the user picks a time, "now" is taken at save time (the field shows minutes only).
  const [timeEdited, setTimeEdited] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ShownResult | null>(null);
  const rulesPack = useOfflineRulesPack();
  const mutation = useManualMeasurement(batchId);

  const values = samples.map(parse).filter((v): v is number => v !== null && !Number.isNaN(v));
  const stats = values.length
    ? {
        mean: values.reduce((a, b) => a + b, 0) / values.length,
        min: Math.min(...values),
        max: Math.max(...values),
      }
    : null;

  function reset() {
    setSamples(["", "", ""]);
    setMeasuredAt(toLocalInput());
    setTimeEdited(false);
    setNote("");
    setError(null);
    setResult(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = samples.map(parse);
    if (parsed.some((v) => v !== null && (Number.isNaN(v) || v < 0 || v > 100))) {
      return setError(t("validation.range", { min: 0, max: 100 }));
    }
    if (values.length === 0) return setError(t("assessment.needOne"));
    const when = timeEdited ? new Date(measuredAt) : new Date();
    if (Number.isNaN(when.getTime()) || when.getTime() > Date.now() + 5 * 60_000) return setError(t("validation.futureDate"));
    setError(null);
    try {
      const outcome = await mutation.mutateAsync({
        measured_at: when.toISOString(),
        grain_moisture_pct: values.length === 1 ? values[0] : null,
        samples: values.length > 1 ? values : undefined,
        meter_model: meter.trim() || null,
        temperature_c: null,
        relative_humidity_pct: null,
        moisture_method: "calibrated_meter",
        note: note.trim() || null,
      });
      if (outcome.kind === "queued") {
        toast.info(t("offline.savedOffline"));
        setResult(
          provisionalResult(rulesPack.data, batchId, batch?.crop_type, {
            moisture: values.length === 1 ? values[0] : null,
            samples: values.length > 1 ? values : undefined,
          }),
        );
      } else {
        toast.success(t("assessment.saved"));
        setResult({ ...outcome.result, provisional: false, adviceAvailable: true });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.unknownError"));
    }
  }

  if (batches.isLoading) return <LoadingBlock rows={4} />;
  if (batches.error) return <ErrorState error={batches.error} onRetry={() => void batches.refetch()} />;

  return (
    <>
      <PageHeader title={t("assessment.title")} description={t("assessment.subtitle")} />
      {active.length === 0 ? (
        <EmptyState
          icon={<Wheat className="size-6" aria-hidden />}
          title={t("assessment.noBatches")}
          action={
            <Button asChild>
              <Link href="/batches/new">{t("batches.new")}</Link>
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Card>
            <CardContent className="pt-5 sm:pt-6">
              {result ? (
                <div className="space-y-4" data-testid="assessment-result">
                  <h2 className="flex items-center gap-2 text-lg font-semibold">
                    <ClipboardCheck className="size-5 text-primary" aria-hidden />
                    {t("assessment.resultTitle")}
                  </h2>
                  {result.assessment && (
                    <dl className="grid grid-cols-3 gap-2 rounded-lg bg-neutral-soft/70 p-3 text-center">
                      <div>
                        <dt className="text-xs text-ink-subtle">{t("assessment.average")}</dt>
                        <dd className="tabular text-xl font-bold">{formatPct(result.assessment.mean)}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-ink-subtle">{t("assessment.range")}</dt>
                        <dd className="tabular text-sm font-semibold">
                          {formatPct(result.assessment.min)} – {formatPct(result.assessment.max)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs text-ink-subtle">{t("assessment.spread")}</dt>
                        <dd className="tabular text-sm font-semibold">{num(result.assessment.spread)?.toFixed(1)}</dd>
                      </div>
                    </dl>
                  )}
                  {result.provisional && <ProvisionalNotice adviceAvailable={result.adviceAvailable} savedAt={rulesPack.cachedAt} />}
                  {!result.provisional && result.evaluations.length === 0 && (
                    <Callout tone="info">{t("assessment.notEvaluated")}</Callout>
                  )}
                  {result.evaluations.map((ev) => (
                    <Callout
                      key={ev.rule_code}
                      tone={ev.severity === "INFO" ? "success" : ev.severity === "CRITICAL" ? "danger" : "warning"}
                      title={pick(ev.title)}
                    >
                      <p>{pick(ev.explanation)}</p>
                      <p className="mt-1 font-semibold">{pick(ev.recommended_action)}</p>
                    </Callout>
                  ))}
                  <p className="text-xs text-ink-subtle">{t("disclaimer.short")}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={reset}>
                      <RotateCcw aria-hidden />
                      {t("assessment.another")}
                    </Button>
                    <Button variant="outline" asChild>
                      <Link href={`/batches/${result.batch_id}`}>{t("assessment.viewBatch")}</Link>
                    </Button>
                  </div>
                </div>
              ) : (
                <form onSubmit={submit} className="space-y-5" noValidate>
                  {error && (
                    <Callout tone="danger" role="alert">
                      {error}
                    </Callout>
                  )}
                  <Field id="batch" label={t("assessment.batch")}>
                    <Select value={batchId} onChange={(e) => router.replace(`/assessment?batch=${e.target.value}`)}>
                      {active.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.batch_code} — {b.storage_location}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  {batch && (
                    <div className="-mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                      <Badge tone="outline">{tx(`batchStatus.${batch.status}`)}</Badge>
                      {criterion !== null && <Badge tone="outline">{t("batches.criterionLabel", { value: criterion })}</Badge>}
                      {batch.latest?.grain_moisture_pct != null && (
                        <span>
                          {t("freshness.lastMeasurement")}: {formatPct(batch.latest.grain_moisture_pct)}
                        </span>
                      )}
                    </div>
                  )}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Field id="meter" label={t("assessment.meter")} hint={t("assessment.meterHint")}>
                      <Input list="meter-models" value={meter} onChange={(e) => setMeter(e.target.value)} maxLength={60} />
                    </Field>
                    <datalist id="meter-models">
                      {METERS.map((m) => (
                        <option key={m} value={m} />
                      ))}
                    </datalist>
                    <Field id="measured_at" label={t("manual.measuredAt")}>
                      <Input type="datetime-local" value={measuredAt} max={toLocalInput()} onChange={(e) => {
                setMeasuredAt(e.target.value);
                setTimeEdited(true);
              }} />
                    </Field>
                  </div>

                  <fieldset className="space-y-3">
                    <legend className="text-sm font-medium">{t("assessment.samples")}</legend>
                    <p className="text-xs text-ink-subtle">{t("assessment.samplesHint")}</p>
                    <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2" data-testid="sample-list">
                      {samples.map((value, i) => (
                        <li key={i} className="flex items-end gap-2">
                          <Field id={`sample-${i}`} label={`${t("assessment.sampleN", { n: i + 1 })} · ${t(POSITIONS[i] ?? "assessment.posOther")}`} className="flex-1">
                            <Input
                              inputMode="decimal"
                              placeholder="13.5"
                              value={value}
                              onChange={(e) => setSamples(samples.map((s, j) => (j === i ? e.target.value : s)))}
                            />
                          </Field>
                          {samples.length > 1 && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              aria-label={t("assessment.removeSample", { n: i + 1 })}
                              onClick={() => setSamples(samples.filter((_, j) => j !== i))}
                            >
                              <Minus aria-hidden />
                            </Button>
                          )}
                        </li>
                      ))}
                    </ul>
                    {samples.length < MAX_SAMPLES && (
                      <Button type="button" variant="outline" size="sm" onClick={() => setSamples([...samples, ""])}>
                        <Plus aria-hidden />
                        {t("assessment.addSample")}
                      </Button>
                    )}
                  </fieldset>

                  {stats && (
                    <section className="rounded-lg border border-line p-4" aria-label={t("assessment.summary")} data-testid="sample-summary">
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <p className="text-sm font-semibold">{t("assessment.summary")}</p>
                        <p className="tabular text-sm text-ink-muted">
                          {t("assessment.average")}: <b className="text-ink">{stats.mean.toFixed(1)}%</b> · {t("assessment.range")}{" "}
                          {stats.min.toFixed(1)}–{stats.max.toFixed(1)}% · {t("assessment.spread")} {(stats.max - stats.min).toFixed(1)}
                        </p>
                      </div>
                      <SampleScale values={values} criterion={criterion} />
                      {criterion !== null && (
                        <p className={cn("text-sm font-medium", stats.mean > criterion ? "text-warning-ink" : "text-primary-dark")}>
                          {stats.mean > criterion ? t("assessment.previewAbove") : t("assessment.previewBelow")}
                        </p>
                      )}
                      <p className="mt-1 text-xs text-ink-subtle">{t("assessment.previewNote")}</p>
                    </section>
                  )}

                  <Field id="note" label={t("manual.note")} optionalLabel={t("common.optional")}>
                    <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
                  </Field>
                  <Button type="submit" size="lg" className="w-full sm:w-auto" loading={mutation.isPending}>
                    <ClipboardCheck aria-hidden />
                    {t("assessment.submit")}
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>
          <Card className="h-fit">
            <CardHeader>
              <CardTitle>{t("assessment.guideTitle")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <ol className="space-y-3 text-sm">
                {(["assessment.guide1", "assessment.guide2", "assessment.guide3", "assessment.guide4"] as TKey[]).map((k, i) => (
                  <li key={k} className="flex gap-3">
                    <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-bold text-primary-dark">
                      {i + 1}
                    </span>
                    <span className="text-ink-muted">{t(k)}</span>
                  </li>
                ))}
              </ol>
              <p className="flex items-start gap-2 rounded-lg bg-info-soft p-3 text-xs leading-relaxed text-info-ink">
                <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                {t("assessment.guideNote")}
              </p>
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
