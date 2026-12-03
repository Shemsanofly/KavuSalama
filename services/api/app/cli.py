"""Operational CLI.

    python -m app.cli create-admin --email admin@example.org --name "Admin"   (prompts password)
    python -m app.cli seed-demo --write-sim-config ../../simulator/.sim-devices.json
    python -m app.cli run-monitor

`seed-demo` creates clearly fictional demonstration accounts, simulator devices and batches.
It refuses to run when KS_APP_ENV=production.
"""

import argparse
import getpass
import json
import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import generate_device_key, hash_password
from app.db.session import SessionLocal
from app.jobs.monitor import run_once
from app.models import BatchShare, Device, DeviceAssignment, FarmerProfile, GrainBatch, User
from app.models.enums import BatchStatus, CropType, Language, QuantityUnit, Role
from app.schemas.auth import validate_password_strength
from app.services import audit
from app.services.batches import generate_batch_code


def _get_or_create_user(db, *, email, phone, name, role, password, region=None) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user:
        return user
    user = User(
        email=email,
        phone=phone,
        full_name=name,
        role=role,
        password_hash=hash_password(password),
        preferred_language=Language.SW,
    )
    if role == Role.FARMER:
        user.farmer_profile = FarmerProfile(
            region=region, district="Demo District", village="Demo Village"
        )
    db.add(user)
    db.flush()
    return user


def create_admin(args) -> int:
    password = os.environ.get("KS_BOOTSTRAP_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    validate_password_strength(password)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == args.email.lower())):
            print("User already exists", file=sys.stderr)
            return 1
        user = User(
            email=args.email.lower(),
            full_name=args.name,
            role=Role.ADMIN,
            password_hash=hash_password(password),
            preferred_language=Language.EN,
        )
        db.add(user)
        db.flush()
        audit.record(db, action="admin.bootstrap", entity_type="user", entity_id=user.id)
        db.commit()
        print(f"Administrator created: {user.email}")
    return 0


def seed_demo(args) -> int:
    if get_settings().is_production:
        print("Refusing to seed demo data in production", file=sys.stderr)
        return 1
    password = os.environ.get("KS_DEMO_PASSWORD") or ("Demo-" + secrets.token_urlsafe(9) + "1")
    validate_password_strength(password)
    now = datetime.now(UTC)
    with SessionLocal() as db:
        admin = _get_or_create_user(
            db,
            email="demo-admin@example.com",
            phone=None,
            name="Demo Administrator",
            role=Role.ADMIN,
            password=password,
        )
        farmer = _get_or_create_user(
            db,
            email="demo-farmer@example.com",
            phone="+255700000001",
            name="Asha Demo (fictional)",
            role=Role.FARMER,
            password=password,
            region="Iringa",
        )
        officer = _get_or_create_user(
            db,
            email="demo-officer@example.com",
            phone="+255700000002",
            name="Neema Demo (fictional)",
            role=Role.OFFICER,
            password=password,
        )
        farmer2 = _get_or_create_user(
            db,
            email="demo-farmer2@example.com",
            phone="+255700000003",
            name="Baraka Demo (fictional)",
            role=Role.FARMER,
            password=password,
            region="Mbeya",
        )

        sim_config = {"api_base_url": args.api_url, "devices": []}
        specs = [
            (
                "SIM-001",
                "Simulator – drying floor",
                farmer,
                "Uwanja wa kukaushia (demo)",
                BatchStatus.DRYING,
                21,
            ),
            (
                "SIM-002",
                "Simulator – store room",
                farmer,
                "Ghala la nyumbani (demo)",
                BatchStatus.STORED,
                60,
            ),
            (
                "SIM-003",
                "Simulator – second farm",
                farmer2,
                "Ghala la kijiji (demo)",
                BatchStatus.DRYING,
                14,
            ),
        ]
        for code, name, owner, location, status, age_days in specs:
            device = db.scalar(select(Device).where(Device.device_code == code))
            key, key_hash, prefix = generate_device_key()
            if not device:
                device = Device(
                    device_code=code,
                    name=name,
                    is_simulator=True,
                    owner_id=owner.id,
                    firmware_version="sim-1.0",
                )
                db.add(device)
            device.api_key_hash, device.api_key_prefix = key_hash, prefix
            device.credentials_rotated_at = now
            db.flush()
            assignment = db.scalar(
                select(DeviceAssignment).where(
                    DeviceAssignment.device_id == device.id,
                    DeviceAssignment.unassigned_at.is_(None),
                )
            )
            if not assignment:
                batch = GrainBatch(
                    batch_code=generate_batch_code(db, "MAIZE"),
                    owner_id=owner.id,
                    crop_type=CropType.MAIZE,
                    harvest_date=(now - timedelta(days=age_days)).date(),
                    quantity_value=12,
                    quantity_unit=QuantityUnit.BAGS_100KG,
                    storage_location=location,
                    status=status,
                    notes="Demonstration batch with SIMULATED data.",
                )
                db.add(batch)
                db.flush()
                db.add(
                    DeviceAssignment(
                        device_id=device.id,
                        batch_id=batch.id,
                        assigned_by_id=admin.id,
                        assigned_at=now - timedelta(days=age_days),
                    )
                )
                if owner.id == farmer.id and status == BatchStatus.DRYING:
                    db.add(
                        BatchShare(batch_id=batch.id, officer_id=officer.id, shared_by_id=farmer.id)
                    )
            sim_config["devices"].append({"device_id": code, "api_key": key})
        db.commit()

    print("Demo data ready (all accounts and data are fictional).")
    print(
        "  demo-admin@example.com / demo-farmer@example.com /"
        " demo-officer@example.com / demo-farmer2@example.com"
    )
    if os.environ.get("KS_DEMO_PASSWORD"):
        print("  password: value of KS_DEMO_PASSWORD")
    else:
        print(f"  password (generated): {password}")
    if args.write_sim_config:
        path = Path(args.write_sim_config)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sim_config, indent=2))
        os.chmod(path, 0o600)
        print(f"  simulator device keys written to {path}")
    return 0


