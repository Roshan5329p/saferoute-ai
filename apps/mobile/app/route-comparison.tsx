import React, { useCallback, useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../src/api/client";
import { SafeRouteMap } from "../src/components/SafeRouteMap";
import {
  Card,
  LoadingSkeleton,
  OfflineBanner,
  PrimaryButton,
  RiskBadge,
  SecondaryButton,
} from "../src/components/ui";
import { DEMO_CORRIDOR_CENTER, useApp } from "../src/context/AppContext";
import { getLatestCachedRoute, recordDiagnosticEvent, saveCachedRoute } from "../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

export default function RouteComparisonScreen() {
  const router = useRouter();
  const {
    currentLocation,
    demoMode,
    vehicleCategory,
    activeVehicle,
    selectedDestination,
    routeAnalysis,
    setRouteAnalysis,
    selectedRouteId,
    setSelectedRouteId,
    isOffline,
    setIsOffline,
  } = useApp();

  const [loading, setLoading] = useState(false);
  const [cacheTimestamp, setCacheTimestamp] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const runAnalysis = useCallback(async () => {
    const dest = selectedDestination || (demoMode ? { name: "Kelambakkam", lat: 12.805, lon: 80.223 } : null);
    const orig = currentLocation || (demoMode ? DEMO_CORRIDOR_CENTER : null);
    if (!orig || !dest) {
      setErrorMsg("GPS origin or destination missing. Grant location permission, select a destination, or enable Demo Mode in Settings.");
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await api.analyzeRoutes({
        origin_lat: orig.lat,
        origin_lon: orig.lon,
        dest_lat: dest.lat,
        dest_lon: dest.lon,
        vehicle_category: vehicleCategory,
        height_m: activeVehicle?.height_m ?? null,
        weight_tons: activeVehicle?.weight_tons ?? null,
        width_m: activeVehicle?.width_m ?? null,
      });
      setRouteAnalysis(res);
      setSelectedRouteId(res.recommended_route_id || res.routes?.[0]?.route_id || null);
      setIsOffline(false);
      await saveCachedRoute(`latest_${vehicleCategory}`, res);
    } catch (err: any) {
      setIsOffline(true);
      await recordDiagnosticEvent("route_comparison", "ANALYZE_OFFLINE", err.message || "Route analyze failed");
      const cached = await getLatestCachedRoute();
      if (cached && !cached.isStale) {
        setRouteAnalysis(cached.payload);
        setSelectedRouteId(cached.payload.recommended_route_id || cached.payload.routes?.[0]?.route_id || null);
        setCacheTimestamp(cached.updated_at_utc);
      } else {
        setErrorMsg(cached?.isStale ? "Cached route is stale (>24h). Reconnect to analyze live routes." : err.message || "Could not analyze routes.");
      }
    } finally {
      setLoading(false);
    }
  }, [activeVehicle, currentLocation, demoMode, selectedDestination, setIsOffline, setRouteAnalysis, setSelectedRouteId, vehicleCategory]);

  useEffect(() => {
    runAnalysis();
  }, [runAnalysis]);

  const activeRoute =
    (routeAnalysis?.routes || []).find((r: any) => r.route_id === selectedRouteId) ||
    routeAnalysis?.routes?.[0];

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <OfflineBanner isOffline={isOffline} lastUpdatedUtc={cacheTimestamp} />

      <View style={styles.header}>
        <Text style={styles.destTitle}>To: {selectedDestination?.name || "Kelambakkam"}</Text>
        <Text style={styles.sub}>Vehicle: {vehicleCategory.replace("_", " ").toUpperCase()}</Text>
      </View>

      <View style={styles.mapWrap}>
        <SafeRouteMap
          currentLocation={currentLocation}
          routes={routeAnalysis?.routes}
          selectedRouteId={selectedRouteId}
          onSelectSegment={(sid) => router.push(`/segment/${encodeURIComponent(sid)}`)}
          style={{ flex: 1 }}
        />
      </View>

      {loading ? <LoadingSkeleton label="Analyzing segments, curvature, weather & ML severity..." /> : null}
      {errorMsg ? (
        <Card>
          <Text style={{ color: COLORS.riskHigh, fontWeight: "700" }}>{errorMsg}</Text>
        </Card>
      ) : null}

      {routeAnalysis?.tradeoff_explanation ? (
        <Card variant="ice" style={{ gap: 6 }}>
          <View style={styles.row}>
            <Ionicons name="analytics" size={18} color={COLORS.deepTeal} />
            <Text style={styles.tradeoffTitle}>Safety Trade-Off Analysis</Text>
          </View>
          <Text style={styles.tradeoffText}>{routeAnalysis.tradeoff_explanation}</Text>
        </Card>
      ) : null}

      <View style={{ gap: 10 }}>
        {(routeAnalysis?.routes || []).map((rt: any) => {
          const isSelected = rt.route_id === selectedRouteId;
          const isRecommended = rt.route_id === routeAnalysis?.recommended_route_id;
          const exp = rt.exposure_breakdown_m || {};
          return (
            <TouchableOpacity key={rt.route_id} activeOpacity={0.85} onPress={() => setSelectedRouteId(rt.route_id)}>
              <Card style={isSelected ? { ...styles.rtCard, ...styles.rtCardActive } : styles.rtCard}>
                <View style={styles.rtTop}>
                  <Text style={styles.rtTitle}>
                    Route {rt.alternative_index + 1} {isRecommended ? "• RECOMMENDED" : ""}
                  </Text>
                  <RiskBadge
                    tier={
                      rt.route_risk_label === "LOW" || rt.route_risk_label === "MEDIUM" || rt.route_risk_label === "HIGH"
                        ? rt.route_risk_label
                        : "HIGH"
                    }
                    compact
                  />
                </View>

                <Text style={styles.rtMetrics}>
                  {(rt.distance_m / 1000).toFixed(1)} km • {Math.round(rt.duration_s / 60)} min • Risk Score{" "}
                  {rt.composite_risk_score}/100
                </Text>

                {!rt.vehicle_compatible ? (
                  <Text style={styles.prohibited}>
                    PROHIBITED / UNSUITABLE FOR {vehicleCategory.replace("_", " ").toUpperCase()}
                  </Text>
                ) : null}

                <Text style={styles.exposure}>
                  Exposure: High {(Number(exp.high_risk_m || 0) / 1000).toFixed(1)}km • Med{" "}
                  {(Number(exp.medium_risk_m || 0) / 1000).toFixed(1)}km • Low{" "}
                  {(Number(exp.low_risk_m || 0) / 1000).toFixed(1)}km • Coverage {rt.known_coverage_pct}%
                </Text>
              </Card>
            </TouchableOpacity>
          );
        })}
      </View>

      {activeRoute ? (
        <View style={{ gap: 10, marginTop: 4 }}>
          <SecondaryButton
            title="Inspect Segment-by-Segment Risk Details"
            icon="list"
            onPress={() => router.push("/route-risk-details")}
          />
          <PrimaryButton
            title={activeRoute.vehicle_compatible ? "Start Safe Navigation" : "Route Prohibited for Vehicle"}
            icon="navigate"
            disabled={!activeRoute.vehicle_compatible}
            onPress={() => router.push("/active-navigation")}
          />
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 12 },
  header: { gap: 2 },
  destTitle: { color: COLORS.textOnDark, fontSize: 20, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
  mapWrap: { height: 220, borderRadius: RADII.lg, overflow: "hidden", borderWidth: 1, borderColor: COLORS.deepTealBorder },
  row: { flexDirection: "row", alignItems: "center", gap: 6 },
  tradeoffTitle: { color: COLORS.deepTeal, fontSize: 14, fontWeight: "900" },
  tradeoffText: { color: COLORS.deepTeal, fontSize: 13, lineHeight: 19 },
  rtCard: { gap: 6, borderWidth: 1.5 },
  rtCardActive: { borderColor: COLORS.electricLime, backgroundColor: "#143B44" },
  rtTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  rtTitle: { color: COLORS.electricLime, fontSize: 13, fontWeight: "900" },
  rtMetrics: { color: COLORS.textOnDark, fontSize: 15, fontWeight: "800" },
  prohibited: { color: COLORS.riskHigh, fontSize: 12, fontWeight: "900" },
  exposure: { color: COLORS.textMutedOnDark, fontSize: 11, lineHeight: 16 },
});
