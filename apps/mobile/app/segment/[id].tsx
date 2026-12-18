import React, { useCallback, useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { api } from "../../src/api/client";
import { Card, LoadingSkeleton, OfflineBanner, RiskBadge, SectionHeader } from "../../src/components/ui";
import { useApp } from "../../src/context/AppContext";
import { getCachedSegmentProfile, saveCachedSegmentProfile } from "../../src/storage/offlineCache";
import { COLORS, SPACING } from "../../src/theme/tokens";

export default function SegmentSafetyProfileScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { vehicleCategory, isOffline, setIsOffline } = useApp();
  const [profile, setProfile] = useState<any | null>(null);
  const [cacheTimestamp, setCacheTimestamp] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProfile = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSegmentProfile(String(id), vehicleCategory);
      setProfile(res);
      setIsOffline(false);
      await saveCachedSegmentProfile(`${id}_${vehicleCategory}`, res);
    } catch (err: any) {
      setIsOffline(true);
      const cached = await getCachedSegmentProfile(`${id}_${vehicleCategory}`);
      if (cached) {
        setProfile(cached.payload);
        setCacheTimestamp(cached.updated_at_utc);
      } else {
        setError(err.message || "Segment profile unavailable offline.");
      }
    } finally {
      setLoading(false);
    }
  }, [id, setIsOffline, vehicleCategory]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  if (loading) {
    return (
      <View style={styles.screen}>
        <LoadingSkeleton label="Loading ML, geometry, weather & hazard profile..." />
      </View>
    );
  }

  if (error || !profile) {
    return (
      <View style={[styles.screen, { padding: SPACING.md }]}>
        <Card>
          <Text style={{ color: COLORS.riskHigh, fontWeight: "700" }}>{error || "Segment not found."}</Text>
        </Card>
      </View>
    );
  }

  const seg = profile.segment || {};
  const ml = profile.ml_prediction || {};
  const ctx = profile.contextual_assessment || {};

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <OfflineBanner isOffline={isOffline} lastUpdatedUtc={cacheTimestamp} />

      <Card style={{ gap: 8 }}>
        <View style={styles.row}>
          <View style={{ flex: 1 }}>
            <Text style={styles.title}>{seg.name || seg.segment_id}</Text>
            <Text style={styles.sub}>
              {seg.highway_class || "road"} • {seg.segment_id} • Vehicle: {profile.selected_vehicle}
            </Text>
          </View>
          <RiskBadge tier={profile.final_risk_tier} />
        </View>
        <Text style={styles.meta}>
          Confidence: {String(profile.data_confidence).toUpperCase()} • Updated:{" "}
          {new Date(profile.last_updated_utc).toLocaleString()}
        </Text>
      </Card>

      {/* Road Conditions & Geometry */}
      <SectionHeader title="Road Geometry & Conditions" />
      <Card style={{ gap: 5 }}>
        <Text style={styles.item}>Geometry: {seg.road_geometry || "Unknown"}</Text>
        <Text style={styles.item}>Surface: {seg.surface || "Not tagged in OSM"}</Text>
        <Text style={styles.item}>Lanes / Feature: {seg.road_feature || "Not tagged"}</Text>
        <Text style={styles.item}>
          Width: {seg.width_m ? `${seg.width_m} m` : "Not tagged"} • Bridge: {seg.is_bridge ? "Yes" : "No"}
        </Text>
        <Text style={styles.advice}>{profile.speed_advisory?.advisory_text}</Text>
      </Card>

      {/* ML Prediction + SHAP */}
      <SectionHeader title="AI/ML Severity Assessment" subtitle={`Model: ${ml.model_version}`} />
      <Card style={{ gap: 6 }}>
        <View style={styles.row}>
          <Text style={styles.item}>ML Output Tier</Text>
          <RiskBadge tier={ml.ml_risk_tier || "UNKNOWN"} compact />
        </View>
        {ml.status === "INSUFFICIENT_DATA" ? (
          <Text style={styles.muted}>{(ml.insufficient_reasons || []).join(" ")}</Text>
        ) : (
          (ml.top_explanations || []).map((exp: any, idx: number) => (
            <Text key={idx} style={styles.shapLine}>
              • {exp.human_readable}
            </Text>
          ))
        )}
        {ml.auxiliary_speed_severity ? (
          <View style={styles.auxBox}>
            <Text style={styles.auxTitle}>
              UK STATS19 Auxiliary Speed Benchmark ({ml.auxiliary_speed_severity.predicted_tier})
            </Text>
            <Text style={styles.auxSub}>{ml.auxiliary_speed_severity.disclaimer}</Text>
          </View>
        ) : null}
      </Card>

      {/* Rule-Based Contextual & Weather */}
      <SectionHeader title="Rule-Based Contextual & Weather" />
      <Card style={{ gap: 6 }}>
        <Text style={styles.item}>
          Weather:{" "}
          {ctx.weather?.status === "ok"
            ? `${ctx.weather.canonical_weather} (${ctx.weather.temperature_c}°C, surface: ${ctx.weather.road_surface})`
            : "Live weather unavailable"}
        </Text>
        {(ctx.adjustments || []).map((adj: any, idx: number) => (
          <Text key={idx} style={styles.warnLine}>
            • {adj.detail}
          </Text>
        ))}
        {(ctx.recommended_precautions || []).map((p: string, idx: number) => (
          <Text key={idx} style={styles.limeLine}>
            → {p}
          </Text>
        ))}
      </Card>

      {/* Hazards & Provenance */}
      <SectionHeader title="Community Hazards & Evidence Sources" />
      <Card style={{ gap: 6 }}>
        <Text style={styles.item}>Verified Hazards: {(profile.verified_hazards || []).length}</Text>
        <Text style={styles.item}>Unverified Community Reports: {(profile.unverified_reports || []).length}</Text>
        <Text style={styles.muted}>Sources: {(profile.evidence_sources || []).join(", ")}</Text>
      </Card>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 12 },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  title: { color: COLORS.textOnDark, fontSize: 19, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 12, marginTop: 2 },
  meta: { color: COLORS.textMutedOnDark, fontSize: 11 },
  item: { color: COLORS.textOnDark, fontSize: 13, fontWeight: "700" },
  muted: { color: COLORS.textMutedOnDark, fontSize: 12, lineHeight: 17 },
  advice: { color: COLORS.icyBlue, fontSize: 12, marginTop: 4, lineHeight: 18 },
  shapLine: { color: COLORS.softLavender, fontSize: 12, lineHeight: 18 },
  warnLine: { color: COLORS.riskMedium, fontSize: 12, lineHeight: 18 },
  limeLine: { color: COLORS.electricLime, fontSize: 12, fontWeight: "700", lineHeight: 18 },
  auxBox: {
    marginTop: 6,
    padding: 10,
    borderRadius: 10,
    backgroundColor: "rgba(201,155,250,0.12)",
    borderWidth: 1,
    borderColor: COLORS.softLavender,
  },
  auxTitle: { color: COLORS.softLavender, fontSize: 12, fontWeight: "800" },
  auxSub: { color: COLORS.textMutedOnDark, fontSize: 11, marginTop: 2 },
});
