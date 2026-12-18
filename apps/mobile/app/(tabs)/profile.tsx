import React, { useCallback, useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { Card, EmptyState, PrimaryButton, SecondaryButton, SectionHeader } from "../../src/components/ui";
import { useApp } from "../../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../../src/theme/tokens";

export default function ProfileScreen() {
  const router = useRouter();
  const { user, vehicleCategory, activeVehicle, signOut } = useApp();
  const [journeys, setJourneys] = useState<any[]>([]);

  const loadHistory = useCallback(async () => {
    if (!user) return;
    try {
      const res = await api.listJourneyHistory();
      setJourneys(res.journeys || []);
    } catch {
      // Offline fallback
    }
  }, [user]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Card style={{ gap: 6 }}>
        <View style={styles.row}>
          <View style={styles.avatar}>
            <Ionicons name="person" size={26} color={COLORS.deepTeal} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={styles.name}>{user ? user.full_name : "Guest Explorer"}</Text>
            <Text style={styles.email}>{user ? user.email : "Sign in to save journeys & reports"}</Text>
          </View>
        </View>
      </Card>

      <Card style={{ gap: 8 }}>
        <Text style={styles.label}>Active Vehicle</Text>
        <Text style={styles.val}>
          {activeVehicle ? activeVehicle.label : vehicleCategory.replace("_", " ").toUpperCase()} ({vehicleCategory})
        </Text>
        <SecondaryButton title="Switch or Configure Vehicle" icon="car-sport" onPress={() => router.push("/vehicle-select")} />
      </Card>

      <View style={{ gap: 10 }}>
        <SecondaryButton title="My Hazard Report History" icon="list" onPress={() => router.push("/report-history")} />
        <SecondaryButton title="Settings, Permissions & Offline Cache" icon="settings" onPress={() => router.push("/settings")} />
        {user ? (
          <TouchableOpacity
            style={styles.signOutBtn}
            onPress={async () => {
              await signOut();
              router.replace("/(auth)/login");
            }}
          >
            <Text style={styles.signOutText}>Sign Out</Text>
          </TouchableOpacity>
        ) : (
          <PrimaryButton title="Sign In / Register" icon="log-in" onPress={() => router.push("/(auth)/login")} />
        )}
      </View>

      <SectionHeader title="Recent Journeys" subtitle="Private to your account" />
      {journeys.length === 0 ? (
        <Card>
          <EmptyState icon="trail-sign" title="No completed journeys" message="Completed navigation trips appear here." />
        </Card>
      ) : (
        <View style={{ gap: 8 }}>
          {journeys.slice(0, 6).map((j) => (
            <Card key={j.journey_id} style={{ gap: 4 }}>
              <Text style={styles.val}>{j.dest_name || "Route Journey"}</Text>
              <Text style={styles.email}>
                {(Number(j.distance_traveled_m || 0) / 1000).toFixed(2)} km • {j.alerts_triggered_count || 0} alert(s) •{" "}
                {j.vehicle_category}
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
  content: { padding: SPACING.md, paddingBottom: 40, gap: 14 },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  avatar: {
    width: 50,
    height: 50,
    borderRadius: 16,
    backgroundColor: COLORS.electricLime,
    alignItems: "center",
    justifyContent: "center",
  },
  name: { color: COLORS.textOnDark, fontSize: 18, fontWeight: "900" },
  email: { color: COLORS.textMutedOnDark, fontSize: 12, marginTop: 2 },
  label: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
  val: { color: COLORS.textOnDark, fontSize: 15, fontWeight: "800" },
  signOutBtn: {
    borderColor: COLORS.riskHigh,
    borderWidth: 1,
    borderRadius: RADII.md,
    paddingVertical: 13,
    alignItems: "center",
  },
  signOutText: { color: COLORS.riskHigh, fontSize: 14, fontWeight: "800" },
});
