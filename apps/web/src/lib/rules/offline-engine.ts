/**
 * Provisional moisture advice on the phone while offline.
 *
 * Mirrors the server's moisture rules (services/api/app/rules/engine.py) using the rules pack
 * cached from GET /rules/offline-pack. All arithmetic uses integer hundredths so results match
 * the server's Decimal maths exactly; parity is checked against shared/rules/*.json in the unit
 * tests. The server re-evaluates every reading when it is synced: these results are always
 * shown as provisional.
 */
import type { Bilingual, Severity } from "@/lib/api/types";

export interface OfflineCriteria {
  crop_type: string;
  version: number;
  max_storage_moisture_pct: string;
  moisture_valid_min_pct: string;
  moisture_valid_max_pct: string;
  moisture_sample_spread_pct: string;
  is_validated?: boolean;
}

export interface OfflineRulesPack {
  format: number;
  rule_version: string;
  crop_names: Record<string, Bilingual>;
  messages: Record<string, { title: Bilingual; explanation: Bilingual; action: Bilingual }>;
  criteria?: OfflineCriteria[];
}

export interface OfflineEvaluation {
  rule_code: string;
  status: string;
  severity: Severity;
  raises_alert: boolean;
  title: Bilingual;
  explanation: Bilingual;
  recommended_action: Bilingual;
  rule_version: string;
  triggering_condition: string;
  provisional: true;
}

export const SUPPORTED_PACK_FORMAT = 1;

/** Decimal text or number with at most two decimals -> integer hundredths. */
export function toHundredths(value: string | number): number {
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) throw new Error(`Not a number: ${value}`);
  return Math.round(n * 100);
}

/** Round numerator/denominator to an integer, ties to even (Python Decimal default). */
function divHalfEven(num: number, den: number): number {
  const q = Math.floor(num / den);
  const twice = 2 * (num - q * den);
  if (twice > den) return q + 1;
  if (twice < den) return q;
  return q % 2 === 0 ? q : q + 1;
}

/** Average of samples in hundredths, rounded to hundredths (server: mean_of_samples). */
export function meanHundredths(samples: number[]): number {
  return divHalfEven(
    samples.reduce((a, b) => a + b, 0),
    samples.length,
  );
}

function digits(h: number, decimals: 1 | 2): string {
  const sign = h < 0 ? "-" : "";
  const abs = Math.abs(h);
  const unit = decimals === 2 ? 100 : 10;
  const frac = String(abs % unit).padStart(decimals, "0");
  return `${sign}${Math.floor(abs / unit)}.${frac}`;
}

/** Server `_fmt_reading`: as recorded, two decimals at most (13.51, 13.5, 16.0). */
export function fmtReading(h: number): string {
  return h % 10 === 0 ? digits(h / 10, 1) : digits(h, 2);
}

/** Server `_fmt`: one decimal, ties to even. */
export function fmtOne(h: number): string {
  return digits(divHalfEven(h, 10), 1);
}

function render(pack: OfflineRulesPack, code: string, params: Record<string, string | number>) {
  const entry = pack.messages[code];
  if (!entry) throw new Error(`Rule ${code} missing from offline pack`);
  const fill = (part: Bilingual): Bilingual => {
    const out = {} as Bilingual;
    for (const lang of Object.keys(part) as (keyof Bilingual)[]) {
      const crop = params.crop as string | undefined;
      const local = { ...params, crop: crop && pack.crop_names[crop] ? pack.crop_names[crop][lang] : crop ?? "" };
      out[lang] = part[lang].replace(/\{(\w+)\}/g, (_, k: string) => String(local[k as keyof typeof local] ?? `{${k}}`));
    }
    return out;
  };
  return { title: fill(entry.title), explanation: fill(entry.explanation), recommended_action: fill(entry.action) };
}

function result(
  pack: OfflineRulesPack,
  code: string,
  status: string,
  severity: Severity,
  condition: string,
  params: Record<string, string | number>,
  raises_alert = true,
): OfflineEvaluation {
  return {
    rule_code: code,
    status,
    severity,
    raises_alert,
    triggering_condition: condition,
    rule_version: pack.rule_version,
    provisional: true,
    ...render(pack, code, params),
  };
}

/**
 * Moisture rules for a new manual reading: either one value or 2-10 handheld-meter samples
 * (then the average is the batch's reading), in the server's order: moisture, then spread.
 */
export function evaluateOffline(
  pack: OfflineRulesPack,
  criteria: OfflineCriteria,
  input: { moisture?: number | string | null; samples?: (number | string)[] | null },
): OfflineEvaluation[] {
  const limit = toHundredths(criteria.max_storage_moisture_pct);
  const vmin = toHundredths(criteria.moisture_valid_min_pct);
  const vmax = toHundredths(criteria.moisture_valid_max_pct);
  const spreadLimit = toHundredths(criteria.moisture_sample_spread_pct);
  const samples = input.samples && input.samples.length > 0 ? input.samples.map(toHundredths) : null;
  const value = samples ? meanHundredths(samples) : input.moisture != null && input.moisture !== "" ? toHundredths(input.moisture) : null;
  const out: OfflineEvaluation[] = [];

  if (value !== null) {
    const params = { value: fmtReading(value), limit: fmtOne(limit), min: fmtOne(vmin), max: fmtOne(vmax), crop: criteria.crop_type };
    if (value < vmin || value > vmax) {
      out.push(result(pack, "MOISTURE_INVALID", "MOISTURE_INVALID", "WARNING", `grain_moisture_pct=${params.value} outside [${params.min}, ${params.max}]`, params));
    } else if (value > limit) {
      out.push(result(pack, "MOISTURE_ABOVE_CRITERION", "CONTINUE_DRYING", "WARNING", `grain_moisture_pct=${params.value} > criterion ${params.limit}`, params));
    } else {
      out.push(result(pack, "MOISTURE_CRITERION_MET", "MOISTURE_CRITERION_MET", "INFO", `grain_moisture_pct=${params.value} <= criterion ${params.limit}`, params, false));
    }
  }

  if (samples && samples.length >= 2) {
    const lo = Math.min(...samples);
    const hi = Math.max(...samples);
    const mean = meanHundredths(samples);
    const spread = hi - lo;
    const hiddenWet = mean <= limit && limit < hi;
    if (spread > spreadLimit || hiddenWet) {
      const params = {
        count: samples.length,
        min: fmtReading(lo),
        max: fmtReading(hi),
        mean: fmtReading(mean),
        spread: fmtReading(spread),
        limit: fmtOne(limit),
      };
      const reason =
        spread > spreadLimit
          ? `sample spread ${params.spread} > ${fmtReading(spreadLimit)}`
          : `max sample ${params.max} > criterion ${params.limit} >= mean ${params.mean}`;
      out.push(result(pack, "MOISTURE_UNEVEN", "CONTINUE_DRYING", "WARNING", reason, params));
    }
  }
  return out;
}
