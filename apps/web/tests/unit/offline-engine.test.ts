import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { evaluateOffline, fmtOne, meanHundredths, type OfflineCriteria, type OfflineRulesPack } from "@/lib/rules/offline-engine";

// Generated from the server's rules engine (python -m app.rules.offline_pack --write ...).
const SHARED = resolve(__dirname, "../../../../shared/rules");
const pack = JSON.parse(readFileSync(`${SHARED}/offline-rules-pack.json`, "utf8")) as OfflineRulesPack;
const vectors = JSON.parse(readFileSync(`${SHARED}/moisture-vectors.json`, "utf8")) as {
  name: string;
  criteria: OfflineCriteria;
  input: { moisture?: string; samples?: string[] };
  expected: Record<string, unknown>[];
}[];

describe("offline moisture engine matches the server", () => {
  it("has vectors to check", () => expect(vectors.length).toBeGreaterThan(15));

  it.each(vectors.map((v) => [v.name, v] as const))("%s", (_name, v) => {
    const got = evaluateOffline(pack, v.criteria, v.input).map((e) => ({
      rule_code: e.rule_code,
      status: e.status,
      severity: e.severity,
      raises_alert: e.raises_alert,
      title: e.title,
      explanation: e.explanation,
      recommended_action: e.recommended_action,
    }));
    expect(got).toEqual(v.expected);
  });

  it("accepts numbers as typed by the farmer", () => {
    const c = vectors[0].criteria;
    const fromNumbers = evaluateOffline(pack, c, { samples: [13.0, 13.2, 15.6] });
    const fromText = evaluateOffline(pack, c, { samples: ["13.0", "13.2", "15.6"] });
    expect(fromNumbers).toEqual(fromText);
    expect(fromNumbers.every((e) => e.provisional && e.rule_version === pack.rule_version)).toBe(true);
  });

  it("rounds like Python Decimal (ties to even)", () => {
    expect(meanHundredths([1325, 1326])).toBe(1326); // 1325.5 -> even 1326
    expect(meanHundredths([1324, 1325])).toBe(1324); // 1324.5 -> even 1324
    expect(fmtOne(1325)).toBe("13.2");
    expect(fmtOne(1335)).toBe("13.4");
  });

  it("returns nothing without a moisture value", () => {
    expect(evaluateOffline(pack, vectors[0].criteria, { moisture: null })).toEqual([]);
  });
});
