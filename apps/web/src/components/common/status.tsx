"use client";

import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  CircleHelp,
  Droplets,
  FlaskConical,
  Hand,
  OctagonAlert,
  Radio,
  WifiOff,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type {
  AlertStatus,
  BatchStatus,
  ConnectionStatus,
  MeasurementSource,
  MonitoringStatus,
  Severity,
} from "@/lib/api/types";
import { formatDateTime, freshness, relativeTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

const MONITORING: Record<MonitoringStatus, { tone: "success" | "warning" | "danger" | "neutral" | "info"; icon: typeof CheckCircle2 }> = {
  PROCEED_WITH_CHECKS: { tone: "success", icon: CheckCircle2 },
  CONTINUE_DRYING: { tone: "warning", icon: Droplets },
  INSPECTION_REQUIRED: { tone: "danger", icon: AlertTriangle },
  MEASUREMENT_UNAVAILABLE: { tone: "neutral", icon: CircleHelp },
  DEVICE_OFFLINE: { tone: "danger", icon: WifiOff },
};

export function MonitoringStatusBadge({ status, withHint = false }: { status: MonitoringStatus | null; withHint?: boolean }) {
  const { tx } = useI18n();
  if (!status) return null;
  const { tone, icon: Icon } = MONITORING[status];
  return (
    <span className="inline-flex flex-col gap-0.5">
      <Badge tone={tone} data-status={status}>
        <Icon aria-hidden />
        {tx(`monitoringStatus.${status}`)}
      </Badge>
      {withHint && <span className="text-xs text-ink-subtle">{tx(`monitoringStatus.${status}_hint`)}</span>}
    </span>
  );
}

const BATCH_TONE: Record<BatchStatus, "info" | "warning" | "success" | "neutral" | "outline"> = {
  REGISTERED: "outline",
  DRYING: "warning",
  READY_FOR_REVIEW: "info",
  STORED: "success",
  CLOSED: "neutral",
};

export function BatchStatusBadge({ status }: { status: BatchStatus }) {
  const { tx } = useI18n();
  return <Badge tone={BATCH_TONE[status]}>{tx(`batchStatus.${status}`)}</Badge>;
}

export function ConnectionBadge({ status }: { status: ConnectionStatus }) {
  const { tx } = useI18n();
  const tone = status === "ONLINE" ? "success" : status === "OFFLINE" ? "danger" : "neutral";
  return (
    <Badge tone={tone}>
      <span
        className={`size-2 rounded-full ${status === "ONLINE" ? "bg-primary" : status === "OFFLINE" ? "bg-danger" : "bg-ink-subtle"}`}
        aria-hidden
      />
      {tx(`connection.${status}`)}
    </Badge>
  );
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { tx } = useI18n();
  const tone = severity === "CRITICAL" ? "danger" : severity === "WARNING" ? "warning" : "info";
  const Icon = severity === "CRITICAL" ? OctagonAlert : severity === "WARNING" ? AlertTriangle : CheckCircle2;
  return (
    <Badge tone={tone}>
      <Icon aria-hidden />
      {tx(`severity.${severity}`)}
    </Badge>
  );
}

export function AlertStatusBadge({ status }: { status: AlertStatus }) {
  const { tx } = useI18n();
  const tone = status === "OPEN" ? "danger" : status === "ACKNOWLEDGED" ? "warning" : "success";
  return <Badge tone={tone}>{tx(`alertStatus.${status}`)}</Badge>;
}

export function SimulatedBadge({ className }: { className?: string }) {
  const { t } = useI18n();
  return (
    <Badge tone="sim" className={className} title={t("kind.simulated")}>
      <FlaskConical aria-hidden />
      {t("sim.badge")}
    </Badge>
  );
}

export function SourceBadge({ source, simulated }: { source: MeasurementSource; simulated?: boolean }) {
  const { tx } = useI18n();
  if (simulated || source === "SIMULATOR") return <SimulatedBadge />;
  const Icon = source === "MANUAL" ? Hand : Radio;
  return (
    <Badge tone={source === "MANUAL" ? "info" : "outline"}>
      <Icon aria-hidden />
      {tx(`source.${source}`)}
    </Badge>
  );
}

export function FreshnessIndicator({
  at,
  staleMinutes,
  label,
}: {
  at: string | null | undefined;
  staleMinutes?: number;
  label?: string;
}) {
  const { t, lang } = useI18n();
  const f = freshness(at, staleMinutes);
  const color = { fresh: "bg-primary", aging: "bg-warning", stale: "bg-danger", none: "bg-ink-subtle" }[f];
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-muted" title={at ? formatDateTime(at, lang) : undefined}>
      {f === "none" ? <CircleDashed className="size-3.5" aria-hidden /> : <span className={`size-2 rounded-full ${color}`} aria-hidden />}
      <span>
        {label ? `${label}: ` : ""}
        {at ? relativeTime(at, lang) : t("freshness.none")}
      </span>
      <span className="sr-only">({t(`freshness.${f}`)})</span>
    </span>
  );
}
