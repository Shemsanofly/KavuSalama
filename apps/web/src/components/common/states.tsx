"use client";

import { AlertCircle, ArrowLeft, DatabaseZap, Inbox, RefreshCw } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, NetworkError } from "@/lib/api/client";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function EmptyState({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-line-strong bg-surface px-6 py-10 text-center", className)}>
      <div className="rounded-full bg-primary-soft p-3 text-primary">{icon ?? <Inbox className="size-6" aria-hidden />}</div>
      <div className="space-y-1">
        <p className="font-semibold">{title}</p>
        {description && <p className="max-w-md text-sm text-ink-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const { t } = useI18n();
  const message =
    error instanceof NetworkError
      ? t("common.networkError")
      : error instanceof ApiError && (error.status === 404 || error.status === 403)
        ? t("common.notFound")
        : t("common.loadError");
  return (
    <div role="alert" className={cn("flex flex-col items-center gap-3 rounded-lg border border-danger/25 bg-danger-soft px-6 py-8 text-center text-danger-ink", className)}>
      <AlertCircle className="size-6" aria-hidden />
      <p className="text-sm font-medium">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw aria-hidden />
          {t("common.retry")}
        </Button>
      )}
    </div>
  );
}

export function LoadingBlock({ rows = 3, className }: { rows?: number; className?: string }) {
  const { t } = useI18n();
  return (
    <div className={cn("space-y-3", className)} role="status" aria-live="polite">
      <span className="sr-only">{t("common.loading")}</span>
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
    </div>
  );
}

/** Shown whenever data comes from this device's cache instead of the server. */
export function CachedDataNotice({ cachedAt }: { cachedAt: number | null }) {
  const { t, lang } = useI18n();
  if (!cachedAt) return null;
  return (
    <div className="flex items-start gap-2 rounded-md border border-warning/30 bg-warning-soft px-3 py-2 text-xs text-warning-ink" role="status">
      <DatabaseZap className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <span>{t("freshness.cached", { time: formatDateTime(new Date(cachedAt), lang) })}</span>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 space-y-1">
        <h1 className="text-xl font-bold sm:text-2xl">{title}</h1>
        {description && <p className="text-sm text-ink-muted">{description}</p>}
        {children}
      </div>
      {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon,
  tone = "default",
  href,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon: React.ReactNode;
  tone?: "default" | "warning" | "danger" | "success";
  href?: string;
}) {
  const toneClass = {
    default: "bg-primary-soft text-primary",
    success: "bg-primary-soft text-primary",
    warning: "bg-warning-soft text-warning",
    danger: "bg-danger-soft text-danger",
  }[tone];
  const inner = (
    <div className="flex h-full items-start gap-3 rounded-lg border border-line bg-surface p-4 shadow-[var(--shadow-card)] transition-colors hover:border-line-strong">
      <div className={cn("rounded-md p-2 [&_svg]:size-5", toneClass)} aria-hidden>
        {icon}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-ink-muted">{label}</p>
        <p className="tabular text-2xl font-bold">{value}</p>
        {hint && <p className="text-xs text-ink-subtle">{hint}</p>}
      </div>
    </div>
  );
  return href ? (
    <Link href={href} className="block rounded-lg">
      {inner}
    </Link>
  ) : (
    inner
  );
}

export function DefinitionList({ items }: { items: { label: string; value: React.ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
      {items.map((i) => (
        <div key={i.label} className="min-w-0">
          <dt className="text-xs font-medium text-ink-subtle">{i.label}</dt>
          <dd className="text-sm break-words">{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Small "back to …" link shown above detail page headers. */
export function BackLink({ href, label }: { href: string; label: string }) {
  return (
    <Link
      href={href}
      className="no-print mb-2 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-ink-muted hover:text-primary-dark"
    >
      <ArrowLeft className="size-4" aria-hidden />
      {label}
    </Link>
  );
}
