"""Unit tests for the deterministic rules engine (no database)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.models.enums import AlertSeverity, QualityStatus
from app.rules import engine
from app.rules.engine import BatchMonitoringStatus, EvaluationStatus, Reading

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
CRIT = engine.Criteria(
    crop_type="MAIZE",
    max_storage_moisture_pct=D("13.5"),
    moisture_valid_min_pct=D("6"),
    moisture_valid_max_pct=D("35"),
    humidity_warning_pct=D("70"),
    humidity_exposure_hours=D("12"),
    stale_after_minutes=180,
)

# Affirmative safety claims that must never appear (negated statements are fine).
FORBIDDEN_CLAIMS = (
    "aflatoxin-free",
    "aflatoxin free",
    "safe to store",
    "safe for storage",
    "guarantee",
    "ni salama kuhifadhi",
    "haina hatari",
)


def _no_safety_claims(result):
    for part in (result.title, result.explanation, result.recommended_action):
        for text in part.values():
            low = text.lower()
            for claim in FORBIDDEN_CLAIMS:
                assert claim not in low, text


class TestMoisture:
    def test_above_criterion_recommends_drying(self):
        r = engine.evaluate_moisture(CRIT, D("16.2"))
        assert r.rule_code == "MOISTURE_ABOVE_CRITERION"
        assert r.status == EvaluationStatus.CONTINUE_DRYING
        assert r.severity == AlertSeverity.WARNING
        assert r.raises_alert
        assert "16.2" in r.explanation["en"] and "13.5" in r.explanation["en"]
        assert "Continue drying" in r.recommended_action["en"]
        assert "Endelea kukausha" in r.recommended_action["sw"]
        assert r.rule_version == engine.RULE_VERSION

    def test_exactly_at_criterion_is_met(self):
        r = engine.evaluate_moisture(CRIT, D("13.5"))
        assert r.status == EvaluationStatus.MOISTURE_CRITERION_MET

    def test_met_does_not_claim_safety(self):
        r = engine.evaluate_moisture(CRIT, D("12.8"))
        assert r.status == EvaluationStatus.MOISTURE_CRITERION_MET
        assert not r.raises_alert
        assert r.severity == AlertSeverity.INFO
        assert "does not confirm" in r.explanation["en"]
        assert "aflatoxin" in r.explanation["en"]
        assert "other storage requirements" in r.recommended_action["en"]
        _no_safety_claims(r)

    @pytest.mark.parametrize("value", ["2.0", "40.0", "5.99", "35.01"])
    def test_implausible_requests_remeasurement(self, value):
        r = engine.evaluate_moisture(CRIT, D(value))
        assert r.status == EvaluationStatus.MOISTURE_INVALID
        assert "Remeasure" in r.recommended_action["en"]
        assert "Pima unyevu" in r.recommended_action["sw"]

    def test_flagged_implausible_by_quality(self):
        r = engine.evaluate_moisture(CRIT, D("14"), moisture_plausible=False)
        assert r.status == EvaluationStatus.MOISTURE_INVALID

    def test_missing_moisture_yields_nothing(self):
        assert engine.evaluate_moisture(CRIT, None) is None


class TestQuality:
    def test_valid(self):
        q = engine.assess_quality(CRIT, D("14"), D("28"), D("65"))
        assert q.status == QualityStatus.VALID and q.notes == []

    def test_suspect_temperature(self):
        q = engine.assess_quality(CRIT, None, D("70"), D("50"))
        assert q.status == QualityStatus.SUSPECT
        assert not q.environment_plausible
        r = engine.evaluate_environment_quality(q.notes)
        assert r.rule_code == "SENSOR_READING_INVALID"

    def test_suspect_humidity_zero(self):
        q = engine.assess_quality(CRIT, None, D("25"), D("0"))
        assert q.status == QualityStatus.SUSPECT

    def test_moisture_only_issue_is_not_sensor_issue(self):
        q = engine.assess_quality(CRIT, D("50"), D("25"), D("60"))
        assert q.status == QualityStatus.SUSPECT
        assert engine.evaluate_environment_quality(q.notes) is None


def _rh_series(values_hours: list[tuple[float, str]]):
    return [
        Reading(measured_at=NOW - timedelta(hours=h), relative_humidity_pct=D(v))
        for h, v in values_hours
    ]


class TestHumidityExposure:
    def test_prolonged_exposure_triggers(self):
        readings = _rh_series([(h, "78") for h in range(13, -1, -1)])
        r = engine.evaluate_humidity_exposure(CRIT, readings)
        assert r is not None and r.rule_code == "HUMIDITY_PROLONGED"
        assert r.params["hours"] == "13.0"

    def test_short_exposure_does_not_trigger(self):
        readings = _rh_series([(h, "78") for h in range(6, -1, -1)])
        assert engine.evaluate_humidity_exposure(CRIT, readings) is None

    def test_dip_below_threshold_resets_run(self):
        series = (
            [(h, "80") for h in range(20, 5, -1)]
            + [(5, "65")]
            + [(h, "80") for h in range(4, -1, -1)]
        )
        readings = _rh_series(series)
        assert engine.humidity_exposure_duration(readings, D("70")) == timedelta(hours=4)
        assert engine.evaluate_humidity_exposure(CRIT, readings) is None

    def test_data_gap_breaks_continuity(self):
        readings = _rh_series(
            [(h, "80") for h in (14, 13, 12, 11)] + [(h, "80") for h in (3, 2, 1, 0)]
        )
        assert engine.humidity_exposure_duration(readings, D("70")) == timedelta(hours=3)

    def test_latest_below_threshold(self):
        readings = _rh_series([(h, "80") for h in range(20, 0, -1)] + [(0, "60")])
        assert engine.humidity_exposure_duration(readings, D("70")) == timedelta(0)

    def test_suspect_readings_ignored(self):
        readings = [
            Reading(
                measured_at=NOW - timedelta(hours=h),
                relative_humidity_pct=D("90"),
                quality_status=QualityStatus.SUSPECT,
            )
            for h in range(20, -1, -1)
        ]
        assert engine.evaluate_humidity_exposure(CRIT, readings) is None


class TestTemporal:
    def test_stale(self):
        r = engine.evaluate_staleness(CRIT, NOW - timedelta(minutes=200), NOW)
        assert r.rule_code == "DATA_STALE" and r.params["minutes"] == 200

    def test_not_stale(self):
        assert engine.evaluate_staleness(CRIT, NOW - timedelta(minutes=30), NOW) is None

    def test_never_measured_is_not_stale(self):
        assert engine.evaluate_staleness(CRIT, None, NOW) is None

    def test_device_offline(self):
        r = engine.evaluate_device_offline("KS-001", NOW - timedelta(minutes=45), NOW, 30)
        assert r.rule_code == "DEVICE_OFFLINE" and r.severity == AlertSeverity.CRITICAL
        assert "KS-001" in r.explanation["sw"]

    def test_device_online(self):
        assert engine.evaluate_device_offline("KS-001", NOW - timedelta(minutes=5), NOW, 30) is None


class TestTemperature:
    def test_disabled_without_criterion(self):
        assert engine.evaluate_temperature(CRIT, Reading(NOW, temperature_c=D("45"))) is None

    def test_triggers_when_configured(self):
        crit = engine.Criteria(**{**CRIT.__dict__, "max_storage_temp_c": D("35")})
        r = engine.evaluate_temperature(crit, Reading(NOW, temperature_c=D("38")))
        assert r.rule_code == "TEMPERATURE_ABOVE_CRITERION"


class TestOverallStatus:
    def _s(self, **kw):
        base = dict(
            has_assigned_device=True,
            device_offline=False,
            latest_moisture_status=None,
            has_open_warnings=False,
            data_stale=False,
        )
        return engine.overall_batch_status(**{**base, **kw})

    def test_offline_takes_priority(self):
        assert (
            self._s(
                device_offline=True, latest_moisture_status=EvaluationStatus.MOISTURE_CRITERION_MET
            )
            == BatchMonitoringStatus.DEVICE_OFFLINE
        )

    def test_unavailable_without_moisture(self):
        assert self._s() == BatchMonitoringStatus.MEASUREMENT_UNAVAILABLE

    def test_drying(self):
        assert (
            self._s(latest_moisture_status=EvaluationStatus.CONTINUE_DRYING)
            == BatchMonitoringStatus.CONTINUE_DRYING
        )

    def test_met_but_warnings_needs_inspection(self):
        assert (
            self._s(
                latest_moisture_status=EvaluationStatus.MOISTURE_CRITERION_MET,
                has_open_warnings=True,
            )
            == BatchMonitoringStatus.INSPECTION_REQUIRED
        )

    def test_met_and_clean_proceeds_with_checks_only(self):
        s = self._s(latest_moisture_status=EvaluationStatus.MOISTURE_CRITERION_MET)
        assert s == BatchMonitoringStatus.PROCEED_WITH_CHECKS
        assert "SAFE" not in s.value

    def test_stale_moisture_is_unavailable(self):
        assert (
            self._s(latest_moisture_status=EvaluationStatus.MOISTURE_CRITERION_MET, data_stale=True)
            == BatchMonitoringStatus.MEASUREMENT_UNAVAILABLE
        )


def test_full_evaluation_of_new_reading():
    reading = Reading(
        NOW, grain_moisture_pct=D("16.2"), temperature_c=D("30.4"), relative_humidity_pct=D("76")
    )
    results = engine.evaluate_new_reading(CRIT, reading, [reading])
    assert [r.rule_code for r in results] == ["MOISTURE_ABOVE_CRITERION"]
    as_dict = results[0].to_dict()
    for key in (
        "status",
        "severity",
        "triggering_condition",
        "explanation",
        "recommended_action",
        "rule_version",
    ):
        assert key in as_dict


class TestSampleSpread:
    def test_even_samples_pass(self):
        assert engine.evaluate_sample_spread(CRIT, [D("12.8"), D("13.1"), D("13.0")]) is None

    def test_large_spread_flags_uneven_drying(self):
        r = engine.evaluate_sample_spread(CRIT, [D("12.5"), D("13.0"), D("15.2")])
        assert r.rule_code == "MOISTURE_UNEVEN" and r.raises_alert
        assert r.params["spread"] == "2.7" and r.params["max"] == "15.2"
        assert "Turn and mix" in r.recommended_action["en"]
        assert "Geuza na changanya" in r.recommended_action["sw"]

    def test_wet_pocket_hidden_by_average(self):
        # mean 13.27 meets the criterion, the wettest sample (14.2) does not; spread 1.4 < 2.0
        r = engine.evaluate_sample_spread(CRIT, [D("12.8"), D("12.8"), D("14.2")])
        assert r is not None and "max sample" in r.triggering_condition

    def test_single_sample_is_not_assessed(self):
        assert engine.evaluate_sample_spread(CRIT, [D("16")]) is None
