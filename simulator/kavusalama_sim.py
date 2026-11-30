#!/usr/bin/env python3
"""KavuSalama IoT device simulator (development and demonstrations only).

Sends realistic but SIMULATED telemetry through the same authenticated device API real
ESP32 devices use (`POST /api/v1/telemetry/measurements` with `X-Device-Key`). Every payload
carries `"simulated": true`, and simulator devices are registered with `is_simulator=true`,
so the backend stores and displays the data as simulated.

Usage:
    python kavusalama_sim.py --config .sim-devices.json --backfill-hours 36
    python kavusalama_sim.py --config .sim-devices.json --live --interval 10
    python kavusalama_sim.py --device SIM-001 --scenario wet-harvest --once

Scenarios
    drying          grain moisture falls from ~20% towards ~12.5% over ~2 days
    humid-storage   stored grain ~13%, store humidity stays above 70% (humidity warning)
    wet-harvest     freshly harvested grain at ~22% (continue-drying warning)
    sensor-fault    mostly normal, with occasional implausible values
    stable          dry grain in a well-ventilated store

No third-party dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

DEFAULT_SCENARIOS = {"SIM-001": "drying", "SIM-002": "humid-storage", "SIM-003": "wet-harvest"}
SCENARIOS = ("drying", "humid-storage", "wet-harvest", "sensor-fault", "stable")


@dataclass
class Sample:
    measured_at: datetime
    temperature_c: float | None
    relative_humidity_pct: float | None
    grain_moisture_pct: float | None
    battery_pct: int


def _diurnal(t: datetime, mean: float, amplitude: float, peak_hour: float = 14.0) -> float:
    """Daily cycle in East Africa time (UTC+3)."""
    local_hour = (t.hour + 3 + t.minute / 60) % 24
    return mean + amplitude * math.cos((local_hour - peak_hour) / 24 * 2 * math.pi)


class Scenario:
    def __init__(self, name: str, device_id: str, start: datetime, seed: int) -> None:
        if name not in SCENARIOS:
            raise ValueError(f"Unknown scenario {name}")
        self.name, self.device_id, self.start = name, device_id, start
        self.rng = random.Random(f"{device_id}-{name}-{seed}")

    def sample(self, t: datetime, include_moisture: bool) -> Sample:
        r = self.rng
        hours = max((t - self.start).total_seconds() / 3600, 0)
        temp = _diurnal(t, 27.0, 4.5) + r.gauss(0, 0.4)
        rh = _diurnal(t, 62.0, -12.0) + r.gauss(0, 1.5)  # humidity peaks at night
        moisture = None
        if self.name == "drying":
            moisture = 12.4 + 7.8 * math.exp(-hours / 18) + r.gauss(0, 0.25)
        elif self.name == "wet-harvest":
            moisture = 22.0 - 0.04 * hours + r.gauss(0, 0.3)
            rh += 6
        elif self.name == "humid-storage":
            moisture = 13.1 + 0.01 * hours + r.gauss(0, 0.15)
            rh = 79.0 + 3.0 * math.sin(hours / 5) + r.gauss(0, 1.0)
            temp -= 2
        elif self.name == "stable":
            moisture = 12.6 + r.gauss(0, 0.15)
            rh = min(rh, 66.0)
        elif self.name == "sensor-fault":
            moisture = 13.8 + r.gauss(0, 0.3)
            if r.random() < 0.15:
                moisture = r.choice([2.1, 48.5])  # implausible for a grain meter
            if r.random() < 0.1:
                temp = 71.3  # implausible store temperature
        battery = max(5, int(100 - hours * 0.35))
        return Sample(
            measured_at=t,
            temperature_c=round(temp, 1),
            relative_humidity_pct=round(min(max(rh, 5.0), 99.0), 1),
            grain_moisture_pct=round(moisture, 1) if (include_moisture and moisture) else None,
            battery_pct=battery,
        )


def payload(device_id: str, scenario: str, s: Sample) -> dict:
    body = {
        "event_id": f"{device_id}-{scenario}-{s.measured_at:%Y%m%dT%H%M%S}",
        "device_id": device_id,
        "measured_at": s.measured_at.isoformat().replace("+00:00", "Z"),
        "temperature_c": s.temperature_c,
        "relative_humidity_pct": s.relative_humidity_pct,
        "battery_pct": s.battery_pct,
        "firmware_version": "sim-1.0",
        "simulated": True,
    }
    if s.grain_moisture_pct is not None:
        body["grain_moisture_pct"] = s.grain_moisture_pct
        body["moisture_source"] = "simulated"
    return body


def post(api: str, key: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{api.rstrip('/')}/api/v1/telemetry/measurements",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "X-Device-Key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - configured URL
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except json.JSONDecodeError:
            return exc.code, {}


def describe(status: int, result: dict) -> str:
    if status in (200, 201):
        rules = ",".join(e["rule_code"] for e in result.get("evaluations", [])) or "-"
        return f"{result.get('status')} quality={result.get('quality_status')} rules={rules}"
    err = result.get("error", {})
    return f"HTTP {status} {err.get('code', '')} {err.get('message', '')}"


def run(args) -> int:
    devices: list[dict] = []
    api = args.api
    if args.config:
        cfg = json.loads(Path(args.config).read_text())
        api = args.api or cfg.get("api_base_url")
        devices = cfg["devices"]
    if args.device:
        if args.key:
            devices = [{"device_id": args.device, "api_key": args.key}]
        else:
            devices = [d for d in devices if d["device_id"] == args.device]
    if not devices or not api:
        print(
            "No devices configured. Run `python -m app.cli seed-demo --write-sim-config ...`"
            " in services/api, or pass --device/--key/--api.",
            file=sys.stderr,
        )
        return 2

    now = datetime.now(UTC).replace(microsecond=0)
    sims = []
    for d in devices:
        scenario = args.scenario or DEFAULT_SCENARIOS.get(d["device_id"], "drying")
        # The scenario timeline is anchored independently of the backfill window, so a later
        # --live/--once run continues the same curve instead of restarting it at "now".
        start = now - timedelta(hours=max(args.scenario_age_hours, args.backfill_hours))
        sims.append((d, Scenario(scenario, d["device_id"], start, args.seed)))
        print(f"[{d['device_id']}] scenario={scenario} (SIMULATED DATA)")

    def send(d: dict, sc: Scenario, t: datetime, step: int) -> None:
        sample = sc.sample(t, include_moisture=step % args.moisture_every == 0)
        status, result = post(api, d["api_key"], payload(d["device_id"], sc.name, sample))
        if args.verbose or status not in (200, 201) or result.get("evaluations"):
            print(f"[{d['device_id']}] {t:%Y-%m-%d %H:%M} {describe(status, result)}")

    if args.backfill_hours > 0:
        step_td = timedelta(minutes=args.backfill_step_minutes)
        for d, sc in sims:
            t, step = now - timedelta(hours=args.backfill_hours), 0
            while t <= now:
                send(d, sc, t, step)
                t += step_td
                step += 1
        print("Backfill complete.")
    if args.once and not args.live:
        for d, sc in sims:
            send(d, sc, datetime.now(UTC).replace(microsecond=0), 0)
    if args.live:
        step = 0
        print(f"Live mode: sending every {args.interval}s. Ctrl+C to stop.")
        try:
            while True:
                t = datetime.now(UTC).replace(microsecond=0)
                for d, sc in sims:
                    send(d, sc, t, step)
                step += 1
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("Stopped.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--config", help="JSON written by `app.cli seed-demo --write-sim-config`")
    p.add_argument("--api", help="API base URL, e.g. http://localhost:8000")
    p.add_argument("--device", help="Only simulate this device code")
    p.add_argument("--key", help="Device API key (with --device, instead of --config)")
    p.add_argument("--scenario", choices=SCENARIOS, help="Override the scenario for all devices")
    p.add_argument(
        "--backfill-hours",
        type=float,
        default=0,
        help="Send historical readings for the last N hours first",
    )
    p.add_argument("--backfill-step-minutes", type=int, default=30)
    p.add_argument(
        "--scenario-age-hours",
        type=float,
        default=48,
        help="How long ago each scenario began (keeps separate runs on one continuous curve)",
    )
    p.add_argument(
        "--moisture-every",
        type=int,
        default=4,
        help="Include a grain moisture sample every N readings (periodic sampling)",
    )
    p.add_argument("--live", action="store_true", help="Keep sending in real time")
    p.add_argument("--once", action="store_true", help="Send a single current reading")
    p.add_argument("--interval", type=float, default=15, help="Seconds between live readings")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    if not (args.backfill_hours or args.live or args.once):
        args.once = True
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
