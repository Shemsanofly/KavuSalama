"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useCriteria } from "@/features/batches/hooks";
import { api, ApiError } from "@/lib/api/client";
import type { CropCriteria } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { useI18n, type TKey } from "@/lib/i18n";
import { num } from "@/lib/utils";

const FIELDS: { key: keyof CropCriteria; label: TKey; step: string }[] = [
  { key: "max_storage_moisture_pct", label: "admin.maxMoisture", step: "0.1" },
  { key: "moisture_valid_min_pct", label: "admin.validMin", step: "0.1" },
  { key: "moisture_valid_max_pct", label: "admin.validMax", step: "0.1" },
  { key: "humidity_warning_pct", label: "admin.humidityWarning", step: "0.5" },
  { key: "humidity_exposure_hours", label: "admin.exposureHours", step: "0.5" },
  { key: "max_storage_temp_c", label: "admin.maxTemp", step: "0.5" },
  { key: "stale_after_minutes", label: "admin.staleMinutes", step: "1" },
  { key: "moisture_sample_spread_pct", label: "admin.spread", step: "0.1" },
];

function CriteriaEditor({ c }: { c: CropCriteria }) {
  const { t, lang } = useI18n();
  const qc = useQueryClient();
  const initial = () => Object.fromEntries(FIELDS.map((f) => [f.key, c[f.key] === null ? "" : String(num(c[f.key] as string))]));
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [source, setSource] = useState(c.source_reference);
  useEffect(() => {
    setValues(initial());
    setSource(c.source_reference);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.version, c.is_validated]);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch<CropCriteria>(`/admin/crop-criteria/${c.id}`, body),
    onSuccess: () => {
      toast.success(t("admin.criteriaSaved"));
      void qc.invalidateQueries({ queryKey: ["criteria"] });
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    for (const f of FIELDS) {
      const original = c[f.key] === null ? "" : String(num(c[f.key] as string));
      if (values[f.key] !== original) {
        if (f.key === "max_storage_temp_c" && values[f.key] === "") body.clear_max_storage_temp = true;
        else body[f.key] = Number(values[f.key]);
      }
    }
    if (source !== c.source_reference || Object.keys(body).length) body.source_reference = source;
    if (Object.keys(body).length) save.mutate(body);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>{lang === "sw" ? c.display_name_sw : c.display_name_en}</CardTitle>
          <div className="flex items-center gap-2">
            <Badge tone={c.is_validated ? "success" : "warning"}>{c.is_validated ? t("admin.validated") : t("admin.notValidated")}</Badge>
            <Badge tone="outline">{t("admin.version", { n: c.version })}</Badge>
          </div>
        </div>
        <CardDescription>{formatDateTime(c.updated_at, lang)}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {FIELDS.map((f) => (
              <Field key={f.key} id={`${c.id}-${f.key}`} label={t(f.label)}>
                <Input
                  type="number"
                  step={f.step}
                  value={values[f.key]}
                  onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
                  required={f.key !== "max_storage_temp_c"}
                />
              </Field>
            ))}
          </div>
          <Field id={`${c.id}-source`} label={t("admin.source")}>
            <Textarea rows={4} value={source} onChange={(e) => setSource(e.target.value)} minLength={10} required />
          </Field>
          <Callout tone="warning">{t("admin.validationWarning")}</Callout>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={save.isPending}>
              {t("common.save")}
            </Button>
            {!c.is_validated && (
              <Button type="button" variant="secondary" onClick={() => save.mutate({ is_validated: true })}>
                <BadgeCheck aria-hidden />
                {t("admin.markValidated")}
              </Button>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

export default function CriteriaPage() {
  const { t } = useI18n();
  const { data, error, isLoading, refetch } = useCriteria();
  const run = useMutation({
    mutationFn: () => api.post<{ devices_offline: number; batches_stale: number }>("/admin/monitor/run"),
    onSuccess: (r) => toast.success(t("admin.monitorDone", { offline: r.devices_offline ?? 0, stale: r.batches_stale ?? 0 })),
  });
  return (
    <>
      <PageHeader
        title={t("admin.criteriaTitle")}
        description={t("admin.criteriaSubtitle")}
        actions={
          <Button variant="outline" onClick={() => run.mutate()} loading={run.isPending}>
            <Play aria-hidden />
            {t("admin.runMonitor")}
          </Button>
        }
      />
      {isLoading ? (
        <LoadingBlock rows={3} />
      ) : error || !data ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : (
        <div className="space-y-4">
          {data.map((c) => (
            <CriteriaEditor key={c.id} c={c} />
          ))}
        </div>
      )}
    </>
  );
}
