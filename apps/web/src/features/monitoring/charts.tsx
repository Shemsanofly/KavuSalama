"use client";

import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { Measurement } from "@/lib/api/types";
import { formatDateTime, formatShortTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { num } from "@/lib/utils";

/**
 * Chart conventions (validated with the dataviz palette checks):
 * - one measure per chart (no dual axes): moisture, temperature and humidity are separate
 * - 2px lines, recessive grid, tooltip on hover
 * - categorical series colours never reuse the reserved status colours (amber/red)
 * - criteria are dashed reference lines with a text label, not colour alone
 * - manual and simulated points get distinct marker shapes, explained in the legend below
 */
export const SERIES_COLORS = ["#2a78d6", "#1baf7a", "#6250d6", "#e87ba4", "#008300"];
const INK_MUTED = "#4b5f53";
const GRID = "#e6ece8";
const AXIS = { fontSize: 11, fill: "#6b7c71" };

type Point = {
  t: number;
  value: number;
  source: Measurement["source"];
  simulated: boolean;
  quality: Measurement["quality_status"];
};

function toPoints(items: Measurement[], field: "grain_moisture_pct" | "temperature_c" | "relative_humidity_pct"): Point[] {
  return items
    .filter((m) => m[field] !== null && m.quality_status !== "INVALID")
    .map((m) => ({
      t: new Date(m.measured_at).getTime(),
      value: num(m[field]) as number,
      source: m.source,
      simulated: m.is_simulated,
      quality: m.quality_status,
    }))
    .sort((a, b) => a.t - b.t);
}

function PointMarker(props: { cx?: number; cy?: number; payload?: Point; color: string }) {
  const { cx, cy, payload, color } = props;
  if (cx === undefined || cy === undefined || !payload) return null;
  if (payload.quality === "SUSPECT") {
    return <path d={`M${cx - 4},${cy - 4}L${cx + 4},${cy + 4}M${cx + 4},${cy - 4}L${cx - 4},${cy + 4}`} stroke="#dc2626" strokeWidth={2} />;
  }
  if (payload.source === "MANUAL") {
    return <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} transform={`rotate(45 ${cx} ${cy})`} fill={color} stroke="#fff" strokeWidth={2} />;
  }
  if (payload.simulated) {
    return <circle cx={cx} cy={cy} r={4} fill="#fff" stroke={color} strokeWidth={2} />;
  }
  return <circle cx={cx} cy={cy} r={4} fill={color} stroke="#fff" strokeWidth={2} />;
}

function ChartTooltip({
  active,
  payload,
  unit,
}: {
  active?: boolean;
  payload?: { payload: Point }[];
  unit: string;
}) {
  const { lang, tx, t } = useI18n();
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="font-semibold text-ink">
        {p.value.toFixed(1)}
        {unit}
      </p>
      <p className="text-ink-muted">{formatDateTime(new Date(p.t), lang)}</p>
      <p className="text-ink-muted">
        {p.simulated ? t("sim.badge") : tx(`source.${p.source}`)}
        {p.quality !== "VALID" ? ` · ${tx(`quality.${p.quality}`)}` : ""}
      </p>
    </div>
  );
}

export function TimeSeriesChart({
  measurements,
  field,
  unit,
  color = SERIES_COLORS[0],
  reference,
  referenceLabel,
  height = 220,
  ariaLabel,
  showMarkers,
}: {
  measurements: Measurement[];
  field: "grain_moisture_pct" | "temperature_c" | "relative_humidity_pct";
  unit: string;
  color?: string;
  reference?: number | null;
  referenceLabel?: string;
  height?: number;
  ariaLabel: string;
  showMarkers?: boolean;
}) {
  const { lang, t } = useI18n();
  const points = useMemo(() => toPoints(measurements, field), [measurements, field]);
  const spanDays = points.length > 1 ? (points[points.length - 1].t - points[0].t) / 86_400_000 : 0;
  const markers = showMarkers ?? points.length <= 60;

  if (points.length === 0) {
    return (
      <div className="flex items-center justify-center rounded-md border border-dashed border-line text-sm text-ink-subtle" style={{ height }}>
        {t("common.noData")}
      </div>
    );
  }
  const values = points.map((p) => p.value);
  const lo = Math.min(...values, reference ?? Infinity);
  const hi = Math.max(...values, reference ?? -Infinity);
  const pad = Math.max(1, (hi - lo) * 0.15);

  return (
    <figure aria-label={ariaLabel} className="w-full">
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={points} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tick={AXIS}
            tickLine={false}
            axisLine={{ stroke: GRID }}
            minTickGap={36}
            tickFormatter={(v) => formatShortTime(v, lang, spanDays > 1)}
          />
          <YAxis
            tick={AXIS}
            tickLine={false}
            axisLine={false}
            width={36}
            allowDecimals={false}
            domain={[Math.floor(lo - pad), Math.ceil(hi + pad)]}
          />
          {reference !== undefined && reference !== null && (
            <ReferenceLine
              y={reference}
              stroke={INK_MUTED}
              strokeDasharray="5 4"
              strokeWidth={1.5}
              label={{ value: referenceLabel, position: "insideTopRight", fill: INK_MUTED, fontSize: 11 }}
            />
          )}
          <Tooltip content={<ChartTooltip unit={unit} />} cursor={{ stroke: INK_MUTED, strokeDasharray: "3 3" }} />
          <Line
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={2}
            dot={markers ? (p) => <PointMarker key={`${p.index}`} {...p} color={color} /> : false}
            activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2, fill: color }}
            isAnimationActive={false}
            connectNulls
          />
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}

