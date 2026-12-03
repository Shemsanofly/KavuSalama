/** Types mirroring the FastAPI schemas (services/api/app/schemas). Decimals are strings
 * from Pydantic models and numbers from aggregate endpoints; use `num()` to read them. */

export type Decimal = string | number;
export type Role = "FARMER" | "OFFICER" | "ADMIN";
export type Lang = "sw" | "en";
export type BatchStatus = "REGISTERED" | "DRYING" | "READY_FOR_REVIEW" | "STORED" | "CLOSED";
export type MonitoringStatus =
  | "DEVICE_OFFLINE"
  | "INSPECTION_REQUIRED"
  | "CONTINUE_DRYING"
  | "MEASUREMENT_UNAVAILABLE"
  | "PROCEED_WITH_CHECKS";
export type ConnectionStatus = "ONLINE" | "OFFLINE" | "NEVER_CONNECTED" | "INACTIVE" | "NONE";
export type MeasurementSource = "DEVICE" | "IOTDA" | "MANUAL" | "SIMULATOR";
export type MoistureMethod = "calibrated_meter" | "device_probe" | "manual_entry" | "simulated";
export type QualityStatus = "VALID" | "SUSPECT" | "INVALID";
export type Severity = "INFO" | "WARNING" | "CRITICAL";
export type AlertStatus = "OPEN" | "ACKNOWLEDGED" | "RESOLVED";
export type Bilingual = { sw: string; en: string };

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  role: Role;
  preferred_language: Lang;
  notification_preferences: Record<string, boolean>;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
  farmer_profile: {
    region: string | null;
    district: string | null;
    village: string | null;
    farm_size_acres: Decimal | null;
  } | null;
}

export interface DeviceBrief {
  id: string;
  device_code: string;
  name: string;
  is_simulator: boolean;
  last_seen_at: string | null;
  connection_status: ConnectionStatus;
}

export interface LatestReadings {
  grain_moisture_pct: Decimal | null;
  grain_moisture_measured_at: string | null;
  grain_moisture_source: MeasurementSource | null;
  grain_moisture_method: MoistureMethod | null;
  grain_moisture_is_simulated: boolean;
  temperature_c: Decimal | null;
  relative_humidity_pct: Decimal | null;
  environment_measured_at: string | null;
  environment_is_simulated: boolean;
  last_received_at: string | null;
}

export interface Batch {
  id: string;
  batch_code: string;
  owner_id: string;
  owner_name: string | null;
  crop_type: "MAIZE";
  harvest_date: string;
  quantity_value: Decimal | null;
  quantity_unit: "KG" | "BAGS_100KG";
  storage_location: string;
  status: BatchStatus;
  status_changed_at: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
  device: DeviceBrief | null;
  monitoring_status: MonitoringStatus | null;
  open_alert_count: number;
  latest: LatestReadings | null;
}

export interface RuleEvaluation {
  status: string;
  severity: Severity;
  triggering_condition: string;
  title: Bilingual;
  explanation: Bilingual;
  recommended_action: Bilingual;
  rule_version: string;
}

export interface BatchDetail extends Batch {
  moisture_evaluation: RuleEvaluation | null;
  criteria_max_moisture_pct: Decimal | null;
  criteria_validated: boolean | null;
  shared_with: { officer_id: string; officer_name: string; shared_at: string }[];
  allowed_transitions: BatchStatus[];
  can_edit: boolean;
}

export interface BatchInsights {
  provider: "local" | "huawei_modelarts" | "local_fallback";
  model_version: string;
  criterion_pct: number;
  equilibrium: {
    available: boolean;
    emc_pct: number | null;
    temperature_c: number | null;
    relative_humidity_pct: number | null;
    window_hours: number | null;
    relation: "rewetting" | "drying" | "near_criterion" | null;
    reason: string | null;
  };
  drying_forecast: {
    status: "forecast" | "already_met" | "not_reachable" | "insufficient_data";
    hours_to_criterion: number | null;
    eta: string | null;
    confidence: "high" | "medium" | "low" | null;
    points: number;
    r2: number | null;
    rate_per_hour: number | null;
    latest_moisture_pct: number | null;
    reason: string | null;
  };
  generated_at: string;
  disclaimer: Bilingual;
}

export interface Measurement {
  id: string;
  event_id: string;
  device_id: string | null;
  batch_id: string;
  grain_moisture_pct: Decimal | null;
  temperature_c: Decimal | null;
  relative_humidity_pct: Decimal | null;
  source: MeasurementSource;
  moisture_method: MoistureMethod | null;
  quality_status: QualityStatus;
  quality_notes: string[] | null;
  measured_at: string;
  received_at: string;
  is_simulated: boolean;
  battery_pct: number | null;
  note: string | null;
}

export interface IngestResult {
  status: "stored" | "duplicate";
  measurement_id: string;
  batch_id: string;
  quality_status: QualityStatus;
  is_simulated: boolean;
  evaluations: (RuleEvaluation & { rule_code: string; raises_alert: boolean })[];
  alerts_raised: string[];
  assessment: { count: number; mean: Decimal; min: Decimal; max: Decimal; spread: Decimal } | null;
}

