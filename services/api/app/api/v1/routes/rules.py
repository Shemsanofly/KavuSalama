from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models import CropCriteria
from app.rules.offline_pack import criteria_entry, static_pack
from app.services.criteria import to_engine

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("/offline-pack")
def offline_pack(user: CurrentUser, db: DbSession) -> dict:
    """Moisture rule texts and criteria for provisional advice on the phone while offline.
    The server re-evaluates every synced reading; the phone's result is labelled provisional."""
    rows = db.scalars(select(CropCriteria).order_by(CropCriteria.crop_type)).all()
    return {
        **static_pack(),
        "criteria": [criteria_entry(to_engine(r), is_validated=r.is_validated) for r in rows],
    }
