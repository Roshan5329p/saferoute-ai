import React, { useCallback, useEffect, useState } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { SafeRouteMap } from "../../src/components/SafeRouteMap";
import { DEMO_CORRIDOR_CENTER, useApp } from "../../src/context/AppContext";
import { recordDiagnosticEvent } from "../../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../../src/theme/tokens";

export default function MapTabScreen() {
  const router = useRouter();
  const {
    currentLocation,
    demoMode,
    refreshCurrentLocation,
    vehicleCategory,
    routeAnalysis,
    selectedRouteId,
    setIsOffline,
  } = useApp();

  const [segmentsGeoJson, setSegmentsGeoJson] = useState<any | null>(null);
  const [hazards, setHazards] = useState<any[]>([]);

  const loadMapOverlay = useCallback(async () => {
    const loc = currentLocation || (demoMode ? DEMO_CORRIDOR_CENTER : null);
    if (!loc) return;
    try {
      const [segs, hzs] = await Promise.all([
        api.getRoadSegments(loc.lat, loc.lon, 2500),
        api.getNearbyHazards(loc.lat, loc.lon, 3500),
      ]);
      setSegmentsGeoJson(segs);
      setHazards(hzs.hazards || []);
      setIsOffline(false);
    } catch (err) {
      setIsOffline(true);
      await recordDiagnosticEvent("map_tab", "MAP_OVERLAY_OFFLINE", err instanceof Error ? err.message : "Failed");
    }
  }, [currentLocation, demoMode, setIsOffline]);

  useEffect(() => {
    loadMapOverlay();
  }, [loadMapOverlay]);

  return (
    <View style={styles.screen}>
      <SafeRouteMap
        currentLocation={currentLocation}
        roadSegmentsGeoJson={segmentsGeoJson}
        routes={routeAnalysis?.routes}
        selectedRouteId={selectedRouteId}
        hazards={hazards
          .filter((h) => h.location?.coordinates?.length >= 2)
          .map((h) => ({
            report_id: h.report_id,
            category: h.category,
            status: h.status,
            lat: h.location.coordinates[1],
            lon: h.location.coordinates[0],
          }))}
        zoom={13.5}
        onSelectSegment={(sid) => router.push(`/segment/${encodeURIComponent(sid)}`)}
        style={styles.fullMap}
      />

      <SafeAreaView pointerEvents="box-none" style={styles.overlayTop}>
        <TouchableOpacity style={styles.searchPill} onPress={() => router.push("/search")}>
          <Ionicons name="search" size={18} color={COLORS.deepTeal} />
          <Text style={styles.searchText}>Search destination or tap segment...</Text>
        </TouchableOpacity>

        <View style={styles.chipsRow}>
          <TouchableOpacity style={styles.infoChip} onPress={() => router.push("/vehicle-select")}>
            <Ionicons name="car" size={14} color={COLORS.electricLime} />
            <Text style={styles.infoChipText}>{vehicleCategory.replace("_", " ").toUpperCase()}</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.infoChip} onPress={loadMapOverlay}>
            <Ionicons name="refresh" size={14} color={COLORS.icyBlue} />
            <Text style={styles.infoChipText}>Refresh Layer</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>

      <View style={styles.overlayBottom}>
        <TouchableOpacity
          style={styles.fab}
          onPress={async () => {
            await refreshCurrentLocation();
            await loadMapOverlay();
          }}
        >
          <Ionicons name="locate" size={22} color={COLORS.deepTeal} />
        </TouchableOpacity>

        <TouchableOpacity style={styles.reportFab} onPress={() => router.push("/report-hazard")}>
          <Ionicons name="warning" size={18} color={COLORS.deepTeal} />
          <Text style={styles.reportFabText}>Report Hazard</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  fullMap: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0 },
  overlayTop: { paddingHorizontal: SPACING.md, paddingTop: 8, gap: 8 },
  searchPill: {
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.md,
    paddingHorizontal: 14,
    paddingVertical: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  searchText: { color: COLORS.deepTeal, fontSize: 14, fontWeight: "800", flex: 1 },
  chipsRow: { flexDirection: "row", gap: 8 },
  infoChip: {
    backgroundColor: "rgba(16,47,54,0.92)",
    borderColor: COLORS.deepTealBorder,
    borderWidth: 1,
    borderRadius: RADII.pill,
    paddingHorizontal: 12,
    paddingVertical: 6,
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  infoChipText: { color: COLORS.textOnDark, fontSize: 11, fontWeight: "800" },
  overlayBottom: {
    position: "absolute",
    right: SPACING.md,
    bottom: 18,
    alignItems: "flex-end",
    gap: 10,
  },
  fab: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: COLORS.icyBlue,
    alignItems: "center",
    justifyContent: "center",
  },
  reportFab: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.pill,
    paddingHorizontal: 14,
    paddingVertical: 11,
  },
  reportFabText: { color: COLORS.deepTeal, fontSize: 13, fontWeight: "800" },
});
