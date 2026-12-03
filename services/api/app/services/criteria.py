from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import CropCriteria
from app.rules.engine import Criteria


def get_criteria_row(db: Session, crop_type: str) -> CropCriteria:
    row = db.scalar(select(CropCriteria).where(CropCriteria.crop_type == crop_type))
    if not row:
        raise AppError(
            409,
            "criteria_missing",
            f"No crop criteria configured for {crop_type}. An administrator must configure it.",
        )
    return row


def to_engine(row: CropCriteria) -> Criteria:
    return Criteria(
        crop_type=str(row.crop_type),
        max_storage_moisture_pct=row.max_storage_moisture_pct,
        moisture_valid_min_pct=row.moisture_valid_min_pct,
        moisture_valid_max_pct=row.moisture_valid_max_pct,
        humidity_warning_pct=row.humidity_warning_pct,
        humidity_exposure_hours=row.humidity_exposure_hours,
        stale_after_minutes=row.stale_after_minutes,
        max_storage_temp_c=row.max_storage_temp_c,
        moisture_sample_spread_pct=row.moisture_sample_spread_pct,
        version=row.version,
    )


def get_engine_criteria(db: Session, crop_type: str) -> Criteria:
    return to_engine(get_criteria_row(db, crop_type))
