import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { api } from "../../src/api/client";
import { Card, EmptyState, PrimaryButton, RiskBadge, SectionHeader } from "../../src/components/ui";
import { useApp } from "../../src/context/AppContext";
import { COLORS, SPACING } from "../../src/theme/tokens";

export default function HazardAlertsScreen() {
  const router = useRouter();
  const { alertLog, currentLocation } = useApp();
  const [nearby, setNearby] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const loc = currentLocation || { lat: 12.9915, lon: 80.2337 };
    try {
      const res = await api.getNearbyHazards(loc.lat, loc.lon, 5000);
      setNearby(res.hazards || []);
    } catch {
      // Preserve existing state offline
    }
  }, [currentLocation]);

  useEffect(() => {
    load();
  }, [load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={COLORS.electricLime} />}
    >
      <PrimaryButton title="Report New Hazard" icon="warning" onPress={() => router.push("/report-hazard")} />

      <SectionHeader title="Live Spoken Alerts Log" subtitle="Triggered during active navigation" />
      {alertLog.length === 0 ? (
        <Card>
          <EmptyState
            icon="volume-high"
            title="No active alerts triggered yet"
            message="Start navigation on a route to receive hands-free voice warnings ahead of curves and hazards."
          />
        </Card>
      ) : (
        <View style={{ gap: 8 }}>
          {alertLog.map((a) => (
            <Card key={a.alert_id} style={{ gap: 5 }}>
              <View style={styles.row}>
                <Text style={styles.cat}>{a.category.replace(/_/g, " ").toUpperCase()}</Text>
                <RiskBadge tier={a.is_verified ? "HIGH" : "MEDIUM"} compact />
              </View>
              <Text style={styles.body}>{a.spoken_text}</Text>
              <Text style={styles.meta}>{new Date(a.triggered_at_utc).toLocaleTimeString()}</Text>
            </Card>
          ))}
        </View>
      )}

      <SectionHeader title="Nearby Hazards (5 km)" subtitle="Clearly distinguishing verified vs unverified" />
      {nearby.length === 0 ? (
        <Card>
          <EmptyState icon="shield" title="Clear radius" message="No reported hazards within 5 km." />
        </Card>
      ) : (
        <View style={{ gap: 8 }}>
          {nearby.map((hz) => (
            <Card key={hz.report_id} style={{ gap: 5 }}>
              <View style={styles.row}>
                <Text style={styles.cat}>{String(hz.category).replace(/_/g, " ").toUpperCase()}</Text>
                <RiskBadge tier={hz.status === "verified" ? "HIGH" : "MEDIUM"} compact />
              </View>
              <Text style={styles.body}>{hz.description}</Text>
              <Text style={styles.meta}>
                {hz.status === "verified" ? "Verified hazard" : "Unverified community report"} •{" "}
                {hz.distance_m != null ? `${Math.round(hz.distance_m)} m` : ""}
              </Text>
            </Card>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 36, gap: 12 },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  cat: { color: COLORS.icyBlue, fontSize: 13, fontWeight: "800" },
  body: { color: COLORS.textOnDark, fontSize: 13, lineHeight: 19 },
  meta: { color: COLORS.textMutedOnDark, fontSize: 11 },
});
