"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCheck, Clock, CloudOff, MessageSquarePlus, MessageSquareText } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { CachedDataNotice, ErrorState, LoadingBlock } from "@/components/common/states";
import { AlertStatusBadge, SeverityBadge, SimulatedBadge, SourceBadge } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { api, ApiError, isNetworkError } from "@/lib/api/client";
import type { AlertDetail } from "@/lib/api/types";
import { formatDateTime, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { putCache } from "@/lib/offline/cache";
import { useSync } from "@/lib/offline/sync-provider";
import { enqueue } from "@/lib/offline/sync";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { uuid } from "@/lib/utils";

type ActionKind = "acknowledge" | "resolve" | "note";

export function AlertDetailPanel({ alertId }: { alertId: string }) {
  const { t, tx, pick, lang } = useI18n();
  const { user } = useSession();
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const path = `/alerts/${alertId}`;
  const query = useCachedQuery<AlertDetail>(["alert", alertId], path);
  const { items: outbox } = useSync();
  const queued = outbox.filter((i) => i.kind === "alert_action" && i.path.startsWith(`${path}/`));
  const queuedKinds = new Set(queued.map((i) => i.path.slice(path.length + 1)));
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["alerts"] });
    void qc.invalidateQueries({ queryKey: ["alerts-count"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  // Actions carry an id and the phone's time, so they can be queued offline and synced once.
  const act = useMutation({
    mutationFn: async (kind: ActionKind): Promise<{ queued: boolean }> => {
      const id = uuid();
      const offline = { client_action_id: id, client_recorded_at: new Date().toISOString() };
      const target = kind === "note" ? `${path}/actions` : `${path}/${kind}`;
      const method = kind === "note" ? ("POST" as const) : ("PATCH" as const);
      const body = kind === "note" ? { note, ...offline } : { note: note.trim() || null, ...offline };
      const queue = async () => {
        const label = `${query.data ? pick(query.data.title) : alertId} · ${t(`alerts.${kind === "note" ? "addNote" : kind}`)}`;
        await enqueue({ id, userId: user!.id, kind: "alert_action", path: target, body, label, method });
        return { queued: true };
      };
      if (!navigator.onLine) return queue();
      try {
        const data = kind === "note" ? await api.post<AlertDetail>(target, body) : await api.patch<AlertDetail>(target, body);
        if (user) await putCache(user.id, path, data);
        return { queued: false };
      } catch (err) {
        if (isNetworkError(err) && user) return queue();
        throw err;
      }
    },
    onSuccess: ({ queued: wasQueued }, kind) => {
      setNote("");
      refresh();
      void qc.invalidateQueries({ queryKey: ["alert", alertId] });
      if (wasQueued) toast.info(t("offline.savedOffline"));
      else toast.success(kind === "acknowledge" ? t("alerts.acknowledged") : kind === "resolve" ? t("alerts.resolved") : t("alerts.noteSaved"));
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });

  if (query.isLoading) return <LoadingBlock rows={3} />;
  if (query.error || !query.data) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const a = query.data;
  const m = a.triggering_measurement;
  const canAct = user?.role === "ADMIN" || user?.role === "FARMER";
  const resolved = a.status === "RESOLVED" || queuedKinds.has("resolve");

  return (
    <div className="space-y-4" data-testid="alert-detail">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={a.severity} />
        <AlertStatusBadge status={a.status} />
        {a.is_simulated && <SimulatedBadge />}
      </div>
      <div>
        <h2 className="text-lg font-semibold">{pick(a.title)}</h2>
        <p className="text-sm text-ink-muted">
          {a.batch_code && (
            <>
              {t("alerts.batch")}:{" "}
              <Link href={`/batches/${a.batch_id}`} className="font-mono font-medium text-primary-dark hover:underline">
                {a.batch_code}
              </Link>
            </>
          )}
          {a.device_code && (
            <>
              {" · "}
              {t("alerts.device")}: <span className="font-mono">{a.device_code}</span>
            </>
          )}
        </p>
      </div>
      <CachedDataNotice cachedAt={query.cachedAt} />
      {queued.length > 0 && (
        <Callout tone="info" icon={<CloudOff className="size-4" aria-hidden />} title={t("alerts.queuedTitle")}>
          <ul className="list-disc pl-4" data-testid="alert-queued">
            {queued.map((i) => (
              <li key={i.id}>{t(`alerts.queued_${i.path.slice(path.length + 1) as "acknowledge" | "resolve" | "actions"}`)}</li>
            ))}
          </ul>
        </Callout>
      )}
      {a.condition_cleared_at && !resolved && (
        <Callout tone="success">{t("alerts.conditionCleared", { time: formatDateTime(a.condition_cleared_at, lang) })}</Callout>
      )}
      <section className="space-y-1">
        <h3 className="text-xs font-semibold tracking-wide text-ink-subtle uppercase">{t("alerts.explanation")}</h3>
        <p className="text-sm">{pick(a.explanation)}</p>
      </section>
      <Callout tone={a.severity === "CRITICAL" ? "danger" : "warning"} title={t("alerts.recommended")}>
        {pick(a.recommended_action)}
      </Callout>
      <section className="grid grid-cols-2 gap-3 rounded-md border border-line p-3 text-sm">
        <div>
          <p className="text-xs text-ink-subtle">{t("alerts.firstSeen")}</p>
          <p>{formatDateTime(a.first_triggered_at, lang)}</p>
        </div>
        <div>
          <p className="text-xs text-ink-subtle">{t("alerts.lastSeen")}</p>
          <p>{formatDateTime(a.last_triggered_at, lang)}</p>
        </div>
        <div className="col-span-2">
          <p className="text-xs text-ink-subtle">{t("alerts.trigger")}</p>
          <p className="font-mono text-xs break-words">{a.triggering_condition}</p>
          <p className="mt-1 text-xs text-ink-subtle">
            {t("alerts.occurrences", { n: a.occurrence_count })} · {t("alerts.ruleVersion")} {a.rule_version}
          </p>
        </div>
      </section>
      {m && (
        <section className="space-y-2 rounded-md border border-line p-3">
          <h3 className="text-xs font-semibold tracking-wide text-ink-subtle uppercase">{t("alerts.triggeringMeasurement")}</h3>
          <div className="tabular flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {m.grain_moisture_pct !== null && (
              <span>
                {t("measure.grainMoisture")}: <b>{formatPct(m.grain_moisture_pct)}</b>
              </span>
            )}
            {m.temperature_c !== null && (
              <span>
                {t("measure.temperature")}: <b>{formatTemp(m.temperature_c)}</b>
              </span>
            )}
            {m.relative_humidity_pct !== null && (
              <span>
                {t("measure.humidity")}: <b>{formatPct(m.relative_humidity_pct, 0)}</b>
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-subtle">
            <SourceBadge source={m.source} simulated={m.is_simulated} />
            <span>{formatDateTime(m.measured_at, lang)}</span>
          </div>
        </section>
      )}
      {a.notifications.length > 0 && (
        <ul className="space-y-1" data-testid="alert-notifications">
          {a.notifications.map((n, i) => (
            <li key={i} className="flex items-center gap-2 text-xs text-ink-muted">
              <MessageSquareText className="size-3.5" aria-hidden />
              {n.status === "SENT"
                ? t("alerts.smsSent", { to: n.recipient_masked ?? "" })
                : n.status === "PENDING"
                  ? t("alerts.smsPending")
                  : t("alerts.smsNotSent")}
            </li>
          ))}
        </ul>
      )}
      <section className="space-y-2">
        <h3 className="text-xs font-semibold tracking-wide text-ink-subtle uppercase">{t("alerts.timeline")}</h3>
        {a.actions.length === 0 ? (
          <p className="text-sm text-ink-muted">—</p>
        ) : (
          <ol className="space-y-2 border-l-2 border-line pl-4">
            {a.actions.map((ac) => (
              <li key={ac.id} className="text-sm">
                <p className="font-medium">
                  {tx(`alerts.action_${ac.action_type}`)} · <span className="text-ink-muted">{ac.user_name}</span>
                </p>
                {ac.note && <p className="whitespace-pre-wrap text-ink-muted">{ac.note}</p>}
                <p className="flex items-center gap-1 text-xs text-ink-subtle">
                  <Clock className="size-3" aria-hidden />
                  {formatDateTime(ac.client_recorded_at ?? ac.created_at, lang)}
                  {ac.client_recorded_at && <span>· {t("alerts.recordedOffline")}</span>}
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>
      {!resolved && (
        <section className="space-y-3 border-t border-line pt-4">
          <Field id={`note-${a.id}`} label={t("alerts.addNote")} optionalLabel={t("common.optional")}>
            <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("alerts.notePlaceholder")} />
          </Field>
          {!canAct && <p className="text-xs text-ink-subtle">{t("alerts.officerCannotAct")}</p>}
          <div className="flex flex-wrap gap-2">
            {canAct && a.status === "OPEN" && !queuedKinds.has("acknowledge") && (
              <Button variant="warning" onClick={() => act.mutate("acknowledge")} loading={act.isPending && act.variables === "acknowledge"}>
                <Check aria-hidden />
                {t("alerts.acknowledge")}
              </Button>
            )}
            {canAct && (
              <Button onClick={() => act.mutate("resolve")} loading={act.isPending && act.variables === "resolve"}>
                <CheckCheck aria-hidden />
                {t("alerts.resolve")}
              </Button>
            )}
            <Button
              variant="outline"
              disabled={note.trim().length < 2}
              onClick={() => act.mutate("note")}
              loading={act.isPending && act.variables === "note"}
            >
              <MessageSquarePlus aria-hidden />
              {t("alerts.addNote")}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}
