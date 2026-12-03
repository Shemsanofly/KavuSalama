"use client";

import { Clock, Cpu, Sparkles, Wind } from "lucide-react";

import { LoadingBlock } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { BatchInsights } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { cn } from "@/lib/utils";

const PROVIDER_KEY = {
  huawei_modelarts: "insights.providerModelArts",
  local: "insights.providerLocal",
  local_fallback: "insights.providerFallback",
} as const;

export function InsightsCard({ batchId }: { batchId: string }) {
  const { t, tx, pick, lang } = useI18n();
  const { data, isLoading } = useCachedQuery<BatchInsights>(["insights", batchId], `/batches/${batchId}/insights`, {
    refetchInterval: 120_000,
  });
  if (isLoading) return <LoadingBlock rows={1} />;
  if (!data) return null;
  const eq = data.equilibrium;
  const fc = data.drying_forecast;
  const limit = data.criterion_pct;

  return (
    <Card className="border-info/30" data-testid="insights-card">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <span className="flex size-8 items-center justify-center rounded-lg bg-info-soft text-info">
              <Sparkles className="size-4" aria-hidden />
            </span>
            {t("insights.title")}
          </CardTitle>
          <Badge tone={data.provider === "huawei_modelarts" ? "success" : "outline"}>
            <Cpu aria-hidden />
            {t(PROVIDER_KEY[data.provider])}
          </Badge>
        </div>
        <CardDescription>{t("insights.subtitle")}</CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <section className="space-y-1.5 rounded-lg border border-line p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-ink-muted">
            <Wind className="size-3.5" aria-hidden />
            {t("insights.emcTitle")}
          </p>
          {eq.available ? (
            <>
              <p className="tabular text-lg font-bold">{t("insights.emcValue", { value: eq.emc_pct ?? "" })}</p>
              <p className={cn("text-sm", eq.relation === "rewetting" ? "font-medium text-warning-ink" : "text-ink-muted")}>
                {tx(`insights.emc_${eq.relation}`, { limit })}
              </p>
              <p className="text-xs text-ink-subtle">
                {t("insights.emcBasis", { temp: eq.temperature_c ?? "", rh: eq.relative_humidity_pct ?? "", hours: eq.window_hours ?? "" })}
              </p>
            </>
          ) : (
            <p className="text-sm text-ink-muted">{tx(`insights.emc_${eq.reason}`)}</p>
          )}
        </section>
        <section className="space-y-1.5 rounded-lg border border-line p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-ink-muted">
            <Clock className="size-3.5" aria-hidden />
            {t("insights.forecastTitle")}
          </p>
          {fc.status === "forecast" ? (
            <>
              <p className="tabular text-lg font-bold">{t("insights.forecastValue", { hours: fc.hours_to_criterion ?? "" })}</p>
              <p className="text-sm text-ink-muted">{t("insights.forecastEta", { time: formatDateTime(fc.eta, lang) })}</p>
              <p className="text-xs text-ink-subtle">
                {t("insights.confidence", { level: tx(`insights.confidence_${fc.confidence}`) })} ·{" "}
                {t("insights.forecastBasis", { n: fc.points, r2: fc.r2 ?? "" })}
              </p>
            </>
          ) : (
            <p className="text-sm text-ink-muted">{tx(`insights.fc_${fc.status === "already_met" ? "already_met" : fc.reason}`)}</p>
          )}
        </section>
        <div className="space-y-1 text-xs text-ink-subtle md:col-span-2">
          <p>{t("insights.method")}</p>
          <p>{pick(data.disclaimer)}</p>
        </div>
      </CardContent>
    </Card>
  );
}