def export_training_data(args) -> int:
    """Export per-batch drying series (anonymised) for MindSpore calibration on ModelArts.

    Simulated data is excluded unless --include-simulated is given (for pipeline testing only:
    a model must never be trained on simulator output and presented as validated).
    """
    import hashlib
    from collections import defaultdict

    from app.models import Measurement
    from app.models.enums import QualityStatus

    out = Path(args.out)
    rows = 0
    with SessionLocal() as db, out.open("w") as fh:
        series = defaultdict(list)
        q = select(Measurement).where(Measurement.quality_status == QualityStatus.VALID)
        if not args.include_simulated:
            q = q.where(Measurement.is_simulated.is_(False))
        for m in db.scalars(q.order_by(Measurement.measured_at)):
            series[m.batch_id].append(m)
        for batch_id, items in series.items():
            moisture = [m for m in items if m.grain_moisture_pct is not None]
            env = [
                m
                for m in items
                if m.temperature_c is not None and m.relative_humidity_pct is not None
            ]
            if len(moisture) < 3 or not env:
                continue
            t0 = moisture[0].measured_at
            record = {
                "batch": hashlib.sha256(str(batch_id).encode()).hexdigest()[:16],
                "points": [
                    [
                        round((m.measured_at - t0).total_seconds() / 3600, 3),
                        float(m.grain_moisture_pct),
                    ]
                    for m in moisture
                ],
                "mean_temperature_c": round(sum(float(m.temperature_c) for m in env) / len(env), 2),
                "mean_relative_humidity_pct": round(
                    sum(float(m.relative_humidity_pct) for m in env) / len(env), 2
                ),
                "simulated": any(m.is_simulated for m in items),
            }
            fh.write(json.dumps(record) + "\n")
            rows += 1
    print(f"exported {rows} batch series to {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="kavusalama")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-admin")
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="Administrator")
    p = sub.add_parser("seed-demo")
    p.add_argument("--write-sim-config", default=None)
    p.add_argument("--api-url", default="http://localhost:8000")
    sub.add_parser("run-monitor")
    p = sub.add_parser("export-training-data")
    p.add_argument("--out", default="drying_series.jsonl")
    p.add_argument("--include-simulated", action="store_true")
    args = parser.parse_args()
    if args.cmd == "create-admin":
        return create_admin(args)
    if args.cmd == "seed-demo":
        return seed_demo(args)
    if args.cmd == "export-training-data":
        return export_training_data(args)
    if args.cmd == "run-monitor":
        print(run_once())
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
