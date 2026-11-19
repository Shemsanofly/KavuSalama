"use client";

import { EmptyState } from "@/components/common/states";
import { SourceBadge } from "@/components/common/status";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import type { Measurement } from "@/lib/api/types";
import { formatDateTime, formatPct, formatTemp } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

export function MeasurementsTable({ items }: { items: Measurement[] }) {
  const { t, tx, lang } = useI18n();
  if (items.length === 0) return <EmptyState title={t("batches.measurementsEmpty")} />;
  return (
    <Table>
      <THead>
        <TR>
          <TH>{t("measure.measuredAt")}</TH>
          <TH>{t("measure.grainMoisture")}</TH>
          <TH>{t("measure.temperature")}</TH>
          <TH>{t("measure.humidity")}</TH>
          <TH>{t("measure.source")}</TH>
          <TH>{t("measure.quality")}</TH>
        </TR>
      </THead>
      <TBody>
        {items.map((m) => (
          <TR key={m.id}>
            <TD className="whitespace-nowrap">{formatDateTime(m.measured_at, lang)}</TD>
            <TD className="tabular font-medium">
              {formatPct(m.grain_moisture_pct)}
              {m.moisture_method && <span className="block text-[11px] font-normal text-ink-subtle">{tx(`method.${m.moisture_method}`)}</span>}
            </TD>
            <TD className="tabular">{formatTemp(m.temperature_c)}</TD>
            <TD className="tabular">{formatPct(m.relative_humidity_pct, 0)}</TD>
            <TD>
              <SourceBadge source={m.source} simulated={m.is_simulated} />
              {m.note && <span className="mt-1 block max-w-48 text-xs text-ink-subtle">{m.note}</span>}
            </TD>
            <TD>
              <Badge tone={m.quality_status === "VALID" ? "success" : "danger"} title={m.quality_notes?.join("; ")}>
                {tx(`quality.${m.quality_status}`)}
              </Badge>
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}
