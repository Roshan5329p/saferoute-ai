import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import * as Location from "expo-location";
import { api, getAuthToken, setAuthToken, VehicleCategory } from "../api/client";
import {
  getCacheStats,
  getSetting,
  listOfflineReports,
  markOfflineReportFailure,
  recordDiagnosticEvent,
  removeOfflineReport,
  setSetting,
} from "../storage/offlineCache";
import { runIdempotentReportSync, SyncBatchResult } from "../storage/offlineSync";

export const DEMO_CORRIDOR_CENTER = { lat: 12.9915, lon: 80.2337 };

export type LocationStatus = "idle" | "granted" | "denied" | "gps_unavailable" | "demo";

export interface AlertLogItem {
  alert_id: string;
  category: string;
  spoken_text: string;
  is_verified: boolean;
  distance_m?: number;
  triggered_at_utc: string;
}

interface AppContextValue {
  user: any | null;
  loadingAuth: boolean;
  vehicleCategory: VehicleCategory;
  activeVehicle: any | null;
  vehicles: any[];
  currentLocation: { lat: number; lon: number } | null;
  locationStatus: LocationStatus;
  demoMode: boolean;
  voiceEnabled: boolean;
  isOffline: boolean;
  routeAnalysis: any | null;
  selectedRouteId: string | null;
  selectedDestination: { name: string; lat: number; lon: number } | null;
  lastJourneySummary: any | null;
  alertLog: AlertLogItem[];
  queuedReportCount: number;
  lastSyncResult: SyncBatchResult | null;
  setUserSession: (token: string | null, userObj: any | null) => Promise<void>;
  refreshUserAndVehicles: () => Promise<void>;
  selectVehicleCategory: (cat: VehicleCategory, vehicleId?: string) => Promise<void>;
  refreshCurrentLocation: () => Promise<{ lat: number; lon: number } | null>;
  setManualLocation: (coords: { lat: number; lon: number }) => void;
  setDemoMode: (enabled: boolean) => Promise<void>;
  setVoiceEnabled: (val: boolean) => Promise<void>;
  setIsOffline: (val: boolean) => void;
  setRouteAnalysis: (analysis: any | null) => void;
  setSelectedRouteId: (id: string | null) => void;
  setSelectedDestination: (dest: { name: string; lat: number; lon: number } | null) => void;
  setLastJourneySummary: (summary: any | null) => void;
  appendAlerts: (alerts: AlertLogItem[]) => void;
  syncQueuedReports: () => Promise<SyncBatchResult>;
  refreshQueueCount: () => Promise<void>;
  signOut: () => Promise<void>;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<any | null>(null);
  const [loadingAuth, setLoadingAuth] = useState(true);
  const [vehicleCategory, setVehicleCategory] = useState<VehicleCategory>("two_wheeler");
  const [vehicles, setVehicles] = useState<any[]>([]);
  const [activeVehicle, setActiveVehicle] = useState<any | null>(null);
  const [currentLocation, setCurrentLocation] = useState<{ lat: number; lon: number } | null>(null);
  const [locationStatus, setLocationStatus] = useState<LocationStatus>("idle");
  const [demoMode, setDemoModeState] = useState(false);
  const [voiceEnabled, setVoiceEnabledState] = useState(true);
  const [isOffline, setIsOffline] = useState(false);
  const [routeAnalysis, setRouteAnalysis] = useState<any | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [selectedDestination, setSelectedDestination] = useState<{
    name: string;
    lat: number;
    lon: number;
  } | null>(null);
  const [lastJourneySummary, setLastJourneySummary] = useState<any | null>(null);
  const [alertLog, setAlertLog] = useState<AlertLogItem[]>([]);
  const [queuedReportCount, setQueuedReportCount] = useState(0);
  const [lastSyncResult, setLastSyncResult] = useState<SyncBatchResult | null>(null);

  const refreshQueueCount = useCallback(async () => {
    try {
      const stats = await getCacheStats();
      setQueuedReportCount(stats.queuedReports);
    } catch (err) {
      await recordDiagnosticEvent("offline_cache", "QUEUE_COUNT_FAILED", err instanceof Error ? err.message : "SQLite error");
    }
  }, []);

  const refreshUserAndVehicles = useCallback(async () => {
    const tok = await getAuthToken();
    if (!tok) {
      setUser(null);
      setLoadingAuth(false);
      return;
    }
    try {
      const me = await api.getMe();
      setUser(me);
      setIsOffline(false);
      const vehRes = await api.listVehicles();
      setVehicles(vehRes.vehicles);
      const act = vehRes.vehicles.find((v) => v.is_active) || vehRes.vehicles[0] || null;
      setActiveVehicle(act);
      if (act?.category) {
        setVehicleCategory(act.category);
        await setSetting("active_vehicle_category", act.category);
      }
    } catch (err) {
      setIsOffline(true);
      await recordDiagnosticEvent("auth", "SESSION_REFRESH_OFFLINE", err instanceof Error ? err.message : "Backend unreachable");
    } finally {
      setLoadingAuth(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      const savedVoice = await getSetting("voice_enabled");
      if (savedVoice !== null) setVoiceEnabledState(savedVoice !== "false");
      const savedDemo = await getSetting("demo_mode_enabled");
      if (savedDemo === "true") {
        setDemoModeState(true);
        setCurrentLocation(DEMO_CORRIDOR_CENTER);
        setLocationStatus("demo");
      }
      const savedCat = await getSetting("active_vehicle_category");
      if (savedCat === "two_wheeler" || savedCat === "car" || savedCat === "heavy_vehicle") {
        setVehicleCategory(savedCat);
      }
      await refreshQueueCount();
      await refreshUserAndVehicles();
    })();
  }, [refreshQueueCount, refreshUserAndVehicles]);

