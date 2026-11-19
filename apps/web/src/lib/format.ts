import type { Lang } from "@/lib/api/types";
import { translate } from "@/lib/i18n";
import { num } from "@/lib/utils";

const TZ = "Africa/Dar_es_Salaam";

export function formatDateTime(value: string | Date | null | undefined, lang: Lang): string {
  if (!value) return "—";
  const d = typeof value === "string" ? new Date(value) : value;
  return new Intl.DateTimeFormat(lang === "sw" ? "sw-TZ" : "en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: TZ,
  }).format(d);
}

export function formatDate(value: string | Date | null | undefined, lang: Lang): string {
  if (!value) return "—";
  const d = typeof value === "string" ? new Date(value.length === 10 ? `${value}T00:00:00Z` : value) : value;
  return new Intl.DateTimeFormat(lang === "sw" ? "sw-TZ" : "en-GB", {
    dateStyle: "medium",
    timeZone: value && typeof value === "string" && value.length === 10 ? "UTC" : TZ,
  }).format(d);
}

export function formatShortTime(value: string | number | Date, lang: Lang, withDate = false): string {
  const d = new Date(value);
  return new Intl.DateTimeFormat(lang === "sw" ? "sw-TZ" : "en-GB", {
    ...(withDate ? { day: "2-digit", month: "short" } : {}),
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TZ,
  }).format(d);
}

export function relativeTime(value: string | null | undefined, lang: Lang, now = Date.now()): string {
  if (!value) return translate(lang, "common.never");
  const diffMin = Math.round((now - new Date(value).getTime()) / 60000);
  if (diffMin < 1) return translate(lang, "common.justNow");
  if (diffMin < 60) return translate(lang, "common.minutesAgo", { n: diffMin });
  const h = Math.round(diffMin / 60);
  if (h < 48) return translate(lang, "common.hoursAgo", { n: h });
  return translate(lang, "common.daysAgo", { n: Math.round(h / 24) });
}

export function formatPct(value: string | number | null | undefined, digits = 1): string {
  const n = num(value);
  return n === null ? "—" : `${n.toFixed(digits)}%`;
}

export function formatTemp(value: string | number | null | undefined): string {
  const n = num(value);
  return n === null ? "—" : `${n.toFixed(1)}°C`;
}

export type Freshness = "fresh" | "aging" | "stale" | "none";

/** Data freshness relative to the crop's stale threshold (default 180 min). */
export function freshness(value: string | null | undefined, staleMinutes = 180, now = Date.now()): Freshness {
  if (!value) return "none";
  const ageMin = (now - new Date(value).getTime()) / 60000;
  if (ageMin < Math.min(60, staleMinutes / 2)) return "fresh";
  if (ageMin < staleMinutes) return "aging";
  return "stale";
}

/** Value for <input type="datetime-local"> in local time. */
export function toLocalInput(date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
