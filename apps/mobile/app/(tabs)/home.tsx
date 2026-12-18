import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { SafeRouteMap } from "../../src/components/SafeRouteMap";
import {
  Card,
  EmptyState,
  OfflineBanner,
  PrimaryButton,
  RiskBadge,
  SecondaryButton,
  SectionHeader,
} from "../../src/components/ui";
import { DEMO_CORRIDOR_CENTER, useApp } from "../../src/context/AppContext";
import { getLatestCachedHazards, recordDiagnosticEvent, saveCachedHazards } from "../../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../../src/theme/tokens";

export default function HomeScreen() {
  const router = useRouter();
  const {
    user,
    vehicleCategory,
    currentLocation,
    locationStatus,
    demoMode,
    setDemoMode,
    refreshCurrentLocation,
    isOffline,
    setIsOffline,
    queuedReportCount,
    routeAnalysis,
  } = useApp();

  const [hazards, setHazards] = useState<any[]>([]);
  const [segmentsGeoJson, setSegmentsGeoJson] = useState<any | null>(null);
  const [cacheTimestamp, setCacheTimestamp] = useState<string | null>(null);
  const [cacheIsStale, setCacheIsStale] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const loadNearby = useCallback(async () => {
    const loc = (await refreshCurrentLocation()) || currentLocation || (demoMode ? DEMO_CORRIDOR_CENTER : null);
    if (!loc) {
      return;
    }
    try {
      const [hzRes, segRes] = await Promise.all([
        api.getNearbyHazards(loc.lat, loc.lon, 3000),
        api.getRoadSegments(loc.lat, loc.lon, 1500),
      ]);
      setHazards(hzRes.hazards || []);
      setSegmentsGeoJson(segRes);
      setIsOffline(false);
      setCacheIsStale(false);
      await saveCachedHazards("home_nearby", hzRes);
    } catch (err) {
      setIsOffline(true);
      await recordDiagnosticEvent(
        "home",
        "NEARBY_FETCH_FAILED",
        err instanceof Error ? err.message : "Failed to load nearby hazards"
      );
      const cached = await getLatestCachedHazards();
      if (cached) {
        setHazards(cached.payload.hazards || []);
        setCacheTimestamp(cached.updated_at_utc);
        setCacheIsStale(cached.isStale);
      }
    }
  }, [currentLocation, demoMode, refreshCurrentLocation, setIsOffline]);

  useEffect(() => {
    loadNearby();
  }, [loadNearby]);

  const onRefresh = async () => {
    setRefreshing(true);
    await loadNearby();
    setRefreshing(false);
  };

  const gpsText = currentLocation
    ? `${locationStatus === "demo" ? "DEMO CORRIDOR: " : "GPS: "}${currentLocation.lat.toFixed(4)}, ${currentLocation.lon.toFixed(4)}`
    : locationStatus === "denied"
      ? "Location permission denied"
      : locationStatus === "gps_unavailable"
        ? "GPS fix unavailable"
        : "Waiting for GPS permission or Demo Mode";

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={COLORS.electricLime} />}
    >
      <OfflineBanner isOffline={isOffline} lastUpdatedUtc={cacheTimestamp} queuedCount={queuedReportCount} />

      {cacheIsStale ? (
        <Card variant="ice" style={{ paddingVertical: 10 }}>
          <Text style={{ color: COLORS.deepTeal, fontSize: 12, fontWeight: "800" }}>
            Cached hazard data is older than 6 hours (stale). Reconnect before relying on hazard status.
          </Text>
        </Card>
      ) : null}

      <View style={styles.headerRow}>
        <View style={{ flex: 1 }}>
          <Text style={styles.greeting}>
            {user ? `Hello, ${user.full_name.split(" ")[0]}` : "SafeRoute Intelligence"}
          </Text>
          <Text style={styles.coords}>{gpsText}</Text>
        </View>
        <TouchableOpacity style={styles.vehiclePill} onPress={() => router.push("/vehicle-select")}>
          <Ionicons
            name={vehicleCategory === "two_wheeler" ? "bicycle" : vehicleCategory === "heavy_vehicle" ? "bus" : "car-sport"}
            size={16}
            color={COLORS.deepTeal}
          />
          <Text style={styles.vehiclePillText}>{vehicleCategory.replace("_", " ").toUpperCase()}</Text>
        </TouchableOpacity>
      </View>

      {!currentLocation ? (
        <Card style={{ gap: 8 }}>
          <Text style={{ color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" }}>
            No GPS position active. Grant location permission or enable Tamil Nadu Demo Mode to preview pre-ingested corridors.
          </Text>
          <View style={{ flexDirection: "row", gap: 8 }}>
            <SecondaryButton title="Retry GPS" icon="locate" onPress={loadNearby} style={{ flex: 1 }} />
            <SecondaryButton
              title="Enable Demo Mode"
              icon="map"
              onPress={async () => {
                await setDemoMode(true);
              }}
              style={{ flex: 1 }}
            />
          </View>
        </Card>
      ) : null}

      {/* Electric Lime Destination Search Bar */}
      <TouchableOpacity activeOpacity={0.9} style={styles.searchBar} onPress={() => router.push("/search")}>
        <Ionicons name="search" size={20} color={COLORS.deepTeal} />
        <Text style={styles.searchPlaceholder}>Where are you riding? Search destination...</Text>
        <View style={styles.searchGo}>
          <Ionicons name="navigate" size={16} color={COLORS.electricLime} />
        </View>
      </TouchableOpacity>

      {/* Interactive Map Preview */}
      <View style={styles.mapPreviewWrap}>
        <SafeRouteMap
          currentLocation={currentLocation}
          roadSegmentsGeoJson={segmentsGeoJson}
          hazards={hazards
            .filter((h) => h.location?.coordinates?.length >= 2)
            .map((h) => ({
              report_id: h.report_id,
              category: h.category,
              status: h.status,
              lat: h.location.coordinates[1],
              lon: h.location.coordinates[0],
            }))}
          zoom={13}
          onSelectSegment={(sid) => router.push(`/segment/${encodeURIComponent(sid)}`)}
          style={styles.mapPreview}
        />
        <TouchableOpacity style={styles.expandMapBtn} onPress={() => router.push("/(tabs)/map")}>
          <Ionicons name="expand" size={16} color={COLORS.deepTeal} />
          <Text style={styles.expandMapText}>Full Map</Text>
        </TouchableOpacity>
      </View>

      {/* Quick Actions */}
      <View style={styles.actionsRow}>
        <PrimaryButton
          title={routeAnalysis ? "Resume Route" : "Compare Routes"}
          icon="navigate"
          onPress={() => router.push(routeAnalysis ? "/route-comparison" : "/search")}
          style={{ flex: 1 }}
        />
        <SecondaryButton
          title="Report Hazard"
          icon="warning"
          onPress={() => router.push("/report-hazard")}
          style={{ flex: 1 }}
        />
      </View>

      <SectionHeader
        title="Nearby Road Hazards"
        subtitle="Sanitized safety feed (verified vs unverified reports)"
        right={
          <TouchableOpacity onPress={() => router.push("/(tabs)/alerts")}>
            <Text style={styles.seeAll}>View All</Text>
          </TouchableOpacity>
        }
      />

      {hazards.length === 0 ? (
        <Card>
          <EmptyState
            icon="shield-checkmark"
            title="No active nearby hazards"
            message="Tap any mapped corridor segment to inspect road geometry, weather, and experimental ML severity context."
          />
        </Card>
      ) : (
        <View style={{ gap: 10 }}>
          {hazards.slice(0, 5).map((hz) => (
            <Card key={hz.report_id} style={styles.hzCard}>
              <View style={styles.hzTop}>
                <Text style={styles.hzCat}>{String(hz.category).replace(/_/g, " ").toUpperCase()}</Text>
                <RiskBadge tier={hz.status === "verified" ? "HIGH" : "MEDIUM"} compact />
              </View>
              <Text style={styles.hzDesc}>
                {hz.description || `${hz.trust_label || "Community report"} • Freshness: ${hz.freshness_status || "unknown"}`}
              </Text>
              <View style={styles.hzMetaRow}>
                <Text style={styles.hzMeta}>
                  {hz.status === "verified" ? "Verified hazard" : "Unverified community report"}
                </Text>
                {hz.distance_m != null ? <Text style={styles.hzMeta}>{Math.round(hz.distance_m)} m away</Text> : null}
              </View>
            </Card>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 36, gap: 14 },
  headerRow: { flexDirection: "row", alignItems: "center", gap: 10 },
  greeting: { color: COLORS.textOnDark, fontSize: 22, fontWeight: "900" },
  coords: { color: COLORS.textMutedOnDark, fontSize: 12, marginTop: 2 },
  vehiclePill: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: COLORS.icyBlue,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    gap: 6,
  },
  vehiclePillText: { color: COLORS.deepTeal, fontSize: 11, fontWeight: "800" },
  searchBar: {
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.md,
    paddingHorizontal: 14,
    paddingVertical: 13,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  searchPlaceholder: { color: COLORS.deepTeal, fontSize: 14, fontWeight: "700", flex: 1 },
  searchGo: {
    width: 30,
    height: 30,
    borderRadius: 10,
    backgroundColor: COLORS.deepTeal,
    alignItems: "center",
    justifyContent: "center",
  },
  mapPreviewWrap: {
    height: 220,
    borderRadius: RADII.lg,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
  },
  mapPreview: { flex: 1 },
  expandMapBtn: {
    position: "absolute",
    top: 10,
    left: 10,
    backgroundColor: COLORS.warmOffWhite,
    borderRadius: RADII.pill,
    paddingHorizontal: 12,
    paddingVertical: 6,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  expandMapText: { color: COLORS.deepTeal, fontSize: 12, fontWeight: "800" },
  actionsRow: { flexDirection: "row", gap: 10 },
  seeAll: { color: COLORS.electricLime, fontSize: 12, fontWeight: "800" },
  hzCard: { gap: 6 },
  hzTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  hzCat: { color: COLORS.icyBlue, fontSize: 13, fontWeight: "800" },
  hzDesc: { color: COLORS.textOnDark, fontSize: 13, lineHeight: 19 },
  hzMetaRow: { flexDirection: "row", justifyContent: "space-between", marginTop: 2 },
  hzMeta: { color: COLORS.textMutedOnDark, fontSize: 11, fontWeight: "600" },
});
