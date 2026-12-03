"use client";

import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { toLocalInput } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { ProvisionalNotice } from "@/features/offline/provisional-notice";
import { provisionalResult, useOfflineRulesPack, type ShownResult } from "@/features/offline/provisional";
import { useManualMeasurement } from "./hooks";

function parseNum(v: string): number | null {
  if (v.trim() === "") return null;
  const n = Number(v.replace(",", "."));
  return Number.isFinite(n) ? n : NaN;
}

export function ManualMeasurementDialog({
  batchId,
  cropType,
  dependsOn,
  trigger,
}: {
  batchId: string;
  /** Used for provisional offline advice (defaults to maize). */
  cropType?: string;
  /** Outbox id of an offline-created batch that must sync first. */
  dependsOn?: string;
  trigger?: React.ReactNode;
}) {
  const { t, tx, pick } = useI18n();
  const [open, setOpen] = useState(false);
  const [measuredAt, setMeasuredAt] = useState(toLocalInput());
  // Until the user picks a time, "now" is taken at save time (the field shows minutes only).
  const [timeEdited, setTimeEdited] = useState(false);
  const [moisture, setMoisture] = useState("");
  const [temp, setTemp] = useState("");
  const [rh, setRh] = useState("");
  const [method, setMethod] = useState<"calibrated_meter" | "manual_entry">("calibrated_meter");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ShownResult | null>(null);
  const rulesPack = useOfflineRulesPack();
  const mutation = useManualMeasurement(batchId, { dependsOn });

  function reset() {
    setMeasuredAt(toLocalInput());
    setTimeEdited(false);
    setMoisture("");
    setTemp("");
    setRh("");
    setNote("");
    setError(null);
    setResult(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const m = parseNum(moisture);
    const tc = parseNum(temp);
    const h = parseNum(rh);
    if (m === null && tc === null && h === null) return setError(t("validation.atLeastOneValue"));
    if ([m, h].some((v) => v !== null && (Number.isNaN(v) || v < 0 || v > 100)))
      return setError(t("validation.range", { min: 0, max: 100 }));
    if (tc !== null && (Number.isNaN(tc) || tc < -40 || tc > 85)) return setError(t("validation.range", { min: -40, max: 85 }));
    const when = timeEdited ? new Date(measuredAt) : new Date();
    if (Number.isNaN(when.getTime()) || when.getTime() > Date.now() + 5 * 60_000) return setError(t("validation.futureDate"));
    setError(null);
    try {
      const outcome = await mutation.mutateAsync({
        measured_at: when.toISOString(),
        grain_moisture_pct: m,
        temperature_c: tc,
        relative_humidity_pct: h,
        moisture_method: method,
        note: note.trim() || null,
      });
      if (outcome.kind === "queued") {
        toast.info(t("offline.savedOffline"));
        if (m === null) {
          setOpen(false);
          reset();
        } else {
          setResult(provisionalResult(rulesPack.data, batchId, cropType, { moisture: m }));
        }
      } else {
        toast.success(outcome.result.status === "duplicate" ? t("manual.duplicate") : t("manual.saved"));
        setResult({ ...outcome.result, provisional: false, adviceAvailable: true });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.unknownError"));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) reset();
      }}
    >
      <DialogTrigger asChild>
        {trigger ?? (
          <Button size="sm">
            <Plus aria-hidden />
            {t("batches.addMeasurement")}
          </Button>
        )}
      </DialogTrigger>
      <DialogContent closeLabel={t("common.close")}>
        <DialogHeader>
          <DialogTitle>{t("manual.title")}</DialogTitle>
          <DialogDescription>{t("manual.hint")}</DialogDescription>
        </DialogHeader>
        {result ? (
          <div className="space-y-3" data-testid="manual-result">
            <p className="text-sm font-semibold">{t("manual.resultTitle")}</p>
            {result.provisional && <ProvisionalNotice adviceAvailable={result.adviceAvailable} savedAt={rulesPack.cachedAt} />}
            {!result.provisional && result.evaluations.length === 0 && (
              <Callout tone="info">{t(moisture.trim() ? "assessment.notEvaluated" : "common.noData")}</Callout>
            )}
            {result.evaluations.map((ev) => (
              <Callout
                key={ev.rule_code}
                tone={ev.severity === "INFO" ? "success" : ev.severity === "CRITICAL" ? "danger" : "warning"}
                title={pick(ev.title)}
              >
                <p>{pick(ev.explanation)}</p>
                <p className="mt-1 font-medium">{pick(ev.recommended_action)}</p>
              </Callout>
            ))}
            <DialogFooter>
              <Button variant="outline" onClick={reset}>
                {t("batches.addMeasurement")}
              </Button>
              <Button onClick={() => setOpen(false)}>{t("common.close")}</Button>
            </DialogFooter>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4" noValidate>
            {error && <Callout tone="danger" role="alert">{error}</Callout>}
            <Field id="measured_at" label={t("manual.measuredAt")}>
              <Input type="datetime-local" value={measuredAt} max={toLocalInput()} onChange={(e) => {
                setMeasuredAt(e.target.value);
                setTimeEdited(true);
              }} />
            </Field>
            <Field id="moisture" label={t("manual.moisture")}>
              <Input inputMode="decimal" value={moisture} onChange={(e) => setMoisture(e.target.value)} placeholder="13.5" />
            </Field>
            <Field id="method" label={t("manual.method")}>
              <Select value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
                <option value="calibrated_meter">{tx("method.calibrated_meter")}</option>
                <option value="manual_entry">{tx("method.manual_entry")}</option>
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field id="temp" label={t("manual.temperature")} optionalLabel={t("common.optional")}>
                <Input inputMode="decimal" value={temp} onChange={(e) => setTemp(e.target.value)} />
              </Field>
              <Field id="rh" label={t("manual.humidity")} optionalLabel={t("common.optional")}>
                <Input inputMode="decimal" value={rh} onChange={(e) => setRh(e.target.value)} />
              </Field>
            </div>
            <Field id="note" label={t("manual.note")} optionalLabel={t("common.optional")}>
              <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                {t("common.cancel")}
              </Button>
              <Button type="submit" loading={mutation.isPending}>
                {t("manual.submit")}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
