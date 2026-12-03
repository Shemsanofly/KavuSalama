"""Deterministic warning and recommendation rules.

The engine is a set of pure functions: given criteria, readings and "now", it returns
structured results. It never touches the database, which keeps every rule unit-testable.

Rule results describe *criteria*, never safety. Meeting the moisture criterion is reported
as one satisfied criterion with other storage checks still required.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from app.models.enums import AlertSeverity, QualityStatus
from app.rules.messages import render

RULE_VERSION = "2026.11-1"

# Plausibility limits for the environmental sensor (SHT3x/DHT22 class sensors in a grain
# store). Values outside these are physically possible for the sensor but implausible in a
# tropical grain store, so they are flagged SUSPECT rather than rejected.
PLAUSIBLE_TEMP_MIN_C = Decimal("0")
PLAUSIBLE_TEMP_MAX_C = Decimal("60")
PLAUSIBLE_RH_MIN_PCT = Decimal("1")

# Two humidity readings further apart than this break a continuous exposure period.
DEFAULT_MAX_GAP = timedelta(minutes=90)


class EvaluationStatus(StrEnum):
    MOISTURE_INVALID = "MOISTURE_INVALID"
    CONTINUE_DRYING = "CONTINUE_DRYING"
    MOISTURE_CRITERION_MET = "MOISTURE_CRITERION_MET"
    HUMIDITY_UNFAVORABLE = "HUMIDITY_UNFAVORABLE"
    TEMPERATURE_UNFAVORABLE = "TEMPERATURE_UNFAVORABLE"
    SENSOR_INVALID = "SENSOR_INVALID"
    DATA_STALE = "DATA_STALE"
    DEVICE_OFFLINE = "DEVICE_OFFLINE"


class BatchMonitoringStatus(StrEnum):
    """Overall, conservative status shown on dashboards (highest-priority first)."""

    DEVICE_OFFLINE = "DEVICE_OFFLINE"
    INSPECTION_REQUIRED = "INSPECTION_REQUIRED"
    CONTINUE_DRYING = "CONTINUE_DRYING"
    MEASUREMENT_UNAVAILABLE = "MEASUREMENT_UNAVAILABLE"
    PROCEED_WITH_CHECKS = "PROCEED_WITH_CHECKS"


@dataclass(frozen=True)
class Criteria:
    crop_type: str
    max_storage_moisture_pct: Decimal
    moisture_valid_min_pct: Decimal
    moisture_valid_max_pct: Decimal
    humidity_warning_pct: Decimal
    humidity_exposure_hours: Decimal
    stale_after_minutes: int
    max_storage_temp_c: Decimal | None = None
    moisture_sample_spread_pct: Decimal = Decimal("2.0")
    version: int = 1


@dataclass(frozen=True)
class Reading:
    measured_at: datetime
    grain_moisture_pct: Decimal | None = None
    temperature_c: Decimal | None = None
    relative_humidity_pct: Decimal | None = None
    quality_status: QualityStatus = QualityStatus.VALID


@dataclass(frozen=True)
class RuleResult:
    rule_code: str
    status: EvaluationStatus
    severity: AlertSeverity
    triggering_condition: str
    title: dict[str, str]
    explanation: dict[str, str]
    recommended_action: dict[str, str]
    raises_alert: bool
    params: dict = field(default_factory=dict)
    rule_version: str = RULE_VERSION

    def to_dict(self) -> dict:
        return {
            "rule_code": self.rule_code,
            "status": self.status.value,
            "severity": self.severity.value,
            "triggering_condition": self.triggering_condition,
            "title": self.title,
            "explanation": self.explanation,
            "recommended_action": self.recommended_action,
            "raises_alert": self.raises_alert,
            "params": self.params,
            "rule_version": self.rule_version,
        }


def _fmt(value: Decimal | float | int) -> str:
    d = Decimal(str(value)).quantize(Decimal("0.1"))
    return format(d, "f")


def _fmt_reading(value: Decimal | float | int) -> str:
    """A measured value as recorded (two decimals at most, e.g. 13.51, 13.5, 16.0), so a
    reading just above a limit never displays as equal to it."""
    text = format(Decimal(str(value)).quantize(Decimal("0.01")), "f")
    return text[:-1] if text.endswith("0") else text


def _result(
    rule_code: str,
    status: EvaluationStatus,
    severity: AlertSeverity,
    condition: str,
    params: dict,
    raises_alert: bool = True,
) -> RuleResult:
    return RuleResult(
        rule_code=rule_code,
        status=status,
        severity=severity,
        triggering_condition=condition,
        title=render(rule_code, "title", params),
        explanation=render(rule_code, "explanation", params),
        recommended_action=render(rule_code, "action", params),
        raises_alert=raises_alert,
        params=params,
    )


# --------------------------------------------------------------------------------------
# Quality assessment (applied on ingestion, before rules)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class QualityAssessment:
    status: QualityStatus
    notes: list[str]
    moisture_plausible: bool
    environment_plausible: bool


def assess_quality(
    criteria: Criteria,
    grain_moisture_pct: Decimal | None,
    temperature_c: Decimal | None,
    relative_humidity_pct: Decimal | None,
) -> QualityAssessment:
    notes: list[str] = []
    moisture_ok = True
    env_ok = True
    if grain_moisture_pct is not None and not (
        criteria.moisture_valid_min_pct <= grain_moisture_pct <= criteria.moisture_valid_max_pct
    ):
        moisture_ok = False
        notes.append(
            f"grain_moisture_pct {_fmt(grain_moisture_pct)} outside plausible range "
            f"{_fmt(criteria.moisture_valid_min_pct)}-{_fmt(criteria.moisture_valid_max_pct)}"
        )
    if temperature_c is not None and not (
        PLAUSIBLE_TEMP_MIN_C <= temperature_c <= PLAUSIBLE_TEMP_MAX_C
    ):
        env_ok = False
        notes.append(
            f"temperature_c {_fmt(temperature_c)} outside plausible range "
            f"{_fmt(PLAUSIBLE_TEMP_MIN_C)}-{_fmt(PLAUSIBLE_TEMP_MAX_C)}"
        )
    if relative_humidity_pct is not None and relative_humidity_pct < PLAUSIBLE_RH_MIN_PCT:
        env_ok = False
        notes.append(f"relative_humidity_pct {_fmt(relative_humidity_pct)} implausibly low")
    status = QualityStatus.VALID if (moisture_ok and env_ok) else QualityStatus.SUSPECT
    return QualityAssessment(status, notes, moisture_ok, env_ok)


# --------------------------------------------------------------------------------------
# Individual rules
# --------------------------------------------------------------------------------------


def evaluate_moisture(
    criteria: Criteria, moisture_pct: Decimal | None, moisture_plausible: bool = True
) -> RuleResult | None:
    """Grain moisture rule. Returns None when no moisture value is available."""
    if moisture_pct is None:
        return None
    params = {
        "value": _fmt_reading(moisture_pct),
        "limit": _fmt(criteria.max_storage_moisture_pct),
        "min": _fmt(criteria.moisture_valid_min_pct),
        "max": _fmt(criteria.moisture_valid_max_pct),
        "crop": criteria.crop_type,
    }
    if not moisture_plausible or not (
        criteria.moisture_valid_min_pct <= moisture_pct <= criteria.moisture_valid_max_pct
    ):
        return _result(
            "MOISTURE_INVALID",
            EvaluationStatus.MOISTURE_INVALID,
            AlertSeverity.WARNING,
            f"grain_moisture_pct={params['value']} outside [{params['min']}, {params['max']}]",
            params,
        )
    if moisture_pct > criteria.max_storage_moisture_pct:
        return _result(
            "MOISTURE_ABOVE_CRITERION",
            EvaluationStatus.CONTINUE_DRYING,
            AlertSeverity.WARNING,
            f"grain_moisture_pct={params['value']} > criterion {params['limit']}",
            params,
        )
    return _result(
        "MOISTURE_CRITERION_MET",
        EvaluationStatus.MOISTURE_CRITERION_MET,
        AlertSeverity.INFO,
        f"grain_moisture_pct={params['value']} <= criterion {params['limit']}",
        params,
        raises_alert=False,
    )


def mean_of_samples(samples: Sequence[Decimal]) -> Decimal:
    """Average of handheld-meter samples, stored with two decimals (ROUND_HALF_EVEN)."""
    return (sum(samples) / len(samples)).quantize(Decimal("0.01"))


def evaluate_sample_spread(criteria: Criteria, samples: Sequence[Decimal]) -> RuleResult | None:
    """Uneven drying: samples of one assessment differ too much, or the average meets the
    criterion while the wettest sample does not (a wet pocket hidden by the average)."""
    valid = [s for s in samples if s is not None]
    if len(valid) < 2:
        return None
    lo, hi = min(valid), max(valid)
    mean = mean_of_samples(valid)
    spread = hi - lo
    hidden_wet = mean <= criteria.max_storage_moisture_pct < hi
    if spread <= criteria.moisture_sample_spread_pct and not hidden_wet:
        return None
    params = {
        "count": len(valid),
        "min": _fmt_reading(lo),
        "max": _fmt_reading(hi),
        "mean": _fmt_reading(mean),
        "spread": _fmt_reading(spread),
        "limit": _fmt(criteria.max_storage_moisture_pct),
    }
    reason = (
        f"sample spread {params['spread']} > {_fmt_reading(criteria.moisture_sample_spread_pct)}"
        if spread > criteria.moisture_sample_spread_pct
        else f"max sample {params['max']} > criterion {params['limit']} >= mean {params['mean']}"
    )
    return _result(
        "MOISTURE_UNEVEN",
        EvaluationStatus.CONTINUE_DRYING,
        AlertSeverity.WARNING,
        reason,
        params,
    )


def evaluate_environment_quality(notes: Sequence[str]) -> RuleResult | None:
    env_notes = [n for n in notes if not n.startswith("grain_moisture_pct")]
    if not env_notes:
        return None
    detail = "; ".join(env_notes)
    return _result(
        "SENSOR_READING_INVALID",
        EvaluationStatus.SENSOR_INVALID,
        AlertSeverity.WARNING,
        detail,
        {"detail": detail},
    )


def evaluate_temperature(criteria: Criteria, reading: Reading) -> RuleResult | None:
    if (
        criteria.max_storage_temp_c is None
        or reading.temperature_c is None
        or reading.quality_status != QualityStatus.VALID
    ):
        return None
    if reading.temperature_c <= criteria.max_storage_temp_c:
        return None
    params = {"value": _fmt(reading.temperature_c), "limit": _fmt(criteria.max_storage_temp_c)}
    return _result(
        "TEMPERATURE_ABOVE_CRITERION",
        EvaluationStatus.TEMPERATURE_UNFAVORABLE,
        AlertSeverity.WARNING,
        f"temperature_c={params['value']} > criterion {params['limit']}",
        params,
    )


def humidity_exposure_duration(
    readings: Sequence[Reading], threshold_pct: Decimal, max_gap: timedelta = DEFAULT_MAX_GAP
) -> timedelta:
    """Length of the most recent *continuous* run of humidity readings above the threshold.

    Readings without humidity or not VALID are ignored. A gap larger than `max_gap`
    between two consecutive readings ends the run (we do not assume what happened in a gap).
    """
    rh = sorted(
        (
            r
            for r in readings
            if r.relative_humidity_pct is not None and r.quality_status == QualityStatus.VALID
        ),
        key=lambda r: r.measured_at,
    )
    if not rh or rh[-1].relative_humidity_pct <= threshold_pct:  # type: ignore[operator]
        return timedelta(0)
    run_start = rh[-1]
    for prev, cur in zip(reversed(rh[:-1]), reversed(rh[1:]), strict=False):
        if prev.relative_humidity_pct <= threshold_pct:  # type: ignore[operator]
            break
        if cur.measured_at - prev.measured_at > max_gap:
            break
        run_start = prev
    return rh[-1].measured_at - run_start.measured_at


def evaluate_humidity_exposure(
    criteria: Criteria, readings: Sequence[Reading], max_gap: timedelta = DEFAULT_MAX_GAP
) -> RuleResult | None:
    duration = humidity_exposure_duration(readings, criteria.humidity_warning_pct, max_gap)
    required = timedelta(hours=float(criteria.humidity_exposure_hours))
    if duration <= timedelta(0) or duration < required:
        return None
    latest = max(
        (r for r in readings if r.relative_humidity_pct is not None), key=lambda r: r.measured_at
    )
    hours = duration.total_seconds() / 3600
    params = {
        "value": _fmt(latest.relative_humidity_pct),  # type: ignore[arg-type]
        "limit": _fmt(criteria.humidity_warning_pct),
        "hours": _fmt(hours),
    }
    return _result(
        "HUMIDITY_PROLONGED",
        EvaluationStatus.HUMIDITY_UNFAVORABLE,
        AlertSeverity.WARNING,
        f"relative_humidity_pct > {params['limit']} continuously for {params['hours']}h "
        f"(>= {_fmt(criteria.humidity_exposure_hours)}h)",
        params,
    )


def evaluate_staleness(
    criteria: Criteria, last_measured_at: datetime | None, now: datetime
) -> RuleResult | None:
    """Stale data rule. Without any measurement yet there is nothing to be stale."""
    if last_measured_at is None:
        return None
    age_min = int((now - last_measured_at).total_seconds() // 60)
    if age_min < criteria.stale_after_minutes:
        return None
    params = {"minutes": age_min, "limit": criteria.stale_after_minutes}
    return _result(
        "DATA_STALE",
        EvaluationStatus.DATA_STALE,
        AlertSeverity.WARNING,
        f"last measurement {age_min} min ago >= {criteria.stale_after_minutes} min",
        params,
    )


def evaluate_device_offline(
    device_code: str, last_seen_at: datetime | None, now: datetime, offline_minutes: int
) -> RuleResult | None:
    if last_seen_at is None:
        return None
    age_min = int((now - last_seen_at).total_seconds() // 60)
    if age_min < offline_minutes:
        return None
    return _result(
        "DEVICE_OFFLINE",
        EvaluationStatus.DEVICE_OFFLINE,
        AlertSeverity.CRITICAL,
        f"device last seen {age_min} min ago >= {offline_minutes} min",
        {"device": device_code, "minutes": age_min},
    )


# --------------------------------------------------------------------------------------
# Aggregate evaluation
# --------------------------------------------------------------------------------------


def evaluate_new_reading(
    criteria: Criteria,
    reading: Reading,
    recent_readings: Sequence[Reading],
    quality_notes: Sequence[str] = (),
    moisture_plausible: bool = True,
) -> list[RuleResult]:
    """All rules triggered by one newly stored reading (recent_readings includes it)."""
    results: list[RuleResult] = []
    if reading.quality_status != QualityStatus.INVALID:
        moisture = evaluate_moisture(criteria, reading.grain_moisture_pct, moisture_plausible)
        if moisture:
            results.append(moisture)
    env_quality = evaluate_environment_quality(quality_notes)
    if env_quality:
        results.append(env_quality)
    temp = evaluate_temperature(criteria, reading)
    if temp:
        results.append(temp)
    humidity = evaluate_humidity_exposure(criteria, recent_readings)
    if humidity:
        results.append(humidity)
    return results


def overall_batch_status(
    *,
    has_assigned_device: bool,
    device_offline: bool,
    latest_moisture_status: EvaluationStatus | None,
    has_open_warnings: bool,
    data_stale: bool,
) -> BatchMonitoringStatus:
    """Conservative summary for dashboards. Never returns a 'safe' status."""
    if has_assigned_device and device_offline:
        return BatchMonitoringStatus.DEVICE_OFFLINE
    if latest_moisture_status == EvaluationStatus.MOISTURE_INVALID:
        return BatchMonitoringStatus.INSPECTION_REQUIRED
    if latest_moisture_status == EvaluationStatus.CONTINUE_DRYING:
        return BatchMonitoringStatus.CONTINUE_DRYING
    if has_open_warnings:
        return BatchMonitoringStatus.INSPECTION_REQUIRED
    if latest_moisture_status is None or data_stale:
        return BatchMonitoringStatus.MEASUREMENT_UNAVAILABLE
    return BatchMonitoringStatus.PROCEED_WITH_CHECKS
