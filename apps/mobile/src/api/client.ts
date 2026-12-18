import * as SecureStore from "expo-secure-store";
import { getSetting, setSetting } from "../storage/offlineCache";

const TOKEN_KEY = "saferoute_jwt_token";
const DEFAULT_API_URL = process.env.EXPO_PUBLIC_API_URL || "http://10.0.2.2:8000";

let _cachedBaseUrl: string | null = null;

export async function getApiBaseUrl(): Promise<string> {
  if (_cachedBaseUrl) return _cachedBaseUrl;
  const saved = await getSetting("api_base_url");
  const resolved = (saved || DEFAULT_API_URL).replace(/\/+$/, "");
  _cachedBaseUrl = resolved;
  return resolved;
}

export async function setApiBaseUrl(url: string): Promise<string> {
  const clean = url.trim().replace(/\/+$/, "");
  await setSetting("api_base_url", clean);
  _cachedBaseUrl = clean;
  return clean;
}

export async function getAuthToken(): Promise<string | null> {
  return SecureStore.getItemAsync(TOKEN_KEY);
}

export async function setAuthToken(token: string | null): Promise<void> {
  if (token) {
    await SecureStore.setItemAsync(TOKEN_KEY, token);
  } else {
    await SecureStore.deleteItemAsync(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const baseUrl = await getApiBaseUrl();
  const token = await getAuthToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 25000);
  try {
    const resp = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    });
    const text = await resp.text();
    let data: any = {};
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { detail: `Non-JSON server response (${resp.status})` };
      }
    }
    if (!resp.ok) {
      throw new ApiError(resp.status, data.detail || `Request failed (${resp.status})`);
    }
    return data as T;
  } finally {
    clearTimeout(timeout);
  }
}

export type VehicleCategory = "two_wheeler" | "car" | "heavy_vehicle";

export const api = {
  health: () => request<{ status: string; ml_primary_model: string }>("/health"),

  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    default_vehicle_category: VehicleCategory;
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

  searchPlaces: (q: string, lat?: number, lon?: number) => {
    const bias = lat != null && lon != null ? `&lat=${lat}&lon=${lon}` : "";
    return request<{ query: string; count: number; results: any[] }>(
      `/api/v1/maps/search?q=${encodeURIComponent(q)}${bias}&limit=6`
    );
  },

  reverseGeocode: (lat: number, lon: number) =>
    request<{ display_name: string }>(`/api/v1/maps/reverse?lat=${lat}&lon=${lon}`),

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

  getRoadSegments: (lat: number, lon: number, radiusM = 2000) =>
    request<{ type: "FeatureCollection"; count: number; features: any[] }>(
      `/api/v1/roads/segments?lat=${lat}&lon=${lon}&radius_m=${radiusM}&limit=120`
    ),

  getSegmentProfile: (segmentId: string, vehicleCategory: VehicleCategory) =>
    request<any>(
      `/api/v1/roads/segments/${encodeURIComponent(segmentId)}/profile?vehicle_category=${vehicleCategory}`
    ),

  getNearbyHazards: (lat: number, lon: number, radiusM = 3000) =>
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
    client_report_id?: string | null;
  }) =>
    request<any>("/api/v1/reports", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listMyReports: () => request<{ count: number; reports: any[] }>("/api/v1/reports?mine=true"),

  resolveReport: (reportId: string) =>
    request<any>(`/api/v1/reports/${reportId}/resolve`, { method: "PATCH" }),

  startJourney: (payload: {
    route_id?: string | null;
    vehicle_category: VehicleCategory;
    origin_lat: number;
    origin_lon: number;
    dest_name?: string | null;
  }) =>
    request<any>("/api/v1/navigation/journeys/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateJourneyLocation: (
    journeyId: string,
    payload: {
      lat: number;
      lon: number;
      speed_kmh: number;
      heading_deg?: number | null;
      heading_accuracy_deg?: number | null;
    }
  ) =>
    request<any>(`/api/v1/navigation/journeys/${journeyId}/location`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  endJourney: (journeyId: string) =>
    request<any>(`/api/v1/navigation/journeys/${journeyId}/end`, { method: "POST" }),

  listJourneyHistory: () =>
    request<{ count: number; journeys: any[] }>("/api/v1/navigation/journeys/history"),
};
