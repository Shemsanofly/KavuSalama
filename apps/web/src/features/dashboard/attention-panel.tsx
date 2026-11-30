"use client";

import { ArrowRight, BellRing, CheckCircle2 } from "lucide-react";
import Link from "next/link";

import { SeverityBadge, SimulatedBadge } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Alert, Page } from "@/lib/api/types";
import { relativeTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { cn } from "@/lib/utils";

/** The three most urgent open alerts with their recommended action: "what do I do next?" */
export function AttentionPanel() {
  const { t, pick, lang } = useI18n();
  const { data } = useCachedQuery<Page<Alert>>(["alerts", "attention"], "/alerts?state=active&limit=3", {
    refetchInterval: 60_000,
  });
  if (!data) return null;
  if (data.total === 0) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-primary/20 bg-primary-soft px-4 py-3 text-sm text-primary-dark" role="status">
        <CheckCircle2 className="size-4 shrink-0" aria-hidden />
        {t("dashboard.attentionNone")}
      </div>
    );
  }
  return (
    <Card className="border-warning/30" data-testid="attention-panel">
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="flex items-center gap-2">
          <span className="flex size-8 items-center justify-center rounded-lg bg-warning-soft text-warning">
            <BellRing className="size-4" aria-hidden />
          </span>
          {t("dashboard.attentionTitle")}
          <span className="rounded-full bg-danger px-2 text-xs font-bold text-white">{data.total}</span>
        </CardTitle>
        <Link href="/alerts" className="text-sm font-medium text-primary hover:underline">
          {t("common.viewAll")}
        </Link>
      </CardHeader>
      <CardContent>
        <ul className="grid grid-cols-1 gap-3 lg:grid-cols-3">
          {data.items.map((a) => (
            <li
              key={a.id}
              className={cn(
                "flex flex-col gap-2 rounded-lg border border-line bg-surface p-3",
                a.severity === "CRITICAL" ? "border-l-4 border-l-danger" : "border-l-4 border-l-warning",
              )}
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <SeverityBadge severity={a.severity} />
                {a.is_simulated && <SimulatedBadge />}
                <span className="ml-auto text-xs text-ink-subtle">{relativeTime(a.last_triggered_at, lang)}</span>
              </div>
              <p className="font-semibold leading-snug">{pick(a.title)}</p>
              <p className="line-clamp-3 text-sm text-ink-muted">{pick(a.recommended_action)}</p>
              <div className="mt-auto flex items-center justify-between gap-2 pt-1">
                <span className="font-mono text-xs text-ink-subtle">{a.batch_code ?? a.device_code}</span>
                <Button asChild size="sm" variant="secondary">
                  <Link href={`/alerts?id=${a.id}`}>
                    {t("dashboard.attentionOpen")}
                    <ArrowRight aria-hidden />
                  </Link>
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
