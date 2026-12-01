export interface HealthResponse {
  status: string;
  db: "ok" | "fail";
}

export const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8001";

export async function getHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error("Health check failed");
  return res.json();
}

export type SensorDto = {
  id: string;
  device_type: string;
  display_name: string;
  default_config: Record<string, unknown>;
};


export async function listSensors(): Promise<SensorDto[]> {
  const res = await fetch(`${API_BASE}/api/sensors`);
  if (!res.ok) throw new Error(`Failed to list sensors: ${res.status}`);
  return res.json();
}

export async function createSensor(
  type: "moisture" | "light",
  displayName?: string
): Promise<SensorDto> {
  const res = await fetch(`${API_BASE}/api/sensors`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type, display_name: displayName ?? null }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to create sensor: ${res.status}`);
  }
  return res.json();
}


// --- Phase 3: devices ---

export type DeviceRole = "sensor" | "actuator";
export type DeviceFamily = "simulation" | "edge";

export interface DeviceDto {
  id: string;
  device_type: string;
  role: DeviceRole;
  device_family: string;
  display_name: string;
  default_config: Record<string, unknown>;
  zone_id: string | null;
  location_id: string | null;
  sampling_interval_seconds: number;
  tracking_enabled: boolean;
  state: string | null;           
  allowed_commands: string[];
}

export async function listDevices(
  filters: { family?: string; role?: DeviceRole } = {},
): Promise<DeviceDto[]> {
  const params = new URLSearchParams();
  if (filters.family) params.set("family", filters.family);
  if (filters.role) params.set("role", filters.role);
  const query = params.toString();

  const res = await fetch(`${API_BASE}/api/devices${query ? `?${query}` : ""}`);
  if (!res.ok) throw new Error(`Failed to load devices (${res.status})`);
  return res.json();
}

export async function provisionFamily(family: DeviceFamily): Promise<DeviceDto[]> {
  const res = await fetch(
    `${API_BASE}/api/devices/provision?family=${encodeURIComponent(family)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`Failed to provision ${family} kit (${res.status})`);
  return res.json();
}

// --- Phase 4: locations and zones ---

export interface LocationSummaryDto {
  id: string;
  name: string;
}

export interface ZoneReadDto {
  id: string;
  location_id: string;
  name: string;
  moisture_threshold_low: number;
  moisture_threshold_high: number;
  schedule: Record<string, unknown>;
}

export interface LocationConfigResponse {
  location: LocationSummaryDto;
  zones: ZoneReadDto[];
}

export interface ZoneInput {
  name: string;
  moisture_threshold_low: number;
  moisture_threshold_high: number;
  schedule?: Record<string, unknown>;
}

export interface LocationConfigCreateRequest {
  location_name: string;
  zones: ZoneInput[];
}

export type ZoneUpdateRequest = Partial<ZoneInput>;

const JSON_HEADERS = { "Content-Type": "application/json" };

async function errorFrom(res: Response, fallback: string): Promise<Error> {
  const body = await res.json().catch(() => ({}));
  const detail = typeof body.detail === "string" ? body.detail : fallback;
  return new Error(detail);
}

export async function listLocations(): Promise<LocationSummaryDto[]> {
  const res = await fetch(`${API_BASE}/api/locations`);
  if (!res.ok) throw await errorFrom(res, `Failed to load locations (${res.status})`);
  return res.json();
}

export async function getLocationConfig(locationId: string): Promise<LocationConfigResponse> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/config`);
  if (!res.ok) throw await errorFrom(res, `Failed to load location (${res.status})`);
  return res.json();
}

export async function createLocationConfig(
  request: LocationConfigCreateRequest,
): Promise<LocationConfigResponse> {
  const res = await fetch(`${API_BASE}/api/locations/config`, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify(request),
  });
  if (!res.ok) throw await errorFrom(res, `Failed to create location (${res.status})`);
  return res.json();
}

export async function deleteLocation(locationId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}`, { method: "DELETE" });
  if (!res.ok) throw await errorFrom(res, `Failed to delete location (${res.status})`);
}

