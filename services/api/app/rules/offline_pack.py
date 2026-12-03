"""Offline rules pack: what a phone needs to give provisional moisture advice without internet.

The web app caches this pack and runs the same moisture rules locally
(`apps/web/src/lib/rules/offline-engine.ts`) when a reading is saved offline. The result is
labelled provisional on the phone; the server re-evaluates the reading when it is synced.

Parity between the two implementations is enforced by shared files in `shared/rules/`:
`offline-rules-pack.json` (messages) and `moisture-vectors.json` (inputs and expected
results), checked by both pytest and vitest. Regenerate after changing rules or messages:

    python -m app.rules.offline_pack --write ../../shared/rules
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from app.rules import engine
from app.rules.messages import CROP_NAMES, MESSAGES

MOISTURE_RULES = (
    "MOISTURE_INVALID",
    "MOISTURE_ABOVE_CRITERION",
    "MOISTURE_CRITERION_MET",
    "MOISTURE_UNEVEN",
)
PACK_FORMAT = 1


def static_pack() -> dict:
    return {
        "format": PACK_FORMAT,
        "rule_version": engine.RULE_VERSION,
        "crop_names": CROP_NAMES,
        "messages": {code: MESSAGES[code] for code in MOISTURE_RULES},
    }


def criteria_entry(c: engine.Criteria, *, is_validated: bool | None = None) -> dict:
    entry = {
        "crop_type": c.crop_type,
        "version": c.version,
        "max_storage_moisture_pct": str(c.max_storage_moisture_pct),
        "moisture_valid_min_pct": str(c.moisture_valid_min_pct),
        "moisture_valid_max_pct": str(c.moisture_valid_max_pct),
        "moisture_sample_spread_pct": str(c.moisture_sample_spread_pct),
    }
    if is_validated is not None:
        entry["is_validated"] = is_validated
    return entry


def evaluate_manual_moisture(
    criteria: engine.Criteria,
    moisture_pct: Decimal | None = None,
    samples: Sequence[Decimal] | None = None,
) -> list[engine.RuleResult]:
    """Moisture rules for the newest manual reading, in the order the ingestion pipeline
    applies them (moisture rule, then sample spread)."""
    if samples:
        moisture_pct = engine.mean_of_samples(samples)
    results: list[engine.RuleResult] = []
    if moisture_pct is not None:
        quality = engine.assess_quality(criteria, moisture_pct, None, None)
        moisture = engine.evaluate_moisture(criteria, moisture_pct, quality.moisture_plausible)
        if moisture:
            results.append(moisture)
    if samples:
        spread = engine.evaluate_sample_spread(criteria, samples)
        if spread:
            results.append(spread)
    return results


# Inputs covering each rule, boundaries and rounding (Decimal ROUND_HALF_EVEN).
VECTOR_CASES: list[dict] = [
    {"name": "single above", "moisture": "16.2"},
    {"name": "single met", "moisture": "13.1"},
    {"name": "boundary equals criterion", "moisture": "13.5"},
    {"name": "just above criterion", "moisture": "13.51"},
    {"name": "half-even rounding down", "moisture": "13.25"},
    {"name": "half-even rounding up", "moisture": "13.35"},
    {"name": "invalid high", "moisture": "40"},
    {"name": "invalid low", "moisture": "5.99"},
    {"name": "valid minimum", "moisture": "6"},
    {"name": "uneven spread and above", "samples": ["13.0", "13.2", "15.6"]},
    {"name": "hidden wet pocket", "samples": ["13.0", "13.2", "14.0"]},
    {"name": "even and met", "samples": ["13.1", "13.3", "13.2"]},
    {"name": "even and above", "samples": ["14.0", "14.5", "15.0"]},
    {"name": "mean rounds to hundredths", "samples": ["10.05", "10.10", "10.20"]},
    {"name": "mean exactly at criterion with wet sample", "samples": ["13.45", "13.55"]},
    {"name": "spread exactly at limit", "samples": ["12.0", "14.0"]},
    {"name": "mean invalid", "samples": ["3", "4"]},
    {"name": "ten samples", "samples": [str(12 + i / 10) for i in range(10)]},
    {
        "name": "custom criterion",
        "moisture": "13.0",
        "criteria": {"max_storage_moisture_pct": "12.5", "moisture_sample_spread_pct": "1.5"},
    },
    {
        "name": "custom spread",
        "samples": ["12.0", "13.6"],
        "criteria": {"max_storage_moisture_pct": "14.0", "moisture_sample_spread_pct": "1.5"},
    },
]

BASE_CRITERIA = engine.Criteria(
    crop_type="MAIZE",
    max_storage_moisture_pct=Decimal("13.5"),
    moisture_valid_min_pct=Decimal("6"),
    moisture_valid_max_pct=Decimal("35"),
    humidity_warning_pct=Decimal("70"),
    humidity_exposure_hours=Decimal("12"),
    stale_after_minutes=180,
    moisture_sample_spread_pct=Decimal("2.0"),
)


def build_vectors() -> list[dict]:
    out = []
    for case in VECTOR_CASES:
        overrides = {k: Decimal(v) for k, v in case.get("criteria", {}).items()}
        criteria = engine.Criteria(**{**BASE_CRITERIA.__dict__, **overrides})
        samples = [Decimal(s) for s in case["samples"]] if "samples" in case else None
        moisture = Decimal(case["moisture"]) if "moisture" in case else None
        results = evaluate_manual_moisture(criteria, moisture, samples)
        out.append(
            {
                "name": case["name"],
                "criteria": criteria_entry(criteria),
                "input": {k: case[k] for k in ("moisture", "samples") if k in case},
                "expected": [
                    {
                        "rule_code": r.rule_code,
                        "status": str(r.status),
                        "severity": str(r.severity),
                        "raises_alert": r.raises_alert,
                        "title": r.title,
                        "explanation": r.explanation,
                        "recommended_action": r.recommended_action,
                    }
                    for r in results
                ],
            }
        )
    return out


def write(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    dump = {"ensure_ascii": False, "indent": 2}
    (directory / "offline-rules-pack.json").write_text(json.dumps(static_pack(), **dump) + "\n")
    (directory / "moisture-vectors.json").write_text(json.dumps(build_vectors(), **dump) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", required=True, help="directory, e.g. ../../shared/rules")
    write(Path(parser.parse_args().write))
