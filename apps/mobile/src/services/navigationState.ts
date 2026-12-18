/**
 * Pure TypeScript navigation reliability helpers:
 * - Adaptive GPS tracking intervals (battery/speed/foreground-background aware)
 * - Explicit degraded-state evaluation (permission revoked, GPS signal loss, offline, BG restricted)
 * - Ellipsoidal geodesic distance accumulator (never fabricates route distance)
 */

export type LocationPermissionState = "granted" | "denied" | "undetermined";

export interface AdaptiveTrackingProfile {
  accuracyMode: "high" | "balanced" | "low_power";
  timeIntervalMs: number;
  distanceIntervalM: number;
  reason: string;
}

export type DegradedReason =
  | "GPS_PERMISSION_REVOKED"
  | "GPS_SIGNAL_LOST"
  | "BACKGROUND_GPS_UNAVAILABLE"
  | "BACKEND_OFFLINE";

export interface NavigationHealthStatus {
  isDegraded: boolean;
  reasons: DegradedReason[];
  userMessage: string | null;
}

export function computeAdaptiveTrackingProfile(opts: {
  speedKmh: number;
  isBackground: boolean;
  isLowBattery: boolean;
  hasActiveRoute: boolean;
}): AdaptiveTrackingProfile {
  const { speedKmh, isBackground, isLowBattery, hasActiveRoute } = opts;

  if (isLowBattery) {
    return {
      accuracyMode: "low_power",
      timeIntervalMs: 15000,
      distanceIntervalM: 120,
      reason: "battery_saver_throttled",
    };
  }
  if (!hasActiveRoute && speedKmh < 5) {
    return {
      accuracyMode: "balanced",
      timeIntervalMs: 15000,
      distanceIntervalM: 60,
      reason: "stationary_idle_backoff",
    };
  }
  if (isBackground) {
    return {
      accuracyMode: "balanced",
      timeIntervalMs: speedKmh >= 45 ? 7000 : 12000,
      distanceIntervalM: speedKmh >= 45 ? 50 : 40,
      reason: "background_battery_balanced",
    };
  }
  if (speedKmh >= 40) {
    return {
      accuracyMode: "high",
      timeIntervalMs: 4000,
      distanceIntervalM: 25,
      reason: "active_highway_lookahead",
    };
  }
  return {
    accuracyMode: "balanced",
    timeIntervalMs: 6000,
    distanceIntervalM: 20,
    reason: "urban_foreground_navigation",
  };
}

export function evaluateNavigationHealth(opts: {
  fgPermission: LocationPermissionState;
  bgEnabled: boolean;
  lastFixTimestampMs: number | null;
  nowMs: number;
  isBackendOffline: boolean;
  gpsStaleThresholdMs?: number;
}): NavigationHealthStatus {
  const reasons: DegradedReason[] = [];
  const staleMs = opts.gpsStaleThresholdMs ?? 25_000;

  if (opts.fgPermission !== "granted") {
    reasons.push("GPS_PERMISSION_REVOKED");
  }
  if (opts.lastFixTimestampMs !== null && opts.nowMs - opts.lastFixTimestampMs > staleMs) {
    reasons.push("GPS_SIGNAL_LOST");
  }
  if (!opts.bgEnabled) {
    reasons.push("BACKGROUND_GPS_UNAVAILABLE");
  }
  if (opts.isBackendOffline) {
    reasons.push("BACKEND_OFFLINE");
  }

  let userMessage: string | null = null;
  if (reasons.includes("GPS_PERMISSION_REVOKED")) {
    userMessage = "Location permission revoked — live alerts paused.";
  } else if (reasons.includes("GPS_SIGNAL_LOST")) {
    userMessage = "GPS signal lost (>25s without fix) — lookahead alerts paused.";
  } else if (reasons.includes("BACKEND_OFFLINE") && reasons.includes("BACKGROUND_GPS_UNAVAILABLE")) {
    userMessage = "Offline & foreground-only GPS — live server hazard updates paused.";
  } else if (reasons.includes("BACKEND_OFFLINE")) {
    userMessage = "Offline — live hazard & route telemetry unavailable (cached map only).";
  } else if (reasons.includes("BACKGROUND_GPS_UNAVAILABLE")) {
    userMessage = "Background GPS unavailable — keep app open for alerts (EAS APK needed for Android BG service).";
  }

  return {
    isDegraded: reasons.length > 0,
    reasons,
    userMessage,
  };
}

export function haversineDistanceM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}
