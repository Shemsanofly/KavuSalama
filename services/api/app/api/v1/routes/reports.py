import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import bad_request
from app.models import Alert, Inspection, Measurement
from app.models.enums import MeasurementSource, QualityStatus
from app.repositories.access import get_visible_batch
from app.schemas.measurement import MeasurementOut
from app.schemas.other import AlertOut
from app.services.criteria import get_criteria_row

router = APIRouter(prefix="/reports", tags=["reports"])

DISCLAIMER = {
    "en": "KavuSalama reports measured values and configured criteria only. It does not "
    "measure aflatoxins and does not certify that grain is safe.",
    "sw": "KavuSalama inaripoti vipimo na vigezo vilivyowekwa tu. Haipimi sumukuvu "
    "(aflatoksini) na haithibitishi kuwa nafaka ni salama.",
}
MAX_RANGE_DAYS = 366


def _period(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    end = end or datetime.now(UTC)
    start = start or end - timedelta(days=30)
    if start >= end:
        raise bad_request("invalid_range", "'from' must be before 'to'")
    if end - start > timedelta(days=MAX_RANGE_DAYS):
        raise bad_request("range_too_large", f"Maximum report range is {MAX_RANGE_DAYS} days")
    return start, end


def _stats(values: list[Decimal]) -> dict | None:
    if not values:
        return None
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": (sum(values) / len(values)).quantize(Decimal("0.01")),
    }


def _load(db, user, batch_id, start, end):
    batch = get_visible_batch(db, user, batch_id)
    measurements = db.scalars(
        select(Measurement)
        .where(
            Measurement.batch_id == batch.id,
            Measurement.measured_at >= start,
            Measurement.measured_at <= end,
        )
        .order_by(Measurement.measured_at)
    ).all()
    return batch, measurements


@router.get("/batches/{batch_id}")
def batch_report(
    batch_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
):
    start, end = _period(start, end)
    batch, measurements = _load(db, user, batch_id, start, end)
    valid = [m for m in measurements if m.quality_status == QualityStatus.VALID]
    criteria = get_criteria_row(db, str(batch.crop_type))
    alerts = db.scalars(
        select(Alert)
        .where(
            Alert.batch_id == batch.id,
            Alert.first_triggered_at <= end,
            Alert.last_triggered_at >= start,
        )
        .order_by(Alert.first_triggered_at)
    ).all()
    inspections = db.scalars(
        select(Inspection)
        .where(
            Inspection.batch_id == batch.id,
            Inspection.created_at >= start,
            Inspection.created_at <= end,
        )
        .order_by(Inspection.created_at)
    ).all()
    moisture = [m.grain_moisture_pct for m in valid if m.grain_moisture_pct is not None]
    return {
        "batch": {
            "id": batch.id,
            "batch_code": batch.batch_code,
            "crop_type": batch.crop_type,
            "harvest_date": batch.harvest_date,
            "storage_location": batch.storage_location,
            "status": batch.status,
            "quantity_value": batch.quantity_value,
            "quantity_unit": batch.quantity_unit,
            "owner_name": batch.owner.full_name if batch.owner else None,
        },
        "period": {"from": start, "to": end},
        "criteria": {
            "max_storage_moisture_pct": criteria.max_storage_moisture_pct,
            "humidity_warning_pct": criteria.humidity_warning_pct,
            "humidity_exposure_hours": criteria.humidity_exposure_hours,
            "source_reference": criteria.source_reference,
            "is_validated": criteria.is_validated,
        },
        "summary": {
            "measurement_count": len(measurements),
            "excluded_quality_count": len(measurements) - len(valid),
            "simulated_count": sum(1 for m in measurements if m.is_simulated),
            "manual_count": sum(1 for m in measurements if m.source == MeasurementSource.MANUAL),
            "grain_moisture": _stats(moisture),
            "latest_grain_moisture_pct": moisture[-1] if moisture else None,
            "temperature_c": _stats(
                [m.temperature_c for m in valid if m.temperature_c is not None]
            ),
            "relative_humidity_pct": _stats(
                [m.relative_humidity_pct for m in valid if m.relative_humidity_pct is not None]
            ),
            "alert_count": len(alerts),
        },
        "measurements": [MeasurementOut.model_validate(m) for m in measurements],
        "alerts": [AlertOut.model_validate(a) for a in alerts],
        "inspections": [
            {
                "id": i.id,
                "created_at": i.created_at,
                "author_name": i.author.full_name if i.author else None,
                "notes": i.notes,
                "recommendation": i.recommendation,
                "observed_moisture_pct": i.observed_moisture_pct,
            }
            for i in inspections
        ],
        "disclaimer": DISCLAIMER,
    }


def _safe_cell(value) -> str:
    """Prevent CSV/spreadsheet formula injection for free-text cells."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@router.get("/batches/{batch_id}/export")
def export_batch_csv(
    batch_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    lang: Annotated[str, Query(pattern="^(sw|en)$")] = "sw",
):
    start, end = _period(start, end)
    batch, measurements = _load(db, user, batch_id, start, end)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["# KavuSalama", batch.batch_code, str(batch.crop_type)])
    writer.writerow(["# period_utc", start.isoformat(), end.isoformat()])
    writer.writerow(["# note", DISCLAIMER[lang]])
    writer.writerow(
        [
            "measured_at_utc",
            "received_at_utc",
            "source",
            "moisture_method",
            "is_simulated",
            "quality_status",
            "grain_moisture_pct",
            "temperature_c",
            "relative_humidity_pct",
            "battery_pct",
            "event_id",
            "note",
        ]
    )
    for m in measurements:
        writer.writerow(
            [
                m.measured_at.astimezone(UTC).isoformat(),
                m.received_at.astimezone(UTC).isoformat(),
                m.source.value,
                m.moisture_method.value if m.moisture_method else "",
                "yes" if m.is_simulated else "no",
                m.quality_status.value,
                m.grain_moisture_pct if m.grain_moisture_pct is not None else "",
                m.temperature_c if m.temperature_c is not None else "",
                m.relative_humidity_pct if m.relative_humidity_pct is not None else "",
                m.battery_pct if m.battery_pct is not None else "",
                _safe_cell(m.event_id),
                _safe_cell(m.note),
            ]
        )
    filename = f"kavusalama-{batch.batch_code}-{start:%Y%m%d}-{end:%Y%m%d}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
