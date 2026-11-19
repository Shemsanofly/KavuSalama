"""Huawei Cloud IoTDA data-forwarding adapter (HTTP/HTTPS push).

Implements the documented format for forwarded "device property reported" events
(resource = "device.property", event = "report"):

    {
      "resource": "device.property",
      "event": "report",
      "event_time": "20261119T073000Z",
      "notify_data": {
        "header": {"device_id": "...", "product_id": "...", "node_id": "...", ...},
        "body": {"services": [
          {"service_id": "GrainMonitor", "properties": {...}, "event_time": "20261119T073000Z"}
        ]}
      }
    }

and the documented token signature for forwarding targets: IoTDA sends headers
`timestamp`, `nonce` and `signature`, where
`signature = sha256_hex("".join(sorted([token, timestamp, nonce])))`.

This module is transport-only: it authenticates and normalises messages into
`telemetry.Observation` objects. Business rules live in `app.services.telemetry`.

STATUS: implemented against the public documentation; NOT yet verified against a live
IoTDA instance (requires Huawei Cloud credentials). See docs/huawei-cloud.md.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from app.core.security import constant_time_equals, iotda_signature
from app.models.enums import MoistureMethod
from app.services.telemetry import Observation

EVENT_TIME_FORMATS = ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%S.%fZ")


class IoTDAAuthError(Exception):
    pass


class IoTDAPayloadError(Exception):
    pass


@dataclass
class ParsedMessage:
    iotda_device_id: str
    observations: list[Observation]


def verify_signature(
    token: str, headers: dict[str, str], max_age_seconds: int, now_ms: int | None = None
) -> None:
    lower = {k.lower(): v for k, v in headers.items()}
    timestamp, nonce, signature = lower.get("timestamp"), lower.get("nonce"), lower.get("signature")
    if not token:
        raise IoTDAAuthError("IoTDA push token is not configured")
    if not (timestamp and nonce and signature):
        raise IoTDAAuthError("Missing timestamp/nonce/signature headers")
    if not timestamp.isdigit():
        raise IoTDAAuthError("Invalid timestamp header")
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    if abs(now_ms - int(timestamp)) > max_age_seconds * 1000:
        raise IoTDAAuthError("Signature timestamp outside the allowed window")
    expected = iotda_signature(token, timestamp, nonce)
    if not constant_time_equals(expected, signature.lower()):
        raise IoTDAAuthError("Invalid signature")


def parse_event_time(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in EVENT_TIME_FORMATS:
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation as exc:
        raise IoTDAPayloadError(f"Non-numeric property value: {value!r}") from exc
    if not d.is_finite():
        raise IoTDAPayloadError("Non-finite property value")
    return d.quantize(Decimal("0.01"))


def _int(value) -> int | None:
    d = _decimal(value)
    return int(d) if d is not None else None


def parse_property_report(body: dict, service_id: str) -> ParsedMessage:
    if body.get("resource") != "device.property" or body.get("event") != "report":
        raise IoTDAPayloadError("Unsupported resource/event (expected device.property/report)")
    notify = body.get("notify_data") or {}
    header = notify.get("header") or {}
    device_id = header.get("device_id")
    if not device_id or not isinstance(device_id, str):
        raise IoTDAPayloadError("notify_data.header.device_id missing")
    services = (notify.get("body") or {}).get("services") or []
    top_time = parse_event_time(body.get("event_time"))
    observations: list[Observation] = []
    for svc in services:
        if svc.get("service_id") != service_id:
            continue  # other services (e.g. diagnostics) are ignored
        props = svc.get("properties") or {}
        measured_at = parse_event_time(svc.get("event_time")) or top_time
        if measured_at is None:
            raise IoTDAPayloadError("event_time missing or malformed")
        method = props.get("moisture_source")
        try:
            moisture_method = MoistureMethod(method) if method else None
        except ValueError as exc:
            raise IoTDAPayloadError(f"Unknown moisture_source {method!r}") from exc
        event_id = props.get("event_id") or (f"iotda-{device_id}-{measured_at:%Y%m%dT%H%M%S}")
        observations.append(
            Observation(
                event_id=str(event_id)[:100],
                measured_at=measured_at,
                grain_moisture_pct=_decimal(props.get("grain_moisture_pct")),
                temperature_c=_decimal(props.get("temperature_c")),
                relative_humidity_pct=_decimal(props.get("relative_humidity_pct")),
                moisture_method=moisture_method,
                battery_pct=_int(props.get("battery_pct")),
                rssi_dbm=_int(props.get("rssi_dbm")),
                firmware_version=(
                    str(props["firmware_version"])[:40] if props.get("firmware_version") else None
                ),
                raw={"iotda": {"header": header, "service": svc}},
            )
        )
    if not observations:
        raise IoTDAPayloadError(f"No '{service_id}' service in message")
    return ParsedMessage(iotda_device_id=device_id, observations=observations)