  const setUserSession = useCallback(
    async (token: string | null, userObj: any | null) => {
      await setAuthToken(token);
      setUser(userObj);
      if (token) {
        await refreshUserAndVehicles();
      } else {
        setVehicles([]);
        setActiveVehicle(null);
      }
    },
    [refreshUserAndVehicles]
  );

  const selectVehicleCategory = useCallback(
    async (cat: VehicleCategory, vehicleId?: string) => {
      setVehicleCategory(cat);
      await setSetting("active_vehicle_category", cat);
      if (vehicleId && user) {
        try {
          const updated = await api.selectVehicle(vehicleId);
          setActiveVehicle(updated);
          const vehRes = await api.listVehicles();
          setVehicles(vehRes.vehicles);
        } catch (err) {
          await recordDiagnosticEvent(
            "vehicles",
            "VEHICLE_SYNC_DEFERRED",
            err instanceof Error ? err.message : "Saved locally only"
          );
        }
      }
    },
    [user]
  );

  const setDemoMode = useCallback(async (enabled: boolean) => {
    setDemoModeState(enabled);
    await setSetting("demo_mode_enabled", String(enabled));
    if (enabled) {
      setCurrentLocation(DEMO_CORRIDOR_CENTER);
      setLocationStatus("demo");
    } else {
      setCurrentLocation(null);
      setLocationStatus("idle");
    }
  }, []);

  const setManualLocation = useCallback((coords: { lat: number; lon: number }) => {
    setDemoModeState(false);
    setCurrentLocation(coords);
    setLocationStatus("granted");
  }, []);

  const refreshCurrentLocation = useCallback(async () => {
    try {
      const fg = await Location.requestForegroundPermissionsAsync();
      if (fg.status !== "granted") {
        if (demoMode) {
          setCurrentLocation(DEMO_CORRIDOR_CENTER);
          setLocationStatus("demo");
          return DEMO_CORRIDOR_CENTER;
        }
        setLocationStatus("denied");
        return null;
      }
      const pos = await Location.getCurrentPositionAsync({
        accuracy: Location.Accuracy.Balanced,
      });
      const coords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      setCurrentLocation(coords);
      setLocationStatus("granted");
      return coords;
    } catch (err) {
      await recordDiagnosticEvent("location", "GPS_FIX_FAILED", err instanceof Error ? err.message : "GPS unavailable");
      if (demoMode) {
        setCurrentLocation(DEMO_CORRIDOR_CENTER);
        setLocationStatus("demo");
        return DEMO_CORRIDOR_CENTER;
      }
      setLocationStatus("gps_unavailable");
      return null;
    }
  }, [demoMode]);

  const setVoiceEnabled = useCallback(async (val: boolean) => {
    setVoiceEnabledState(val);
    await setSetting("voice_enabled", String(val));
  }, []);

  const appendAlerts = useCallback((alerts: AlertLogItem[]) => {
    if (!alerts.length) return;
    setAlertLog((prev) => [...alerts, ...prev].slice(0, 50));
  }, []);

  const syncQueuedReports = useCallback(async () => {
    const queued = await listOfflineReports();
    const res = await runIdempotentReportSync(queued, {
      submitReport: (payload) => api.submitReport(payload as any),
      removeOfflineReport,
      markReportAttemptFailure: markOfflineReportFailure,
    });
    setLastSyncResult(res);
    await refreshQueueCount();
    return res;
  }, [refreshQueueCount]);

  const signOut = useCallback(async () => {
    await setAuthToken(null);
    setUser(null);
    setVehicles([]);
    setActiveVehicle(null);
  }, []);

  return (
    <AppContext.Provider
      value={{
        user,
        loadingAuth,
        vehicleCategory,
        activeVehicle,
        vehicles,
        currentLocation,
        locationStatus,
        demoMode,
        voiceEnabled,
        isOffline,
        routeAnalysis,
        selectedRouteId,
        selectedDestination,
        lastJourneySummary,
        alertLog,
        queuedReportCount,
        lastSyncResult,
        setUserSession,
        refreshUserAndVehicles,
        selectVehicleCategory,
        refreshCurrentLocation,
        setManualLocation,
        setDemoMode,
        setVoiceEnabled,
        setIsOffline,
        setRouteAnalysis,
        setSelectedRouteId,
        setSelectedDestination,
        setLastJourneySummary,
        appendAlerts,
        syncQueuedReports,
        refreshQueueCount,
        signOut,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used within AppProvider");
  return ctx;
}
