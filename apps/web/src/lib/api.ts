export type VehicleCategory = "two_wheeler" | "car" | "heavy_vehicle";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("saferoute_web_token");
}

export function setToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem("saferoute_web_token", token);
  else window.localStorage.removeItem("saferoute_web_token");
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  const text = await resp.text();
  const data = text ? JSON.parse(text) : {};
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data as T;
}

export const webApi = {
  health: () => request<{ status: string; ml_primary_model: string; ml_auxiliary_model?: string }>("/health"),

  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    default_vehicle_category: VehicleCategory;
    admin_secret?: string;
  }) =>
    request<{ access_token: string; user: any }>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<{ access_token: string; user: any }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMe: () => request<any>("/api/v1/auth/me"),

  listVehicles: () => request<{ count: number; vehicles: any[] }>("/api/v1/vehicles"),

  createVehicle: (payload: {
    category: VehicleCategory;
    label: string;
    height_m?: number | null;
    weight_tons?: number | null;
    width_m?: number | null;
    set_active?: boolean;
  }) =>
    request<any>("/api/v1/vehicles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  selectVehicle: (vehicleId: string) =>
    request<any>(`/api/v1/vehicles/${vehicleId}/select`, { method: "PATCH" }),

  deleteVehicle: (vehicleId: string) =>
    request<any>(`/api/v1/vehicles/${vehicleId}`, { method: "DELETE" }),

  searchPlaces: (q: string, lat = 12.9915, lon = 80.2337) =>
    request<{ query: string; count: number; results: any[] }>(
      `/api/v1/maps/search?q=${encodeURIComponent(q)}&lat=${lat}&lon=${lon}&limit=6`
    ),

  analyzeRoutes: (payload: {
    origin_lat: number;
    origin_lon: number;
    dest_lat: number;
    dest_lon: number;
    vehicle_category: VehicleCategory;
    height_m?: number | null;
    weight_tons?: number | null;
    width_m?: number | null;
  }) =>
    request<any>("/api/v1/maps/routes/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getRoadSegments: (lat: number, lon: number, radiusM = 3000) =>
    request<{ type: "FeatureCollection"; count: number; features: any[] }>(
      `/api/v1/roads/segments?lat=${lat}&lon=${lon}&radius_m=${radiusM}&limit=200`
    ),

  getSegmentProfile: (segmentId: string, vehicleCategory: VehicleCategory) =>
    request<any>(
      `/api/v1/roads/segments/${encodeURIComponent(segmentId)}/profile?vehicle_category=${vehicleCategory}`
    ),

  getNearbyHazards: (lat: number, lon: number, radiusM = 5000) =>
    request<{ count: number; verified_count: number; pending_unverified_count: number; hazards: any[] }>(
      `/api/v1/roads/hazards/nearby?lat=${lat}&lon=${lon}&radius_m=${radiusM}`
    ),

  submitReport: (payload: {
    category: string;
    lat: number;
    lon: number;
    description: string;
    segment_id?: string | null;
    image_url?: string | null;
    reported_while_stopped?: boolean;
  }) =>
    request<any>("/api/v1/reports", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listReports: (params: { status?: string; category?: string; mine?: boolean } = {}) => {
    const sp = new URLSearchParams();
    if (params.status) sp.set("status", params.status);
    if (params.category) sp.set("category", params.category);
    if (params.mine) sp.set("mine", "true");
    const qs = sp.toString();
    return request<{ count: number; reports: any[] }>(`/api/v1/reports${qs ? `?${qs}` : ""}`);
  },

  resolveReport: (reportId: string) =>
    request<any>(`/api/v1/reports/${reportId}/resolve`, { method: "PATCH" }),

  listJourneyHistory: () =>
    request<{ count: number; journeys: any[] }>("/api/v1/navigation/journeys/history"),

  // Admin endpoints (for Phase 7)
  getAdminReportQueue: (status = "pending") =>
    request<{ count: number; reports: any[] }>(`/api/v1/admin/reports/queue?status=${encodeURIComponent(status)}`),

  reviewAdminReport: (reportId: string, payload: { action: string; notes?: string; duplicate_of_id?: string }) =>
    request<any>(`/api/v1/admin/reports/${reportId}/review`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getAdminAnalytics: () => request<any>("/api/v1/admin/analytics/overview"),

  getAdminAuditLogs: (limit = 50) =>
    request<{ count: number; logs: any[] }>(`/api/v1/admin/audit-logs?limit=${limit}`),
};