export interface Alert {
  id: string;
  rule_code: string;
  rule_version: string;
  severity: Severity;
  status: AlertStatus;
  batch_id: string | null;
  batch_code: string | null;
  device_id: string | null;
  device_code: string | null;
  triggering_measurement_id: string | null;
  triggering_condition: string;
  title: Bilingual;
  explanation: Bilingual;
  recommended_action: Bilingual;
  is_simulated: boolean;
  occurrence_count: number;
  first_triggered_at: string;
  last_triggered_at: string;
  condition_cleared_at: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface AlertAction {
  id: string;
  action_type: "ACKNOWLEDGED" | "RESOLVED" | "CORRECTIVE_ACTION" | "NOTE" | "REOPENED";
  note: string | null;
  user_id: string | null;
  user_name: string | null;
  created_at: string;
  /** When the person acted on their phone, if recorded offline and synced later. */
  client_recorded_at: string | null;
}

export interface NotificationChannels {
  in_app: { available: boolean };
  sms: { available: boolean; provider: "disabled" | "console" | "huawei" | "africastalking"; min_severity: Severity };
  sms_commands?: { available: boolean; number: string | null };
  email: { available: boolean };
}

export interface AlertNotification {
  channel: string;
  status: "PENDING" | "SENT" | "FAILED" | "SKIPPED";
  provider: string | null;
  recipient_masked: string | null;
  error: string | null;
  created_at: string;
  sent_at: string | null;
}

export interface AlertDetail extends Alert {
  actions: AlertAction[];
  notifications: AlertNotification[];
  triggering_measurement: Measurement | null;
}

export interface Device {
  id: string;
  device_code: string;
  name: string;
  iotda_device_id: string | null;
  firmware_version: string | null;
  is_simulator: boolean;
  is_active: boolean;
  supports_battery: boolean;
  api_key_prefix: string | null;
  credentials_rotated_at: string | null;
  owner_id: string | null;
  owner_name: string | null;
  last_seen_at: string | null;
  last_battery_pct: number | null;
  last_rssi_dbm: number | null;
  connection_status: ConnectionStatus;
  assigned_batch_id: string | null;
  assigned_batch_code: string | null;
  notes: string | null;
  created_at: string;
}

export interface DeviceIndicator {
  device_code: string;
  batch_id: string | null;
  batch_code: string | null;
  indicator: "green" | "yellow" | "red" | "off";
  buzzer: boolean;
  monitoring_status: MonitoringStatus | null;
  open_alerts: number;
  unacknowledged_alerts: number;
  display_lines: string[];
  language: Lang;
  latest_moisture_pct: number | null;
  poll_interval_s: number;
  server_time: string;
  /** Limits the device keeps to warn by itself when it has no internet. */
  local_rules: {
    humidity_warning_pct: number;
    humidity_exposure_hours: number;
    max_storage_temp_c: number | null;
    gap_break_minutes: number;
    criteria_version: number;
  } | null;
}

export interface DeviceCredentials {
  device: Device;
  api_key: string;
  note: string;
}

export interface Inspection {
  id: string;
  batch_id: string;
  author_id: string | null;
  author_name: string | null;
  notes: string;
  recommendation: string | null;
  observed_moisture_pct: Decimal | null;
  created_at: string;
}

export interface CropCriteria {
  id: string;
  crop_type: string;
  display_name_sw: string;
  display_name_en: string;
  max_storage_moisture_pct: Decimal;
  moisture_valid_min_pct: Decimal;
  moisture_valid_max_pct: Decimal;
  humidity_warning_pct: Decimal;
  humidity_exposure_hours: Decimal;
  max_storage_temp_c: Decimal | null;
  stale_after_minutes: number;
  moisture_sample_spread_pct: Decimal;
  source_reference: string;
  notes: string | null;
  is_validated: boolean;
  version: number;
  updated_at: string;
}

export interface AuditLog {
  id: string;
  actor_id: string | null;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export interface Dashboard {
  generated_at: string;
  batches: {
    total: number;
    registered: number;
    drying: number;
    ready_for_review: number;
    stored: number;
    closed: number;
  };
  alerts: { active: number; critical: number; warning: number; info: number };
  devices: { total: number; online: number; offline: number; never_connected: number };
  monitoring_status: Partial<Record<MonitoringStatus, number>>;
  active_batches: Batch[];
  moisture_trend: {
    batch_id: string;
    batch_code: string;
    measured_at: string;
    grain_moisture_pct: Decimal;
    is_simulated: boolean;
    source: MeasurementSource;
  }[];
  recent_activity: (
    | {
        type: "measurement";
        at: string;
        batch_id: string;
        batch_code: string;
        source: MeasurementSource;
        is_simulated: boolean;
        grain_moisture_pct: Decimal | null;
        temperature_c: Decimal | null;
        relative_humidity_pct: Decimal | null;
      }
    | {
        type: "alert";
        at: string;
        alert_id: string;
        batch_id: string | null;
        rule_code: string;
        severity: Severity;
        status: AlertStatus;
        title: Bilingual;
        is_simulated: boolean;
      }
  )[];
}

interface Stats {
  count: number;
  min: Decimal;
  max: Decimal;
  mean: Decimal;
}

export interface BatchReport {
  batch: {
    id: string;
    batch_code: string;
    crop_type: string;
    harvest_date: string;
    storage_location: string;
    status: BatchStatus;
    quantity_value: Decimal | null;
    quantity_unit: string;
    owner_name: string | null;
  };
  period: { from: string; to: string };
  criteria: {
    max_storage_moisture_pct: Decimal;
    humidity_warning_pct: Decimal;
    humidity_exposure_hours: Decimal;
    source_reference: string;
    is_validated: boolean;
  };
  summary: {
    measurement_count: number;
    excluded_quality_count: number;
    simulated_count: number;
    manual_count: number;
    grain_moisture: Stats | null;
    latest_grain_moisture_pct: Decimal | null;
    temperature_c: Stats | null;
    relative_humidity_pct: Stats | null;
    alert_count: number;
  };
  measurements: Measurement[];
  alerts: Alert[];
  inspections: {
    id: string;
    created_at: string;
    author_name: string | null;
    notes: string;
    recommendation: string | null;
    observed_moisture_pct: Decimal | null;
  }[];
  disclaimer: Bilingual;
}
