import * as Location from "expo-location";
import * as Notifications from "expo-notifications";
import * as Speech from "expo-speech";
import * as TaskManager from "expo-task-manager";
import { Platform } from "react-native";
import { api } from "../api/client";
import { getSetting, recordDiagnosticEvent, setSetting } from "../storage/offlineCache";
import { computeAdaptiveTrackingProfile } from "./navigationState";

export const SAFEROUTE_BG_LOCATION_TASK = "SAFEROUTE_BG_LOCATION_TASK";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowAlert: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

const _lastSpokenMap: Record<string, number> = {};

export function speakSafetyAlert(refId: string, spokenText: string, voiceEnabled: boolean): boolean {
  const now = Date.now();
  const prev = _lastSpokenMap[refId] || 0;
  if (now - prev < 90_000) {
    return false;
  }
  _lastSpokenMap[refId] = now;
  if (voiceEnabled) {
    Speech.stop();
    Speech.speak(spokenText, {
      language: "en-IN",
      rate: 0.96,
      pitch: 1.0,
    });
  }
  return true;
}

export async function sendHazardNotification(title: string, body: string): Promise<void> {
  try {
    await Notifications.scheduleNotificationAsync({
      content: { title, body, sound: true },
      trigger: null,
    });
  } catch (err) {
    await recordDiagnosticEvent(
      "notifications",
      "NOTIFICATION_DISPATCH_FAILED",
      err instanceof Error ? err.message : "Failed to dispatch notification"
    );
  }
}

export async function requestAllNavigationPermissions(): Promise<{
  foreground: boolean;
  background: boolean;
  notifications: boolean;
}> {
  const fg = await Location.requestForegroundPermissionsAsync();
  let bgGranted = false;
  if (fg.status === "granted") {
    try {
      const bg = await Location.requestBackgroundPermissionsAsync();
      bgGranted = bg.status === "granted";
    } catch (err) {
      await recordDiagnosticEvent(
        "permissions",
        "BG_PERMISSION_REQUEST_FAILED",
        err instanceof Error ? err.message : "Background permission check threw"
      );
      bgGranted = false;
    }
  }
  let notifGranted = false;
  try {
    if (Platform.OS === "android") {
      await Notifications.setNotificationChannelAsync("safety-alerts", {
        name: "Road Safety Alerts",
        importance: Notifications.AndroidImportance.HIGH,
      });
    }
    const perm = await Notifications.requestPermissionsAsync();
    notifGranted = perm.status === "granted";
  } catch (err) {
    await recordDiagnosticEvent(
      "permissions",
      "NOTIF_PERMISSION_REQUEST_FAILED",
      err instanceof Error ? err.message : "Notification permission failed"
    );
    notifGranted = false;
  }

  return {
    foreground: fg.status === "granted",
    background: bgGranted,
    notifications: notifGranted,
  };
}

export async function getPermissionsStatus(): Promise<{
  foreground: string;
  background: string;
  notifications: string;
}> {
  const fg = await Location.getForegroundPermissionsAsync();
  const bg = await Location.getBackgroundPermissionsAsync();
  const notif = await Notifications.getPermissionsAsync();
  return {
    foreground: fg.status,
    background: bg.status,
    notifications: notif.status,
  };
}

export async function startBackgroundLocationTracking(
  journeyId: string,
  options: { speedKmh?: number; isLowBattery?: boolean; hasActiveRoute?: boolean } = {}
): Promise<boolean> {
  await setSetting("active_bg_journey_id", journeyId);
  try {
    const bg = await Location.getBackgroundPermissionsAsync();
    if (bg.status !== "granted") {
      await recordDiagnosticEvent("location_task", "BG_PERMISSION_DENIED", "Background location not granted");
      return false;
    }
    const alreadyStarted = await Location.hasStartedLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
    if (alreadyStarted) {
      return true;
    }
    const profile = computeAdaptiveTrackingProfile({
      speedKmh: options.speedKmh ?? 40,
      isBackground: true,
      isLowBattery: options.isLowBattery ?? false,
      hasActiveRoute: options.hasActiveRoute ?? true,
    });
    const accuracy =
      profile.accuracyMode === "high"
        ? Location.Accuracy.High
        : profile.accuracyMode === "low_power"
          ? Location.Accuracy.Low
          : Location.Accuracy.Balanced;

    await Location.startLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK, {
      accuracy,
      timeInterval: profile.timeIntervalMs,
      distanceInterval: profile.distanceIntervalM,
      foregroundService: {
        notificationTitle: "SafeRoute AI Active Navigation",
        notificationBody: "Monitoring upcoming curves and road hazards.",
        notificationColor: "#102F36",
      },
    });
    return true;
  } catch (err) {
    await recordDiagnosticEvent(
      "location_task",
      "BG_START_FAILED",
      err instanceof Error ? err.message : "Failed to start background location service"
    );
    return false;
  }
}

export async function stopBackgroundLocationTracking(): Promise<void> {
  await setSetting("active_bg_journey_id", "");
  try {
    const started = await Location.hasStartedLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
    if (started) {
      await Location.stopLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
    }
  } catch (err) {
    await recordDiagnosticEvent(
      "location_task",
      "BG_STOP_FAILED",
      err instanceof Error ? err.message : "Could not stop background task"
    );
  }
}

if (!TaskManager.isTaskDefined(SAFEROUTE_BG_LOCATION_TASK)) {
  TaskManager.defineTask(SAFEROUTE_BG_LOCATION_TASK, async ({ data, error }) => {
    if (error) {
      await recordDiagnosticEvent("bg_task", "TASK_MANAGER_ERROR", error.message || "TaskManager callback error");
      return;
    }
    if (!data) return;
    const { locations } = data as { locations?: Location.LocationObject[] };
    const latest = locations && locations[locations.length - 1];
    if (!latest) return;

    const journeyId = await getSetting("active_bg_journey_id");
    if (!journeyId) return;

    try {
      const speedKmh = Math.max(0, (latest.coords.speed ?? 0) * 3.6);
      const headingAcc = (latest.coords as unknown as { headingAccuracy?: number | null }).headingAccuracy ?? null;
      const res = await api.updateJourneyLocation(journeyId, {
        lat: latest.coords.latitude,
        lon: latest.coords.longitude,
        speed_kmh: speedKmh,
        heading_deg: latest.coords.heading ?? null,
        heading_accuracy_deg: headingAcc,
      });
      await setSetting("last_bg_sync_error", "");
      const voiceSetting = await getSetting("voice_enabled");
      const voiceOn = voiceSetting !== "false";
      for (const alert of res.alerts || []) {
        if (speakSafetyAlert(alert.ref_id, alert.spoken_text, voiceOn)) {
          await sendHazardNotification("SafeRoute AI Hazard Alert", alert.spoken_text);
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network/telemetry failure in background task";
      await setSetting("last_bg_sync_error", msg);
      await recordDiagnosticEvent("bg_task", "BG_TELEMETRY_FAILED", msg);
    }
  });
}
