"""seed maize crop criteria (requires administrator validation)

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-19
"""
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE = (
    "Storage moisture criterion 13.5% (m/m): East African Standard EAS 2:2017 "
    "'Maize grains - Specification' (maximum moisture content), adopted in Tanzania. "
    "Relative humidity 70% for 12 h: KavuSalama project default based on general "
    "post-harvest guidance that storage moulds are favoured above roughly 70% equilibrium "
    "relative humidity. Plausible meter range 6-35%: typical range of portable grain "
    "moisture meters. ALL values must be reviewed with local extension officers / TBS "
    "before operational use; is_validated stays false until an administrator confirms."
)


def upgrade() -> None:
    crop_criteria = sa.table(
        "crop_criteria",
        sa.column("id", sa.Uuid()),
        sa.column("crop_type", sa.String()),
        sa.column("max_storage_moisture_pct", sa.Numeric()),
        sa.column("moisture_valid_min_pct", sa.Numeric()),
        sa.column("moisture_valid_max_pct", sa.Numeric()),
        sa.column("humidity_warning_pct", sa.Numeric()),
        sa.column("humidity_exposure_hours", sa.Numeric()),
        sa.column("max_storage_temp_c", sa.Numeric()),
        sa.column("stale_after_minutes", sa.Integer()),
        sa.column("source_reference", sa.Text()),
        sa.column("is_validated", sa.Boolean()),
        sa.column("version", sa.Integer()),
        sa.column("display_name_sw", sa.String()),
        sa.column("display_name_en", sa.String()),
    )
    op.bulk_insert(
        crop_criteria,
        [
            {
                "id": uuid.UUID("6b1f3c2e-9a51-4d0e-8f43-6d6e2b7c0a01"),
                "crop_type": "MAIZE",
                "max_storage_moisture_pct": 13.5,
                "moisture_valid_min_pct": 6.0,
                "moisture_valid_max_pct": 35.0,
                "humidity_warning_pct": 70.0,
                "humidity_exposure_hours": 12.0,
                "max_storage_temp_c": None,
                "stale_after_minutes": 180,
                "source_reference": SOURCE,
                "is_validated": False,
                "version": 1,
                "display_name_sw": "Mahindi",
                "display_name_en": "Maize",
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM crop_criteria WHERE crop_type = 'MAIZE'")