export function MarkerLegend({ includeSimulated, includeManual }: { includeSimulated: boolean; includeManual: boolean }) {
  const { t, tx } = useI18n();
  const color = SERIES_COLORS[0];
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted">
      <li className="flex items-center gap-1.5">
        <svg width="12" height="12" aria-hidden>
          <circle cx="6" cy="6" r="4" fill={color} />
        </svg>
        {tx("source.DEVICE")}
      </li>
      {includeManual && (
        <li className="flex items-center gap-1.5">
          <svg width="12" height="12" aria-hidden>
            <rect x="2" y="2" width="8" height="8" transform="rotate(45 6 6)" fill={color} />
          </svg>
          {t("kind.manual")}
        </li>
      )}
      {includeSimulated && (
        <li className="flex items-center gap-1.5">
          <svg width="12" height="12" aria-hidden>
            <circle cx="6" cy="6" r="4" fill="#fff" stroke={color} strokeWidth="2" />
          </svg>
          {t("kind.simulated")}
        </li>
      )}
      <li className="flex items-center gap-1.5">
        <svg width="12" height="12" aria-hidden>
          <path d="M2,2L10,10M10,2L2,10" stroke="#dc2626" strokeWidth="2" />
        </svg>
        {tx("quality.SUSPECT")}
      </li>
    </ul>
  );
}

/** Multi-batch moisture trend for the dashboard (categorical, legend + direct end labels). */
export function MultiBatchMoistureChart({
  rows,
  criterion,
  height = 260,
}: {
  rows: { batch_id: string; batch_code: string; measured_at: string; grain_moisture_pct: string | number }[];
  criterion: number | null;
  height?: number;
}) {
  const { lang, t } = useI18n();
  const series = useMemo(() => {
    const map = new Map<string, { code: string; points: { t: number; value: number }[] }>();
    for (const r of rows) {
      const entry = map.get(r.batch_id) ?? { code: r.batch_code, points: [] };
      entry.points.push({ t: new Date(r.measured_at).getTime(), value: num(r.grain_moisture_pct) as number });
      map.set(r.batch_id, entry);
    }
    // Colour follows the batch (stable order by batch code), never its rank in the data.
    return [...map.entries()]
      .sort((a, b) => a[1].code.localeCompare(b[1].code))
      .map(([id, s], i) => ({ id, ...s, color: SERIES_COLORS[i % SERIES_COLORS.length] }));
  }, [rows]);

  if (series.length === 0) {
    return (
      <div className="flex items-center justify-center rounded-md border border-dashed border-line text-sm text-ink-subtle" style={{ height }}>
        {t("common.noData")}
      </div>
    );
  }
  const all = series.flatMap((s) => s.points.map((p) => p.value));
  const lo = Math.min(...all, criterion ?? Infinity);
  const hi = Math.max(...all, criterion ?? -Infinity);

  return (
    <div>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            allowDuplicatedCategory={false}
            tick={AXIS}
            tickLine={false}
            axisLine={{ stroke: GRID }}
            minTickGap={40}
            tickFormatter={(v) => formatShortTime(v, lang, true)}
          />
          <YAxis
            tick={AXIS}
            tickLine={false}
            axisLine={false}
            width={36}
            allowDecimals={false}
            domain={[Math.floor(lo - 1), Math.ceil(hi + 1)]}
          />
          {criterion !== null && (
            <ReferenceLine
              y={criterion}
              stroke={INK_MUTED}
              strokeDasharray="5 4"
              strokeWidth={1.5}
              label={{ value: t("batches.criterionLabel", { value: criterion }), position: "insideTopRight", fill: INK_MUTED, fontSize: 11 }}
            />
          )}
          <Tooltip
            labelFormatter={(v) => formatDateTime(new Date(Number(v)), lang)}
            formatter={(value, _name, item) => [
              `${Number(value).toFixed(1)}%`,
              (item?.payload as { code?: string } | undefined)?.code ?? "",
            ]}
            contentStyle={{ borderRadius: 8, borderColor: "#dde6df", fontSize: 12 }}
          />
          {series.map((s) => (
            <Line
              key={s.id}
              data={s.points.map((p) => ({ ...p, code: s.code }))}
              dataKey="value"
              name={s.code}
              type="monotone"
              stroke={s.color}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
      {series.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted" aria-label="Legend">
          {series.map((s) => (
            <li key={s.id} className="flex items-center gap-1.5">
              <span className="h-0.5 w-4 rounded" style={{ background: s.color }} aria-hidden />
              <span className="font-mono">{s.code}</span>
              <span className="text-ink-subtle">{s.points.at(-1)?.value.toFixed(1)}%</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