export async function addZone(locationId: string, zone: ZoneInput): Promise<ZoneReadDto> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/zones`, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify(zone),
  });
  if (!res.ok) throw await errorFrom(res, `Failed to add zone (${res.status})`);
  return res.json();
}

export async function updateZone(
  locationId: string,
  zoneId: string,
  changes: ZoneUpdateRequest,
): Promise<ZoneReadDto> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/zones/${zoneId}`, {
    method: "PATCH",
    headers: JSON_HEADERS,
    body: JSON.stringify(changes),
  });
  if (!res.ok) throw await errorFrom(res, `Failed to update zone (${res.status})`);
  return res.json();
}

export async function deleteZone(locationId: string, zoneId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/zones/${zoneId}`, {
    method: "DELETE",
  });
  if (!res.ok) throw await errorFrom(res, `Failed to delete zone (${res.status})`);
}

export async function listZoneDevices(locationId: string, zoneId: string): Promise<DeviceDto[]> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/zones/${zoneId}/devices`);
  if (!res.ok) throw await errorFrom(res, `Failed to load zone devices (${res.status})`);
  return res.json();
}

export async function assignDeviceZone(deviceId: string, zoneId: string | null): Promise<DeviceDto> {
  const res = await fetch(`${API_BASE}/api/devices/${deviceId}/zone`, {
    method: "PATCH",
    headers: JSON_HEADERS,
    body: JSON.stringify({ zone_id: zoneId }),
  });
  if (!res.ok) throw await errorFrom(res, `Failed to assign zone (${res.status})`);
  return res.json();
}

// --- Phase 5: readings and sampling ---

export type ReadingSource = "simulation" | "mqtt" | "vendor" | "http";

export interface ReadingDto {
  device_id: string;
  value: number;
  unit: string;
  source: ReadingSource;
  recorded_at: string; // ISO-8601
}

export async function readSensorNow(sensorId: string): Promise<ReadingDto> {
  const res = await fetch(`${API_BASE}/api/sensors/${sensorId}/read`, { method: "POST" });
  if (!res.ok) throw await errorFrom(res, `Read failed (${res.status})`);
  return res.json();
}

export async function listSensorReadings(sensorId: string, limit = 20): Promise<ReadingDto[]> {
  const res = await fetch(`${API_BASE}/api/sensors/${sensorId}/readings?limit=${limit}`);
  if (!res.ok) throw await errorFrom(res, `Failed to load readings (${res.status})`);
  return res.json();
}

export async function updateSampling(
  deviceId: string,
  samplingIntervalSeconds: number,
  trackingEnabled: boolean,
): Promise<DeviceDto> {
  const res = await fetch(`${API_BASE}/api/devices/${deviceId}/sampling`, {
    method: "PATCH",
    headers: JSON_HEADERS,
    body: JSON.stringify({
      sampling_interval_seconds: samplingIntervalSeconds,
      tracking_enabled: trackingEnabled,
    }),
  });
  if (!res.ok) throw await errorFrom(res, `Failed to update sampling (${res.status})`);
  return res.json();
}

// --- Phase 6: automation strategy ---

export type AutomationAction = "irrigate" | "wait";

export interface AutomationRuleDto {
  location_id: string;
  strategy_key: string;
  updated_at: string;
}

export interface ZoneRecommendationDto {
  zone_id: string;
  zone_name: string;
  moisture: number | null;
  action: AutomationAction;
  reason: string;
  score: number | null;
}

export interface AutomationEvaluationDto {
  location_id: string;
  strategy_key: string;
  action: AutomationAction;
  reason: string;
  zones: ZoneRecommendationDto[];
}

async function errorFromResponse(res: Response): Promise<Error> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return new Error(body.detail);
  } catch {
    /* not JSON */
  }
  return new Error(`Request failed (${res.status})`);
}

