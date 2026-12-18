import type {
  AdminAnalyticsOverview,
  AuditLogItem,
  AuthResponse,
  HazardSummary,
  JourneyRecord,
  PlaceResult,
  RoadSegmentsGeoJson,
  RouteAnalysisResponse,
  SegmentSafetyProfile,
  UserProfile,
  VehicleCategory,
  VehicleProfile,
} from "@/lib/types";

export type { VehicleCategory };

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export interface ApiConfigStatus {
  apiBase: string;
  isMixedContentBlocked: boolean;
  reason: string | null;
}

export function getApiConfigStatus(): ApiConfigStatus {
  const isHttpsPage = typeof window !== "undefined" && window.location.protocol === "https:";
  const isInsecureApi = API_BASE.startsWith("http://");
  if (isHttpsPage && isInsecureApi) {
    return {
      apiBase: API_BASE,
      isMixedContentBlocked: true,
      reason:
        "Hosted over HTTPS without an HTTPS backend URL (NEXT_PUBLIC_API_URL). Deploy the FastAPI backend over HTTPS and redeploy the web app with NEXT_PUBLIC_API_URL set.",
    };
  }
  return { apiBase: API_BASE, isMixedContentBlocked: false, reason: null };
}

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
  const cfg = getApiConfigStatus();
  if (cfg.isMixedContentBlocked && cfg.reason) {
    throw new Error(cfg.reason);
  }

  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 15000);
  try {
    const resp = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      signal: options.signal ?? controller.signal,
    });
    const text = await resp.text();
    let data: { detail?: string } & Record<string, unknown> = {};
    if (text) {
      try {
        data = JSON.parse(text) as { detail?: string } & Record<string, unknown>;
      } catch {
        data = { detail: `Non-JSON response (${resp.status})` };
      }
    }
    if (!resp.ok) {
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data as unknown as T;
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error("Backend request timed out. Please retry.");
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }
}

export const webApi = {
  health: () =>
    request<{ status: string; ml_primary_model: string; ml_auxiliary_model?: string }>("/health"),

  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    default_vehicle_category: VehicleCategory;
    admin_secret?: string;
  }) =>
    request<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMe: () => request<UserProfile>("/api/v1/auth/me"),

  listVehicles: () => request<{ count: number; vehicles: VehicleProfile[] }>("/api/v1/vehicles"),

  createVehicle: (payload: {
    category: VehicleCategory;
    label: string;
    height_m?: number | null;
    weight_tons?: number | null;
    width_m?: number | null;
    set_active?: boolean;
  }) =>
    request<VehicleProfile>("/api/v1/vehicles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  selectVehicle: (vehicleId: string) =>
    request<VehicleProfile>(`/api/v1/vehicles/${vehicleId}/select`, { method: "PATCH" }),

  deleteVehicle: (vehicleId: string) =>
    request<{ deleted: boolean }>(`/api/v1/vehicles/${vehicleId}`, { method: "DELETE" }),

  searchPlaces: (q: string, lat?: number, lon?: number) => {
    const bias = lat != null && lon != null ? `&lat=${lat}&lon=${lon}` : "";
    return request<{ query: string; count: number; results: PlaceResult[] }>(
      `/api/v1/maps/search?q=${encodeURIComponent(q)}${bias}&limit=6`
    );
  },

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
    request<RouteAnalysisResponse>("/api/v1/maps/routes/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getRoadSegments: (lat: number, lon: number, radiusM = 3000) =>
    request<RoadSegmentsGeoJson>(
      `/api/v1/roads/segments?lat=${lat}&lon=${lon}&radius_m=${radiusM}&limit=200`
    ),

  getSegmentProfile: (segmentId: string, vehicleCategory: VehicleCategory) =>
    request<SegmentSafetyProfile>(
      `/api/v1/roads/segments/${encodeURIComponent(segmentId)}/profile?vehicle_category=${vehicleCategory}`
    ),

  getNearbyHazards: (lat: number, lon: number, radiusM = 5000) =>
    request<{
      count: number;
      verified_count: number;
      pending_unverified_count: number;
      hazards: HazardSummary[];
    }>(`/api/v1/roads/hazards/nearby?lat=${lat}&lon=${lon}&radius_m=${radiusM}`),

  getCorridorCoverage: () =>
    request<{ status: string; coverage_region: string; db_segments_count: number; coverage_notice: string }>(
      "/api/v1/roads/coverage"
    ),

  submitReport: (payload: {
    category: string;
    lat: number;
    lon: number;
    description: string;
    segment_id?: string | null;
    image_url?: string | null;
    reported_while_stopped?: boolean;
    client_report_id?: string | null;
  }) =>
    request<{ is_duplicate: boolean; linked_report_id: string | null; message: string; report: HazardSummary }>(
      "/api/v1/reports",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  listReports: (params: { status?: string; category?: string; mine?: boolean; skip?: number; limit?: number } = {}) => {
    const sp = new URLSearchParams();
    if (params.status) sp.set("status", params.status);
    if (params.category) sp.set("category", params.category);
    if (params.mine) sp.set("mine", "true");
    if (params.skip != null) sp.set("skip", String(params.skip));
    if (params.limit != null) sp.set("limit", String(params.limit));
    const qs = sp.toString();
    return request<{ count: number; total: number; has_more: boolean; reports: HazardSummary[] }>(
      `/api/v1/reports${qs ? `?${qs}` : ""}`
    );
  },

  resolveReport: (reportId: string) =>
    request<HazardSummary>(`/api/v1/reports/${reportId}/resolve`, { method: "PATCH" }),

  listJourneyHistory: () =>
    request<{ count: number; journeys: JourneyRecord[] }>("/api/v1/navigation/journeys/history"),

  getAdminReportQueue: (status = "pending", skip = 0, limit = 50) =>
    request<{ count: number; total: number; has_more: boolean; reports: HazardSummary[] }>(
      `/api/v1/admin/reports/queue?status=${encodeURIComponent(status)}&skip=${skip}&limit=${limit}`
    ),

  reviewAdminReport: (
    reportId: string,
    payload: { action: string; notes?: string; duplicate_of_id?: string; idempotency_key?: string }
  ) =>
    request<{ report: HazardSummary }>(`/api/v1/admin/reports/${reportId}/review`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getAdminAnalytics: () => request<AdminAnalyticsOverview>("/api/v1/admin/analytics/overview"),

  getAdminAuditLogs: (skip = 0, limit = 50) =>
    request<{ count: number; total: number; has_more: boolean; logs: AuditLogItem[] }>(
      `/api/v1/admin/audit-logs?skip=${skip}&limit=${limit}`
    ),
};
