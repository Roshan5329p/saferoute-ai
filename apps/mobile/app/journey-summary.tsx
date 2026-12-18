import React from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { Card, PrimaryButton, SecondaryButton } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { COLORS, SPACING } from "../src/theme/tokens";

export default function JourneySummaryScreen() {
  const router = useRouter();
  const { lastJourneySummary } = useApp();
  const s = lastJourneySummary || {};

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.hero}>
        <View style={styles.badge}>
          <Ionicons name="checkmark-done" size={38} color={COLORS.deepTeal} />
        </View>
        <Text style={styles.title}>Journey Completed</Text>
        <Text style={styles.sub}>{s.dest_name || "Destination Reached"}</Text>
      </View>

      <Card style={styles.grid}>
        <View style={styles.statBox}>
          <Text style={styles.val}>{(Number(s.distance_traveled_m || 0) / 1000).toFixed(2)} km</Text>
          <Text style={styles.lbl}>Distance Traveled</Text>
        </View>
        <View style={styles.statBox}>
          <Text style={styles.val}>{Math.round(Number(s.duration_s || 0) / 60)} min</Text>
          <Text style={styles.lbl}>Duration</Text>
        </View>
        <View style={styles.statBox}>
          <Text style={styles.val}>{s.alerts_triggered_count ?? 0}</Text>
          <Text style={styles.lbl}>Voice Alerts</Text>
        </View>
        <View style={styles.statBox}>
          <Text style={styles.val}>{s.unique_hazards_encountered ?? 0}</Text>
          <Text style={styles.lbl}>Hazards Encountered</Text>
        </View>
      </Card>

      <PrimaryButton title="Back to Home" icon="home" onPress={() => router.replace("/(tabs)/home")} />
      <SecondaryButton title="Report a Road Hazard" icon="warning" onPress={() => router.push("/report-hazard")} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.lg, paddingBottom: 40, gap: 16 },
  hero: { alignItems: "center", gap: 8, marginTop: 12 },
  badge: {
    width: 72,
    height: 72,
    borderRadius: 22,
    backgroundColor: COLORS.electricLime,
    alignItems: "center",
    justifyContent: "center",
  },
  title: { color: COLORS.textOnDark, fontSize: 24, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 14, fontWeight: "700" },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: 14 },
  statBox: { width: "46%", gap: 2 },
  val: { color: COLORS.electricLime, fontSize: 22, fontWeight: "900" },
  lbl: { color: COLORS.textMutedOnDark, fontSize: 12 },
});