export async function listStrategies(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/api/automation/strategies`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

export async function getAutomationRule(locationId: string): Promise<AutomationRuleDto | null> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/automation`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

export async function saveAutomationRule(
  locationId: string,
  strategyKey: string,
): Promise<AutomationRuleDto> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/automation`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ strategy_key: strategyKey }),
  });
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

export async function evaluateAutomation(locationId: string): Promise<AutomationEvaluationDto> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/automation/evaluate`, {
    method: "POST",
  });
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}


// --- Phase 7: location overview (facade) ---

export interface DeviceCountsDto {
  sensor: number;
  actuator: number;
}

export interface OverviewDeviceDto {
  id: string;
  device_type: string;
  role: string;
  display_name: string | null;
}

export interface OverviewReadingDto {
  device_id: string;
  value: number;
  unit: string;
  recorded_at: string;
  tracking_enabled: boolean;
  sampling_interval_seconds: number;
}

export interface OverviewZoneDto {
  id: string;
  name: string;
  moisture_threshold_low: number;
  moisture_threshold_high: number;
  devices: OverviewDeviceDto[];
  latest_readings: OverviewReadingDto[];
}

export interface RecommendationSummaryDto {
  action: string;
  reason: string;
}

export interface LocationOverviewDto {
  location: LocationSummaryDto;
  device_counts: DeviceCountsDto;
  zones: OverviewZoneDto[];
  strategy_key: string | null;
  last_recommendation: RecommendationSummaryDto | null;
}

export async function getLocationOverview(locationId: string): Promise<LocationOverviewDto> {
  const res = await fetch(`${API_BASE}/api/locations/${locationId}/overview`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}


// --- Phase 8: actuator state ---

export interface ActuatorStateDto {
  device_id: string;
  state: string;
  allowed_commands: string[];
}

export async function transitionActuator(deviceId: string, target: string): Promise<ActuatorStateDto> {
  const res = await fetch(`${API_BASE}/api/devices/${deviceId}/transition`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
  });
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

// --- Phase 9: actuator execution log ---

export interface ExecutionDto {
  id: string;
  device_id: string;
  success: boolean;
  policy_applied: string[];
  message: string | null;
  created_at: string;
}

export async function listExecutions(limit = 20): Promise<ExecutionDto[]> {
  const res = await fetch(`${API_BASE}/api/actuators/executions?limit=${limit}`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

// --- Phase 10: commands ---

export type CommandStatus = "success" | "failed" | "rejected";

export interface CommandLogDto {
  id: string;
  command_type: string;
  device_id: string;
  payload: Record<string, unknown>;
  status: CommandStatus;
  error_message: string | null;
  created_at: string;
}

export async function submitCommand(
  deviceId: string,
  commandType: string,
  payload: Record<string, unknown> = {},
): Promise<CommandLogDto> {
  const res = await fetch(`${API_BASE}/api/commands`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command_type: commandType, device_id: deviceId, payload }),
  });
  if (res.status === 409) return res.json(); // rejected: still a full log row, not an error
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

export async function listCommands(limit = 20): Promise<CommandLogDto[]> {
  const res = await fetch(`${API_BASE}/api/commands?limit=${limit}`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}

// --- Phase 11: alerts ---

export type AlertSeverity = "info" | "warning" | "critical";

export interface AlertDto {
  id: string;
  location_id: string | null;
  zone_id: string | null;
  device_id: string | null;
  severity: AlertSeverity;
  message: string;
  event_type: string;
  status: "active" | "resolved";
  created_at: string;
}

export interface AlertFilters {
  status?: "active" | "resolved" | "all";
  locationId?: string;
  zoneId?: string;
  since?: string;
  limit?: number;
}

export async function listAlerts(filters: AlertFilters = {}): Promise<AlertDto[]> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.locationId) params.set("location_id", filters.locationId);
  if (filters.zoneId) params.set("zone_id", filters.zoneId);
  if (filters.since) params.set("since", filters.since);
  if (filters.limit) params.set("limit", String(filters.limit));
  const query = params.toString();

  const res = await fetch(`${API_BASE}/api/alerts${query ? `?${query}` : ""}`);
  if (!res.ok) throw await errorFromResponse(res);
  return res.json();
}