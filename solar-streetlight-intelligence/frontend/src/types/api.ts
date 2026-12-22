// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any;
export type DataSource = "live_esp32" | "virtual_twin" | "csv_import" | "sample_fixture";
export const DATA_SOURCES: { value: DataSource; label: string }[] = [
  { value: "virtual_twin", label: "Virtual Twin" },
  { value: "live_esp32", label: "Live ESP32" },
  { value: "csv_import", label: "CSV import" },
  { value: "sample_fixture", label: "Sample fixture" },
];
export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface Health { status: string; version: string }
export interface SystemStatus {
  version: string; database_ok: boolean; wal_mode: boolean; foreign_keys: boolean; table_count: number; host: string; port: number;
}
export interface Capability { name: string; available: boolean; detail: string; optional: boolean }
export interface Capabilities { capabilities: Capability[] }

export interface Device {
  id: number; uid: string; display_name: string; zone_name: string; panel_rated_w: number; battery_chemistry: string;
  status: string; shadow_version: number; latitude: number | null; longitude: number | null;
}
export interface LatestReading {
  recorded_at: string; solar_w: number | null; battery_v: number | null; led_w: number | null; quality_flag: string;
}
export interface PoleSummary {
  uid: string; name: string; zone: string; latitude: number | null; longitude: number | null; map_x: number | null; map_y: number | null;
  health: "ok" | "warning" | "critical" | "stale" | "no_data"; connection: "online" | "stale" | "no_data";
  open_incidents: number; top_severity: Severity | null; priority: number | null; maintenance_until: string | null;
  latest: LatestReading | null; energy: { date: string; generated_wh: number | null; consumed_wh: number | null; coverage_pct: number | null } | null;
  data_source: DataSource;
}
export interface FleetSummary {
  data_source: DataSource; poles: PoleSummary[]; pole_count: number; connectivity_pct: number | null;
  total_generated_wh: number; total_consumed_wh: number; open_critical_incidents: number; energy_note: string;
}
export interface Reading {
  uid: string; recorded_at: string; sequence_no: number; solar_w: number | null; battery_v: number | null; led_w: number | null;
  led_pwm_pct: number | null; led_state: boolean | null; temp_c: number | null; quality_flag: string; data_source: DataSource;
  verification_status: string;
}
export interface Shadow { version: number; desired: Json; reported: Json; reported_version: number | null; delta: Json; in_sync: boolean }
export interface DeviceStatus { uid: string; connection_state: string; last_seen_at: string | null; packets_received: number; packets_duplicate: number; packets_dropped: number }
export interface SimStatus {
  running: boolean; speed: number; ticks: number; data_source: string; sim_time: string | null;
  injected_faults: { uid: string; fault_type: string; severity: number }[]; note: string; last_error?: string | null; error_count?: number;
}
export interface Energy {
  uid: string; date: string; data_source: DataSource; verification_status: string; calculation_version: string;
  generated_wh: number | null; consumed_wh: number | null; net_balance_wh: number | null; expected_wh_clear_sky_estimate: number | null;
  performance_ratio: number | null; charge_hours: number | null; runtime_hours: number | null; peak_solar_w: number | null;
  data_coverage_pct: number | null; evidence: Json; limitations: string[];
}
export interface PeerResult { uid: string; normalized_yield_wh_per_w: number | null; peer_median: number | null; residual_pct: number | null; status: string; peers_used: number; limitations: string[] }
export interface Plan {
  uid: string; slots: { start_h: number; end_h: number; pwm_pct: number }[]; estimated_energy_wh: number; unoptimized_energy_wh: number;
  energy_budget_wh: number; estimated_autonomy_hours: number | null; blackout_risk: string; estimated_saving_wh: number; confidence: string;
  assumptions: string[]; current_schedule: Json; current_energy_wh: number; improvement_wh: number; assumption_note: string;
  inputs: { battery_nominal_wh: number; assumed_soc_pct: number; usable_wh: number };
}
export interface Incident {
  id: number; uid: string; zone: string; root_cause_type: string; probable: boolean; severity: Severity; status: string; summary: string;
  correlated_fault_count: number; verification_status: string; data_source: DataSource; opened_at: string; priority: number | null;
  evidence?: Json; priority_breakdown?: Json; linked_faults?: { id: number; fault_type: string; severity: string; rule: string; condition: string; detected_at: string; cleared: boolean; ruled_out: string[] }[];
  work_order_ids?: number[];
}
export interface DslError { message: string; line: number; column: number; length: number }
export interface RuleValidation { valid: boolean; errors: DslError[]; ast_summary: Json }
export interface Rule { id: number; name: string; source: string; fault_type: string; severity: string; persistence_sec: number; enabled: boolean; version: number; updated_at: string | null }
export interface RuleHistory { at: string; action: string; version: number | null; source: string | null; previous: Json }
export interface BacktestResult {
  evaluated_samples: number; unknown_samples: number; triggered_periods: { start: number; end: number | null }[]; trigger_count: number;
  false_trigger_count: number | null; missed_expected_count: number | null; explanation: string; dry_run: boolean; incidents_created: number;
}
export interface WorkOrder {
  id: number; incident_id: number | null; uid: string; title: string; status: "open" | "assigned" | "in_progress" | "verified_closed";
  assigned_to: string | null; priority: number | null; checklist: string[]; notes: { at: string; by: string; text: string }[];
  parts_used: { name: string; quantity: number }[]; technician_outcome: string | null; resolution_notes: string | null;
  estimated_wh_recovered: number | null; created_at: string | null; started_at: string | null; closed_at: string | null;
}
export interface QueueItem { incident_id: number; uid: string; zone: string; root_cause_type: string; severity: Severity; verification_status: string; priority: { score: number; breakdown: Record<string, number>; notes: string[] } }
export interface Kpis {
  availability: number | null; mttr_hours: number | null; mtbf_hours: number | null; false_alert_rate: number | null;
  confirmed_failures: number; estimated_wh_recoverable: number | null; confirmed_fault_recurrence: number; reasons: Record<string, string>; definitions: Record<string, string>;
}
export interface MlModel { id: number; name: string; algorithm: string; samples: number; features: string[]; metrics: Json; dataset_origin: string; data_source: string; experimental: boolean; trained_at: string }
export interface Trend { kind: string; n_observations: number; coverage_pct: number; slope_per_day: number | null; slope_ci_80: number[] | null; days_to_threshold: number | null; status: string; limitations: string[] }
export interface Degradation { uid: string; data_source: string; trends: Record<string, Trend>; note?: string }
export interface Firmware { id: number; filename: string; sha256: string; format: string | null; architecture: string | null; version: string | null; size: number; created_at: string }
export interface Backup { path: string; verified: boolean; integrity_check: string; size_bytes: number; sha256: string; table_counts: Record<string, number> }

export interface WeatherZone {
  zone: string; latitude: number; longitude: number; hours_cached: number; first_hour_utc: string | null; last_hour_utc: string | null;
  last_success: string | null; cache_age_s: number | null; stale: boolean; last_status: string; last_error: { category: string; message: string } | null;
}
export interface WeatherStatus { enabled: boolean; ttl_sec: number; zones: WeatherZone[]; attribution: string; note: string }
export interface WeatherSyncResult { zone: string; status: string; message?: string; hours_stored?: number; error?: { category: string; message: string }; cache_age_s?: number | null }
