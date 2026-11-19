from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.models import Alert, GrainBatch, Measurement
from app.models.enums import AlertSeverity, AlertStatus, BatchStatus
from app.repositories.access import visible_alerts, visible_batches, visible_devices
from app.services import batches as batch_service

router = APIRouter(tags=["dashboard"])

TREND_DAYS = 14
TREND_BATCHES = 5


@router.get("/dashboard")
def dashboard(user: CurrentUser, db: DbSession):
    now = datetime.now(UTC)
    batch_q = visible_batches(user).subquery()
    counts = dict(
        db.execute(select(batch_q.c.status, func.count()).group_by(batch_q.c.status)).all()
    )
    total = sum(counts.values())

    alert_q = visible_alerts(user).where(Alert.status != AlertStatus.RESOLVED).subquery()
    alert_counts = dict(
        db.execute(select(alert_q.c.severity, func.count()).group_by(alert_q.c.severity)).all()
    )
    devices = db.scalars(visible_devices(user)).all()
    device_status = {}
    for d in devices:
        s = batch_service.device_connection_status(d, now)
        device_status[s] = device_status.get(s, 0) + 1

    active_batches = db.scalars(
        visible_batches(user)
        .where(GrainBatch.status != BatchStatus.CLOSED)
        .order_by(GrainBatch.updated_at.desc())
        .limit(12)
    ).all()
    summaries = batch_service.build_summaries(db, active_batches)
    status_breakdown: dict[str, int] = {}
    for s in summaries:
        if s.monitoring_status:
            status_breakdown[s.monitoring_status] = status_breakdown.get(s.monitoring_status, 0) + 1

    trend_ids = [b.id for b in active_batches[:TREND_BATCHES]]
    trend_rows = (
        db.execute(
            select(
                Measurement.batch_id,
                Measurement.measured_at,
                Measurement.grain_moisture_pct,
                Measurement.is_simulated,
                Measurement.source,
            )
            .where(
                Measurement.batch_id.in_(trend_ids),
                Measurement.grain_moisture_pct.is_not(None),
                Measurement.measured_at >= now - timedelta(days=TREND_DAYS),
                Measurement.quality_status == "VALID",
            )
            .order_by(Measurement.measured_at)
        ).all()
        if trend_ids
        else []
    )
    codes = {b.id: b.batch_code for b in active_batches}

    recent_measurements = db.execute(
        select(Measurement, GrainBatch.batch_code)
        .join(GrainBatch, GrainBatch.id == Measurement.batch_id)
        .where(Measurement.batch_id.in_(select(batch_q.c.id)))
        .order_by(Measurement.received_at.desc())
        .limit(8)
    ).all()
    recent_alerts = db.scalars(
        visible_alerts(user).order_by(Alert.last_triggered_at.desc()).limit(8)
    ).all()
    activity = [
        {
            "type": "measurement",
            "at": m.received_at,
            "batch_id": m.batch_id,
            "batch_code": code,
            "source": m.source,
            "is_simulated": m.is_simulated,
            "grain_moisture_pct": m.grain_moisture_pct,
            "temperature_c": m.temperature_c,
            "relative_humidity_pct": m.relative_humidity_pct,
        }
        for m, code in recent_measurements
    ] + [
        {
            "type": "alert",
            "at": a.last_triggered_at,
            "alert_id": a.id,
            "batch_id": a.batch_id,
            "rule_code": a.rule_code,
            "severity": a.severity,
            "status": a.status,
            "title": a.title,
            "is_simulated": a.is_simulated,
        }
        for a in recent_alerts
    ]
    activity.sort(key=lambda x: x["at"], reverse=True)

    return {
        "generated_at": now,
        "batches": {
            "total": total,
            "registered": counts.get(BatchStatus.REGISTERED, 0),
            "drying": counts.get(BatchStatus.DRYING, 0),
            "ready_for_review": counts.get(BatchStatus.READY_FOR_REVIEW, 0),
            "stored": counts.get(BatchStatus.STORED, 0),
            "closed": counts.get(BatchStatus.CLOSED, 0),
        },
        "alerts": {
            "active": sum(alert_counts.values()),
            "critical": alert_counts.get(AlertSeverity.CRITICAL, 0),
            "warning": alert_counts.get(AlertSeverity.WARNING, 0),
            "info": alert_counts.get(AlertSeverity.INFO, 0),
        },
        "devices": {
            "total": len(devices),
            "online": device_status.get("ONLINE", 0),
            "offline": device_status.get("OFFLINE", 0),
            "never_connected": device_status.get("NEVER_CONNECTED", 0),
        },
        "monitoring_status": status_breakdown,
        "active_batches": [s.model_dump(mode="json") for s in summaries],
        "moisture_trend": [
            {
                "batch_id": str(r.batch_id),
                "batch_code": codes.get(r.batch_id),
                "measured_at": r.measured_at,
                "grain_moisture_pct": r.grain_moisture_pct,
                "is_simulated": r.is_simulated,
                "source": r.source,
            }
            for r in trend_rows
        ],
        "recent_activity": activity[:12],
    }
