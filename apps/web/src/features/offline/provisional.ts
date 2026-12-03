"use client";

import type { Bilingual, Decimal, Severity } from "@/lib/api/types";
import { useCachedQuery } from "@/lib/queries";
import {
  SUPPORTED_PACK_FORMAT,
  evaluateOffline,
  fmtReading,
  meanHundredths,
  toHundredths,
  type OfflineRulesPack,
} from "@/lib/rules/offline-engine";

/** Rules pack cached on this device (fetched whenever online, used when offline). */
export function useOfflineRulesPack() {
  return useCachedQuery<OfflineRulesPack>(["rules-pack"], "/rules/offline-pack");
}

/** What the result screens show: a server result, or provisional advice computed offline. */
export interface ShownResult {
  batch_id: string;
  provisional: boolean;
  /** Provisional only: false when no rules pack is cached on this device. */
  adviceAvailable: boolean;
  evaluations: {
    rule_code: string;
    severity: Severity;
    title: Bilingual;
    explanation: Bilingual;
    recommended_action: Bilingual;
  }[];
  assessment: { count: number; mean: Decimal; min: Decimal; max: Decimal; spread: Decimal } | null;
}

export function provisionalResult(
  pack: OfflineRulesPack | undefined,
  batchId: string,
  cropType: string | undefined,
  input: { moisture?: number | null; samples?: number[] },
): ShownResult {
  const samples = input.samples && input.samples.length > 1 ? input.samples : undefined;
  const h = samples?.map(toHundredths);
  const assessment = h
    ? {
        count: h.length,
        mean: fmtReading(meanHundredths(h)),
        min: fmtReading(Math.min(...h)),
        max: fmtReading(Math.max(...h)),
        spread: fmtReading(Math.max(...h) - Math.min(...h)),
      }
    : null;
  const criteria =
    pack && pack.format === SUPPORTED_PACK_FORMAT
      ? pack.criteria?.find((c) => c.crop_type === (cropType ?? "MAIZE"))
      : undefined;
  if (!pack || !criteria) return { batch_id: batchId, provisional: true, adviceAvailable: false, evaluations: [], assessment };
  return {
    batch_id: batchId,
    provisional: true,
    adviceAvailable: true,
    evaluations: evaluateOffline(pack, criteria, { moisture: input.moisture, samples }),
    assessment,
  };
}
