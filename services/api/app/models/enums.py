from enum import StrEnum


class Role(StrEnum):
    FARMER = "FARMER"
    OFFICER = "OFFICER"
    ADMIN = "ADMIN"


class Language(StrEnum):
    SW = "sw"
    EN = "en"


class CropType(StrEnum):
    MAIZE = "MAIZE"
    # Schema is crop-agnostic; additional crops are added here + a crop_criteria row.


class BatchStatus(StrEnum):
    REGISTERED = "REGISTERED"
    DRYING = "DRYING"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    STORED = "STORED"
    CLOSED = "CLOSED"


class QuantityUnit(StrEnum):
    KG = "KG"
    BAGS_100KG = "BAGS_100KG"


class MeasurementSource(StrEnum):
    """Where a measurement record came from."""

    DEVICE = "DEVICE"  # real IoT device, direct authenticated ingestion
    IOTDA = "IOTDA"  # real IoT device via Huawei IoTDA data forwarding
    MANUAL = "MANUAL"  # entered by a person in the web app
    SIMULATOR = "SIMULATOR"  # local development simulator


class MoistureMethod(StrEnum):
    """How the grain moisture value (if any) was obtained."""

    CALIBRATED_METER = "calibrated_meter"  # periodic sample with a calibrated meter
    DEVICE_PROBE = "device_probe"  # in-bin probe on the IoT device (needs calibration)
    MANUAL_ENTRY = "manual_entry"  # typed by a person
    SIMULATED = "simulated"


class QualityStatus(StrEnum):
    VALID = "VALID"
    SUSPECT = "SUSPECT"  # stored, but outside the plausible range for the crop/sensor
    INVALID = "INVALID"  # stored for traceability, excluded from evaluations


class AlertSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertStatus(StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class AlertActionType(StrEnum):
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    CORRECTIVE_ACTION = "CORRECTIVE_ACTION"
    NOTE = "NOTE"
    REOPENED = "REOPENED"
