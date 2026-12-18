import React from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Card, EmptyState, RiskBadge } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { COLORS, SPACING } from "../src/theme/tokens";

export default function RouteRiskDetailsScreen() {
  const router = useRouter();
  const { routeAnalysis, selectedRouteId } = useApp();

  const route =
    (routeAnalysis?.routes || []).find((r: any) => r.route_id === selectedRouteId) ||
    routeAnalysis?.routes?.[0];
  const segments: any[] = route?.segments || [];

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.title}>Segment-by-Segment Risk Details</Text>
      <Text style={styles.sub}>
        {segments.length} ordered slices • Tap any OSM segment to view ML + SHAP safety profile
      </Text>

      {segments.length === 0 ? (
        <Card>
          <EmptyState icon="map" title="No route selected" message="Plan a route first to inspect segments." />
        </Card>
      ) : (
        <View style={{ gap: 10 }}>
          {segments.map((seg, idx) => (
            <TouchableOpacity
              key={`${seg.segment_id}-${idx}`}
              disabled={String(seg.segment_id).startsWith("ROUTE-SLICE")}
              onPress={() => router.push(`/segment/${encodeURIComponent(seg.segment_id)}`)}
            >
              <Card style={{ gap: 6 }}>
                <View style={styles.row}>
                  <Text style={styles.segName} numberOfLines={1}>
                    #{idx + 1} {seg.name || seg.segment_id}
                  </Text>
                  <RiskBadge tier={seg.final_risk_tier} compact />
                </View>
                <Text style={styles.meta}>
                  {Math.round(seg.length_m)} m • Geometry: {seg.road_geometry || "unknown"} • Confidence:{" "}
                  {seg.data_confidence}
                </Text>
                {seg.speed_advisory?.advisory_text ? (
                  <Text style={styles.advice}>{seg.speed_advisory.advisory_text}</Text>
                ) : null}
                {(seg.precautions || []).map((p: string, i: number) => (
                  <Text key={i} style={styles.prec}>
                    • {p}
                  </Text>
                ))}
              </Card>
            </TouchableOpacity>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 10 },
  title: { color: COLORS.textOnDark, fontSize: 20, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 12, marginBottom: 4 },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  segName: { color: COLORS.textOnDark, fontSize: 14, fontWeight: "800", flex: 1 },
  meta: { color: COLORS.textMutedOnDark, fontSize: 11 },
  advice: { color: COLORS.icyBlue, fontSize: 12, lineHeight: 17 },
  prec: { color: COLORS.electricLime, fontSize: 12, lineHeight: 17 },
});
