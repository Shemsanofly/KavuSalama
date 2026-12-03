"""KavuSalama insights model: equilibrium moisture and drying-time estimate for maize.

Self-contained (standard library only) so the exact same code runs inside the API and in the
Huawei ModelArts deployment package (ml/modelarts). Results are ESTIMATES that support the
farmer's decisions; they never change batch status or alerts, which stay with the
deterministic rules engine, and they say nothing about aflatoxins or grain safety.

1. Equilibrium moisture content (EMC), modified Henderson equation (ASABE Standard D245,
   "Moisture relationships of plant-based agricultural products"), shelled corn constants:
       1 - RH = exp(-A * (T + C) * M^N),  M = moisture % dry basis, T in deg C
       A = 8.6541e-5, N = 1.8634, C = 49.81
   Converted to wet basis (what grain moisture meters report): wb = db / (100 + db) * 100.

2. Drying forecast: thin-layer exponential model fitted to the batch's own readings,
       M(t) = Me + (M0 - Me) * exp(-k t)
   with Me = EMC of the measured storage air; k is estimated by least squares on
   ln(M - Me) versus time. Time to the storage criterion:
       t* = ln((M_last - Me) / (criterion - Me)) / k
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

MODEL_VERSION = "kavusalama-insights-1.0"

# ASABE D245 modified Henderson constants for shelled (yellow dent) corn.
HENDERSON_A = 8.6541e-5
HENDERSON_N = 1.8634
HENDERSON_C = 49.81

MIN_POINTS = 3
MIN_SPAN_HOURS = 4.0
LOOKBACK_DAYS = 7
MAX_FORECAST_HOURS = 24 * 14


def emc_wet_basis(temperature_c: float, relative_humidity_pct: float) -> float | None:
    """Equilibrium moisture (% wet basis) of maize in air at the given temperature and RH."""
    rh = relative_humidity_pct / 100.0
    if not (0.05 <= rh <= 0.98) or not (-5.0 <= temperature_c <= 60.0):
        return None  # outside the range where the model is meaningful
    db = (-math.log(1.0 - rh) / (HENDERSON_A * (temperature_c + HENDERSON_C))) ** (
        1.0 / HENDERSON_N
    )
    return db / (100.0 + db) * 100.0


@dataclass
class Equilibrium:
    available: bool
    emc_pct: float | None = None
    temperature_c: float | None = None
    relative_humidity_pct: float | None = None
    window_hours: float | None = None
    relation: str | None = None  # "rewetting" | "drying" | "near_criterion"
    reason: str | None = None


@dataclass
class DryingForecast:
    status: str  # "forecast" | "already_met" | "not_reachable" | "insufficient_data"
    hours_to_criterion: float | None = None
    eta: str | None = None
    confidence: str | None = None  # "high" | "medium" | "low"
    points: int = 0
    r2: float | None = None
    rate_per_hour: float | None = None
    latest_moisture_pct: float | None = None
    reason: str | None = None


def equilibrium(
    env: list[tuple[datetime, float, float]], criterion: float, window_hours: float = 24.0
) -> Equilibrium:
    """EMC from the mean temperature/RH of the most recent `window_hours` of readings."""
    if not env:
        return Equilibrium(False, reason="no_environment_data")
    latest = max(t for t, _, _ in env)
    recent = [(t, temp, rh) for t, temp, rh in env if t >= latest - timedelta(hours=window_hours)]
    temp = sum(r[1] for r in recent) / len(recent)
    rh = sum(r[2] for r in recent) / len(recent)
    emc = emc_wet_basis(temp, rh)
    if emc is None:
        return Equilibrium(False, reason="outside_model_range")
    relation = (
        "rewetting"
        if emc > criterion + 0.25
        else "drying"
        if emc < criterion - 0.25
        else "near_criterion"
    )
    span = (latest - min(r[0] for r in recent)).total_seconds() / 3600
    return Equilibrium(True, round(emc, 1), round(temp, 1), round(rh, 1), round(span, 1), relation)


def forecast(
    moisture: list[tuple[datetime, float]], criterion: float, me: float | None, now: datetime
) -> DryingForecast:
    """Estimate hours until the latest drying run reaches the criterion."""
    pts = sorted(p for p in moisture if p[0] >= now - timedelta(days=LOOKBACK_DAYS))
    if not pts:
        return DryingForecast("insufficient_data", reason="no_moisture_readings")
    latest_t, latest_m = pts[-1]
    if latest_m <= criterion:
        return DryingForecast("already_met", points=len(pts), latest_moisture_pct=latest_m)
    # Use the current drying run only: drop points before the last re-wetting (an increase).
    start = 0
    for i in range(1, len(pts)):
        if pts[i][1] > pts[i - 1][1] + 0.5:
            start = i
    run = pts[start:]
    span_h = (run[-1][0] - run[0][0]).total_seconds() / 3600 if len(run) > 1 else 0.0
    if len(run) < MIN_POINTS or span_h < MIN_SPAN_HOURS:
        return DryingForecast(
            "insufficient_data",
            points=len(run),
            latest_moisture_pct=latest_m,
            reason="need_more_readings",
        )
    if me is None:
        me = min(m for _, m in run) - 2.0  # conservative floor when no air data exists
    me = min(me, min(m for _, m in run) - 0.1)
    if me >= criterion:
        return DryingForecast(
            "not_reachable", points=len(run), latest_moisture_pct=latest_m, reason="air_too_humid"
        )
    xs = [(t - run[0][0]).total_seconds() / 3600 for t, _ in run]
    ys = [math.log(m - me) for _, m in run]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    if sxx == 0:
        return DryingForecast(
            "insufficient_data", points=n, latest_moisture_pct=latest_m, reason="need_more_readings"
        )
    slope = sxy / sxx
    k = -slope
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys, strict=True))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    if k <= 0:
        return DryingForecast(
            "not_reachable",
            points=n,
            latest_moisture_pct=latest_m,
            r2=round(r2, 2),
            reason="not_drying",
        )
    hours = math.log((latest_m - me) / (criterion - me)) / k
    hours_from_now = hours - (now - latest_t).total_seconds() / 3600
    if hours > MAX_FORECAST_HOURS:
        return DryingForecast(
            "not_reachable",
            points=n,
            latest_moisture_pct=latest_m,
            r2=round(r2, 2),
            rate_per_hour=round(k, 4),
            reason="too_slow",
        )
    confidence = "high" if (r2 >= 0.9 and n >= 5) else "medium" if r2 >= 0.75 else "low"
    remaining = max(hours_from_now, 0.0)
    return DryingForecast(
        "forecast",
        hours_to_criterion=round(remaining * 2) / 2,
        eta=(now + timedelta(hours=remaining)).isoformat(),
        confidence=confidence,
        points=n,
        r2=round(r2, 2),
        rate_per_hour=round(k, 4),
        latest_moisture_pct=latest_m,
    )


def run(payload: dict) -> dict:
    """JSON-in / JSON-out contract shared by the API and the ModelArts service.

    payload = {
      "now": ISO time, "criterion_pct": 13.5,
      "moisture": [[ISO time, pct], ...],
      "environment": [[ISO time, temperature_c, relative_humidity_pct], ...]
    }
    """
    now = datetime.fromisoformat(payload["now"])
    criterion = float(payload["criterion_pct"])
    moisture = [(datetime.fromisoformat(t), float(m)) for t, m in payload.get("moisture", [])]
    env = [
        (datetime.fromisoformat(t), float(tc), float(rh))
        for t, tc, rh in payload.get("environment", [])
    ]
    eq = equilibrium(env, criterion)
    fc = forecast(moisture, criterion, eq.emc_pct if eq.available else None, now)
    return {
        "model_version": MODEL_VERSION,
        "equilibrium": asdict(eq),
        "drying_forecast": asdict(fc),
    }
