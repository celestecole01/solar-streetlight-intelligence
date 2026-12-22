import type {
  BacktestResult, Backup, Capabilities, Degradation, Device, DeviceStatus, Energy, FleetSummary, Firmware, Health, Incident, Json, Kpis,
  MlModel, PeerResult, WeatherStatus, WeatherSyncResult, Plan, QueueItem, Reading, Rule, RuleHistory, RuleValidation, Shadow, SimStatus, SystemStatus, WorkOrder,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(describeDetail(detail) || `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export function describeDetail(d: unknown): string {
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => (typeof x === "object" && x && "msg" in x ? String((x as { msg: unknown }).msg) : JSON.stringify(x))).join("; ");
  if (d && typeof d === "object") {
    const o = d as Record<string, unknown>;
    if (typeof o.message === "string") return o.message;
    if (Array.isArray(o.errors)) return (o.errors as { message?: string }[]).map((e) => e.message ?? JSON.stringify(e)).join("; ");
    return JSON.stringify(d);
  }
  return "";
}

export function errorMessage(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

const BASE = "/api/v1";
type Params = Record<string, string | number | boolean | undefined | null>;

function qs(p?: Params): string {
  if (!p) return "";
  const u = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") u.set(k, String(v)); });
  const s = u.toString();
  return s ? `?${s}` : "";
}

function headers(json: boolean): Record<string, string> {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = typeof localStorage !== "undefined" ? localStorage.getItem("ssi_admin_token") : null;
  if (t) h["X-Admin-Token"] = t;
  return h;
}

async function request<T>(method: string, path: string, opts: { params?: Params; body?: unknown; form?: FormData } = {}): Promise<T> {
  const res = await fetch(`${BASE}${path}${qs(opts.params)}`, {
    method,
    headers: headers(opts.body !== undefined),
    body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
  });
  const text = await res.text();
  let data: unknown = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in (data as object) ? (data as { detail: unknown }).detail : data;
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

export async function download(path: string, params: Params, filename: string): Promise<void> {
  const res = await fetch(`${BASE}${path}${qs(params)}`, { headers: headers(false) });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(url);
}

const get = <T,>(path: string, params?: Params) => request<T>("GET", path, { params });
const post = <T,>(path: string, body?: unknown, params?: Params) => request<T>("POST", path, { body: body ?? {}, params });

export const api = {
  health: () => get<Health>("/health"),
  status: () => get<SystemStatus>("/system/status"),
  capabilities: () => get<Capabilities>("/system/capabilities"),
  fleet: (ds: string) => get<FleetSummary>("/fleet/summary", { data_source: ds }),
  devices: () => get<Device[]>("/devices"),
  deviceStatus: (uid: string) => get<DeviceStatus>(`/devices/${uid}/status`),
  shadow: (uid: string) => get<Shadow>(`/devices/${uid}/shadow`),
  putDesired: (uid: string, desired: Json) => request<Shadow>("PUT", `/devices/${uid}/shadow/desired`, { body: { desired } }),
  setMaintenance: (uid: string, until: string | null) => request<{ uid: string; maintenance_until: string | null }>("PUT", `/devices/${uid}/maintenance`, { body: { until } }),
  readings: (uid: string, ds: string, limit: number) => get<{ readings: Reading[] }>(`/devices/${uid}/readings`, { data_source: ds, limit }),
  simStatus: () => get<SimStatus>("/simulator/status"),
  simStart: (speed: number) => post<SimStatus>("/simulator/start", { speed }),
  simStop: () => post<SimStatus>("/simulator/stop"),
  simSpeed: (speed: number) => post<SimStatus>("/simulator/speed", { speed }),
  injectFault: (b: { uid: string; fault_type: string; severity: number; start_in_s?: number; duration_s?: number | null }) => post<SimStatus>("/simulator/faults", b),
  clearFault: (uid: string, fault_type: string) => request<{ cleared: number }>("DELETE", "/simulator/faults", { params: { uid, fault_type } }),
  energyDaily: (uid: string, day: string, ds: string) => get<Energy>(`/devices/${uid}/energy/daily`, { day, data_source: ds }),
  peers: (ds: string, day: string) => get<{ results: PeerResult[] }>("/analytics/peers", { data_source: ds, day }),
  plan: (b: { uid: string; soc_assumed_pct: number; reserve_fraction: number; min_pwm: number }) => post<Plan>("/optimizer/plan", b),
  applyPlan: (uid: string, slots: Plan["slots"]) => post<Shadow>("/optimizer/apply", { uid, slots, confirm: true }),
  incidents: (ds: string, status?: string) => get<Incident[]>("/incidents", { data_source: ds, status }),
  incident: (id: number) => get<Incident>(`/incidents/${id}`),
  ackIncident: (id: number) => post<Incident>(`/incidents/${id}/acknowledge`),
  runDiagnostics: (ds: string) => post<Json>("/diagnostics/run", {}, { data_source: ds }),
  rules: () => get<Rule[]>("/rules"),
  validateRule: (source: string) => post<RuleValidation>("/rules/validate", { source }),
  testRule: (b: { source: string; uid: string; data_source: string; hours: number }) => post<BacktestResult>("/rules/test", b),
  createRule: (name: string, source: string) => post<Rule>("/rules", { name, source }),
  updateRule: (id: number, name: string, source: string) => request<Rule>("PUT", `/rules/${id}`, { body: { name, source } }),
  setRuleEnabled: (id: number, enabled: boolean) => request<Rule>("PATCH", `/rules/${id}/enabled`, { body: { enabled } }),
  ruleHistory: (id: number) => get<RuleHistory[]>(`/rules/${id}/history`),
  workOrders: () => get<WorkOrder[]>("/work-orders"),
  createWorkOrder: (incident_id: number) => post<WorkOrder>("/work-orders", { incident_id }),
  assignWorkOrder: (id: number, technician: string) => request<WorkOrder>("PATCH", `/work-orders/${id}/assign`, { body: { technician } }),
  setWorkOrderStatus: (id: number, status: string) => post<WorkOrder>(`/work-orders/${id}/status`, { status }),
  addNote: (id: number, text: string) => post<WorkOrder>(`/work-orders/${id}/notes`, { text }),
  addPart: (id: number, name: string, quantity: number) => post<WorkOrder>(`/work-orders/${id}/parts`, { name, quantity }),
  closeWorkOrder: (id: number, b: { outcome: string; notes: string; estimated_wh_recovered?: number | null }) => post<WorkOrder>(`/work-orders/${id}/close`, b),
  queue: (ds: string) => get<{ queue: QueueItem[] }>("/analytics/maintenance-queue", { data_source: ds }),
  kpis: (ds: string, days: number) => get<Kpis>("/om/kpis", { data_source: ds, days }),
  degradation: (uid: string, ds: string, days: number) => get<Degradation>(`/analytics/${uid}/degradation`, { data_source: ds, days }),
  models: () => get<MlModel[]>("/ml/models"),
  mlSelftest: () => post<Json>("/ml/selftest"),
  mlTrain: (ds: string) => post<Json>("/ml/train", {}, { data_source: ds }),
  firmware: () => get<Firmware[]>("/firmware"),
  uploadFirmware: (file: File) => { const f = new FormData(); f.append("file", file); return request<Json>("POST", "/firmware/upload", { form: f }); },
  compareFirmware: (a: number, b: number) => post<Json>("/firmware/compare", { a, b }),
  backup: () => post<Backup>("/system/backup"),
  backups: () => get<{ name: string; size_bytes: number }[]>("/system/backups"),
  verifyBackup: (name: string) => post<Backup>(`/system/backups/${encodeURIComponent(name)}/verify`),
  weatherStatus: () => get<WeatherStatus>("/weather/status"),
  weatherSync: (force: boolean) => post<{ results: WeatherSyncResult[] }>("/weather/sync", {}, { force }),
  auditVerify: () => get<{ valid: boolean; broken_at_id: number | null }>("/system/audit/verify"),
};
