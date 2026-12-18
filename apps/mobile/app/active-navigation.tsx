import React, { useEffect, useRef, useState } from "react";
import { Alert, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import * as Location from "expo-location";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../src/api/client";
import { SafeRouteMap } from "../src/components/SafeRouteMap";
import {
  sendHazardNotification,
  speakSafetyAlert,
  startBackgroundLocationTracking,
  stopBackgroundLocationTracking,
} from "../src/services/locationTask";
import { useApp } from "../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

export default function ActiveNavigationScreen() {
  const router = useRouter();
  const {
    user,
    vehicleCategory,
    currentLocation,
    routeAnalysis,
    selectedRouteId,
    selectedDestination,
    voiceEnabled,
    setVoiceEnabled,
    appendAlerts,
    setLastJourneySummary,
  } = useApp();

  const activeRoute =
    (routeAnalysis?.routes || []).find((r: any) => r.route_id === selectedRouteId) ||
    routeAnalysis?.routes?.[0];

  const [journeyId, setJourneyId] = useState<string | null>(null);
  const [liveLoc, setLiveLoc] = useState(currentLocation || { lat: 12.9915, lon: 80.2337 });
  const [speedKmh, setSpeedKmh] = useState(0);
  const [activeAlert, setActiveAlert] = useState<any | null>(null);
  const [bgActive, setBgActive] = useState(false);
  const [stepIdx, setStepIdx] = useState(0);
  const watcherRef = useRef<Location.LocationSubscription | null>(null);
  const journeyIdRef = useRef<string | null>(null);

  useEffect(() => {
    let mounted = true;

    (async () => {
      const fg = await Location.requestForegroundPermissionsAsync();
      if (fg.status !== "granted") {
        Alert.alert("Location Permission Needed", "Enable location permission in Settings for live GPS navigation.");
        return;
      }

      let jid: string | null = null;
      if (user) {
        try {
          const started = await api.startJourney({
            route_id: activeRoute?.route_id ?? null,
            vehicle_category: vehicleCategory,
            origin_lat: liveLoc.lat,
            origin_lon: liveLoc.lon,
            dest_name: selectedDestination?.name ?? "Destination",
          });
          jid = started.journey_id;
          if (mounted && jid) {
            setJourneyId(jid);
            journeyIdRef.current = jid;
            const bgOk = await startBackgroundLocationTracking(jid);
            setBgActive(bgOk);
          }
        } catch {
          // Allow map + foreground GPS tracking even if backend journey session fails offline
        }
      }

      watcherRef.current = await Location.watchPositionAsync(
        { accuracy: Location.Accuracy.High, timeInterval: 4000, distanceInterval: 15 },
        async (pos) => {
          if (!mounted) return;
          const coords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
          const kmh = Math.max(0, Math.round((pos.coords.speed ?? 0) * 3.6));
          setLiveLoc(coords);
          setSpeedKmh(kmh);

          if (journeyIdRef.current) {
            try {
              const tick = await api.updateJourneyLocation(journeyIdRef.current, {
                lat: coords.lat,
                lon: coords.lon,
                speed_kmh: kmh,
                heading_deg: pos.coords.heading ?? null,
              });
              const alerts = tick.alerts || [];
              if (alerts.length > 0) {
                setActiveAlert(alerts[0]);
                appendAlerts(alerts);
                for (const al of alerts) {
                  if (speakSafetyAlert(al.ref_id, al.spoken_text, voiceEnabled)) {
                    await sendHazardNotification("SafeRoute AI Hazard Alert", al.spoken_text);
                  }
                }
              }
            } catch {
              // Offline fallback
            }
          }
        }
      );
    })();

    return () => {
      mounted = false;
      watcherRef.current?.remove();
      stopBackgroundLocationTracking();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleEndJourney = async () => {
    watcherRef.current?.remove();
    await stopBackgroundLocationTracking();
    if (journeyId) {
      try {
        const summary = await api.endJourney(journeyId);
        setLastJourneySummary(summary);
      } catch {
        setLastJourneySummary({
          dest_name: selectedDestination?.name || "Destination",
          vehicle_category: vehicleCategory,
          distance_traveled_m: activeRoute?.distance_m || 0,
          duration_s: activeRoute?.duration_s || 0,
          alerts_triggered_count: 0,
          unique_hazards_encountered: 0,
        });
      }
    } else {
      setLastJourneySummary({
        dest_name: selectedDestination?.name || "Destination",
        vehicle_category: vehicleCategory,
        distance_traveled_m: activeRoute?.distance_m || 0,
        duration_s: activeRoute?.duration_s || 0,
        alerts_triggered_count: 0,
        unique_hazards_encountered: 0,
      });
    }
    router.replace("/journey-summary");
  };

  const steps = activeRoute?.steps || [];
  const currentStep = steps[stepIdx]?.instruction || "Follow risk-assessed route";
  const distKm = ((activeRoute?.distance_m || 0) / 1000).toFixed(1);
  const etaMin = Math.round((activeRoute?.duration_s || 0) / 60);

  return (
    <View style={styles.screen}>
      <SafeRouteMap
        currentLocation={liveLoc}
        routes={routeAnalysis?.routes}
        selectedRouteId={activeRoute?.route_id}
        zoom={15}
        style={styles.fullMap}
      />

      {/* Minimal Top Navigation Instruction HUD */}
      <SafeAreaView pointerEvents="box-none" style={styles.topHud}>
        <View style={styles.navCard}>
          <Ionicons name="navigate" size={24} color={COLORS.electricLime} />
          <View style={{ flex: 1 }}>
            <Text style={styles.navStep} numberOfLines={2}>
              {currentStep}
            </Text>
            <Text style={styles.navSub}>
              {vehicleCategory.replace("_", " ").toUpperCase()} • {bgActive ? "BG GPS Active" : "FG GPS Active"}
            </Text>
          </View>
          {steps.length > 1 ? (
            <TouchableOpacity onPress={() => setStepIdx((stepIdx + 1) % steps.length)}>
              <Ionicons name="chevron-forward-circle" size={24} color={COLORS.icyBlue} />
            </TouchableOpacity>
          ) : null}
        </View>

        {activeAlert ? (
          <View style={styles.alertBanner}>
            <Ionicons name="warning" size={20} color={COLORS.deepTeal} />
            <View style={{ flex: 1 }}>
              <Text style={styles.alertText}>{activeAlert.spoken_text}</Text>
              {activeAlert.speed_advisory ? (
                <Text style={styles.alertAdvice}>{activeAlert.speed_advisory}</Text>
              ) : null}
            </View>
          </View>
        ) : null}
      </SafeAreaView>

      {/* Clean Bottom Controls */}
      <View style={styles.bottomHud}>
        <View style={styles.statsRow}>
          <View>
            <Text style={styles.statVal}>{distKm} km</Text>
            <Text style={styles.statLabel}>Route Distance</Text>
          </View>
          <View>
            <Text style={styles.statVal}>{etaMin} min</Text>
            <Text style={styles.statLabel}>Est. Time</Text>
          </View>
          <View>
            <Text style={styles.statVal}>{speedKmh} km/h</Text>
            <Text style={styles.statLabel}>GPS Speed</Text>
          </View>
        </View>

        <View style={styles.controlsRow}>
          <TouchableOpacity style={styles.voiceBtn} onPress={() => setVoiceEnabled(!voiceEnabled)}>
            <Ionicons name={voiceEnabled ? "volume-high" : "volume-mute"} size={20} color={COLORS.icyBlue} />
            <Text style={styles.voiceText}>{voiceEnabled ? "Voice On" : "Muted"}</Text>
          </TouchableOpacity>

          <TouchableOpacity style={styles.endBtn} onPress={handleEndJourney}>
            <Ionicons name="stop-circle" size={20} color="#fff" />
            <Text style={styles.endText}>End Journey</Text>
          </TouchableOpacity>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  fullMap: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0 },
  topHud: { paddingHorizontal: SPACING.md, paddingTop: 8, gap: 8 },
  navCard: {
    backgroundColor: "rgba(16,47,54,0.95)",
    borderRadius: RADII.md,
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
    padding: 14,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  navStep: { color: COLORS.textOnDark, fontSize: 16, fontWeight: "900" },
  navSub: { color: COLORS.icyBlue, fontSize: 11, fontWeight: "700", marginTop: 2 },
  alertBanner: {
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.md,
    padding: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  alertText: { color: COLORS.deepTeal, fontSize: 13, fontWeight: "900" },
  alertAdvice: { color: COLORS.deepTeal, fontSize: 11, marginTop: 2 },
  bottomHud: {
    position: "absolute",
    left: SPACING.md,
    right: SPACING.md,
    bottom: 18,
    backgroundColor: "rgba(16,47,54,0.96)",
    borderRadius: RADII.lg,
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
    padding: 14,
    gap: 12,
  },
  statsRow: { flexDirection: "row", justifyContent: "space-between" },
  statVal: { color: COLORS.electricLime, fontSize: 17, fontWeight: "900" },
  statLabel: { color: COLORS.textMutedOnDark, fontSize: 11 },
  controlsRow: { flexDirection: "row", gap: 10 },
  voiceBtn: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
    borderRadius: RADII.md,
    paddingVertical: 12,
  },
  voiceText: { color: COLORS.icyBlue, fontSize: 13, fontWeight: "800" },
  endBtn: {
    flex: 1.4,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    backgroundColor: COLORS.riskHigh,
    borderRadius: RADII.md,
    paddingVertical: 12,
  },
  endText: { color: "#fff", fontSize: 14, fontWeight: "900" },
});
