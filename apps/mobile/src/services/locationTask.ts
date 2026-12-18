import * as Location from "expo-location";
import * as Notifications from "expo-notifications";
import * as Speech from "expo-speech";
import * as TaskManager from "expo-task-manager";
import { Platform } from "react-native";
import { api } from "../api/client";
import { getSetting, setSetting } from "../storage/offlineCache";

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

let _lastSpokenMap: Record<string, number> = {};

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
  } catch {
    // Ignore on platforms where notifications are not granted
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
    } catch {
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
  } catch {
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

export async function startBackgroundLocationTracking(journeyId: string): Promise<boolean> {
  await setSetting("active_bg_journey_id", journeyId);
  const bg = await Location.getBackgroundPermissionsAsync();
  if (bg.status !== "granted") {
    return false;
  }
  const alreadyStarted = await Location.hasStartedLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
  if (alreadyStarted) {
    return true;
  }
  await Location.startLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK, {
    accuracy: Location.Accuracy.High,
    timeInterval: 5000,
    distanceInterval: 30,
    foregroundService: {
      notificationTitle: "SafeRoute AI Active Navigation",
      notificationBody: "Monitoring upcoming curves and road hazards.",
      notificationColor: "#102F36",
    },
  });
  return true;
}

export async function stopBackgroundLocationTracking(): Promise<void> {
  await setSetting("active_bg_journey_id", "");
  try {
    const started = await Location.hasStartedLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
    if (started) {
      await Location.stopLocationUpdatesAsync(SAFEROUTE_BG_LOCATION_TASK);
    }
  } catch {
    // Ignore when task is not registered
  }
}

// Register background task handler cleanly at module scope
if (!TaskManager.isTaskDefined(SAFEROUTE_BG_LOCATION_TASK)) {
  TaskManager.defineTask(SAFEROUTE_BG_LOCATION_TASK, async ({ data, error }) => {
    if (error || !data) return;
    const { locations } = data as { locations?: Location.LocationObject[] };
    const latest = locations && locations[locations.length - 1];
    if (!latest) return;

    const journeyId = await getSetting("active_bg_journey_id");
    if (!journeyId) return;

    try {
      const speedKmh = Math.max(0, (latest.coords.speed ?? 0) * 3.6);
      const res = await api.updateJourneyLocation(journeyId, {
        lat: latest.coords.latitude,
        lon: latest.coords.longitude,
        speed_kmh: speedKmh,
        heading_deg: latest.coords.heading ?? null,
      });
      const voiceSetting = await getSetting("voice_enabled");
      const voiceOn = voiceSetting !== "false";
      for (const alert of res.alerts || []) {
        if (speakSafetyAlert(alert.ref_id, alert.spoken_text, voiceOn)) {
          await sendHazardNotification("SafeRoute AI Hazard Alert", alert.spoken_text);
        }
      }
    } catch {
      // Network might be temporarily offline in rural area; foreground screen shows offline state
    }
  });
}
