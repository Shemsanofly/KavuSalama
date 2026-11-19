"use client";

import { useState } from "react";

import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { qs } from "@/lib/api/client";
import type { AuditLog, Page } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";

const PAGE = 50;

export default function AuditPage() {
  const { t, lang } = useI18n();
  const [action, setAction] = useState("");
  const [filter, setFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, isLoading, refetch } = useCachedQuery<Page<AuditLog>>(
    ["audit", filter, offset],
    `/admin/audit-logs${qs({ action: filter, limit: PAGE, offset })}`,
  );
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1;

  return (
    <>
      <PageHeader title={t("admin.auditTitle")} />
      <form
        className="mb-3 flex gap-2 sm:w-96"
        onSubmit={(e) => {
          e.preventDefault();
          setOffset(0);
          setFilter(action);
        }}
      >
        <Input value={action} onChange={(e) => setAction(e.target.value)} placeholder="device. / batch. / admin." aria-label={t("admin.auditAction")} />
        <Button type="submit" variant="outline">
          {t("common.apply")}
        </Button>
      </form>
      {isLoading ? (
        <LoadingBlock rows={4} />
      ) : error || !data ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : (
        <Card>
          <Table>
            <THead>
              <TR>
                <TH>{t("admin.auditTime")}</TH>
                <TH>{t("admin.auditAction")}</TH>
                <TH>{t("admin.auditActor")}</TH>
                <TH>{t("admin.auditEntity")}</TH>
                <TH>{t("admin.auditDetails")}</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((l) => (
                <TR key={l.id}>
                  <TD className="text-xs whitespace-nowrap">{formatDateTime(l.created_at, lang)}</TD>
                  <TD className="font-mono text-xs">{l.action}</TD>
                  <TD className="text-xs">{l.actor_name ?? "—"}</TD>
                  <TD className="font-mono text-xs">
                    {l.entity_type}
                    <span className="block text-ink-subtle">{l.entity_id?.slice(0, 8)}</span>
                  </TD>
                  <TD className="max-w-xs font-mono text-[11px] break-words text-ink-muted">
                    {l.details ? JSON.stringify(l.details) : "—"}
                    {l.ip_address && <span className="block">{l.ip_address}</span>}
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
          <div className="flex items-center justify-between border-t border-line p-3 text-sm">
            <span className="text-ink-muted">{t("common.page", { page: offset / PAGE + 1, pages })}</span>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
                {t("common.previous")}
              </Button>
              <Button size="sm" variant="outline" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
                {t("common.next")}
              </Button>
            </div>
          </div>
        </Card>
      )}
    </>
  );
}
