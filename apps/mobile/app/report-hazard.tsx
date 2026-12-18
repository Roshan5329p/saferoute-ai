import React, { useState } from "react";
import { Alert, ScrollView, StyleSheet, Switch, Text, TextInput, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../src/api/client";
import { Card, PrimaryButton } from "../src/components/ui";
import { DEMO_CORRIDOR_CENTER, useApp } from "../src/context/AppContext";
import { enqueueOfflineReport, recordDiagnosticEvent } from "../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

const CATEGORIES = [
  "pothole",
  "damaged_road",
  "loose_gravel",
  "waterlogging",
  "flooding",
  "oil_spill",
  "fallen_tree",
  "road_obstruction",
  "poor_lighting",
  "dangerous_curve",
  "other",
];

export default function ReportHazardScreen() {
  const router = useRouter();
  const { user, currentLocation, demoMode, refreshCurrentLocation, refreshQueueCount } = useApp();
  const [category, setCategory] = useState("pothole");
  const [description, setDescription] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [safelyStopped, setSafelyStopped] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async () => {
    if (!safelyStopped) {
      Alert.alert("Safety First", "Confirm that you are safely stopped off the carriageway before submitting.");
      return;
    }
    if (description.trim().length < 4) {
      Alert.alert("Description Required", "Please describe the hazard briefly (at least 4 characters).");
      return;
    }
    if (!user) {
      Alert.alert("Sign In Required", "Please sign in to submit community hazard reports.", [
        { text: "Sign In", onPress: () => router.push("/(auth)/login") },
        { text: "Cancel", style: "cancel" },
      ]);
      return;
    }

    setSubmitting(true);
    const loc = (await refreshCurrentLocation()) || currentLocation || (demoMode ? DEMO_CORRIDOR_CENTER : null);
    if (!loc) {
      setSubmitting(false);
      Alert.alert(
        "GPS Location Required",
        "Could not acquire GPS fix. Grant location permission or enable Demo Mode in Settings before reporting."
      );
      return;
    }
    const clientReportId = `mob-${Date.now()}-${Math.floor(Math.random() * 100000)}`;
    const payload = {
      category,
      lat: loc.lat,
      lon: loc.lon,
      description: description.trim(),
      image_url: imageUrl.trim() || null,
      reported_while_stopped: true,
      client_report_id: clientReportId,
    };

    try {
      const res = await api.submitReport(payload);
      Alert.alert(
        res.is_duplicate ? "Confirmed Existing Report" : "Report Submitted",
        res.message || "Your report is pending authority verification.",
        [{ text: "View History", onPress: () => router.replace("/report-history") }]
      );
    } catch (err) {
      await recordDiagnosticEvent(
        "report_hazard",
        "REPORT_QUEUED_OFFLINE",
        err instanceof Error ? err.message : "Network submit failed; saved to SQLite"
      );
      await enqueueOfflineReport(payload);
      await refreshQueueCount();
      Alert.alert(
        "Queued Offline",
        "Could not submit immediately. Saved safely in SQLite with idempotency key for sync when online.",
        [{ text: "OK", onPress: () => router.replace("/report-history") }]
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Card variant="ice" style={styles.safetyBanner}>
        <Ionicons name="hand-left" size={20} color={COLORS.deepTeal} />
        <Text style={styles.safetyText}>
          Report hazards only when safely stopped. Unverified reports remain marked pending until reviewed.
        </Text>
      </Card>

      <Text style={styles.label}>Hazard Category</Text>
      <View style={styles.grid}>
        {CATEGORIES.map((cat) => (
          <TouchableOpacity
            key={cat}
            onPress={() => setCategory(cat)}
            style={[styles.chip, category === cat && styles.chipActive]}
          >
            <Text style={[styles.chipText, category === cat && styles.chipTextActive]}>
              {cat.replace(/_/g, " ")}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <Card style={{ gap: 10 }}>
        <Text style={styles.label}>GPS Location</Text>
        <Text style={styles.coords}>
          {currentLocation ? `${currentLocation.lat.toFixed(5)}, ${currentLocation.lon.toFixed(5)}` : "Using fallback GPS"}
        </Text>

        <Text style={styles.label}>Description</Text>
        <TextInput
          value={description}
          onChangeText={setDescription}
          multiline
          numberOfLines={3}
          placeholder="e.g. Deep pothole on left lane near curve exit"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={[styles.input, { minHeight: 80, textAlignVertical: "top" }]}
        />

        <Text style={styles.label}>Optional Image URL</Text>
        <TextInput
          value={imageUrl}
          onChangeText={setImageUrl}
          placeholder="https://..."
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <View style={styles.switchRow}>
          <Text style={styles.switchLabel}>I am safely stopped</Text>
          <Switch
            value={safelyStopped}
            onValueChange={setSafelyStopped}
            trackColor={{ false: COLORS.deepTealBorder, true: COLORS.electricLime }}
            thumbColor={COLORS.deepTeal}
          />
        </View>
      </Card>

      <PrimaryButton title="Submit Hazard Report" icon="send" loading={submitting} onPress={handleSubmit} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 12 },
  safetyBanner: { flexDirection: "row", alignItems: "center", gap: 10 },
  safetyText: { color: COLORS.deepTeal, fontSize: 12, fontWeight: "800", flex: 1, lineHeight: 17 },
  label: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
  coords: { color: COLORS.electricLime, fontSize: 13, fontWeight: "800" },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    paddingHorizontal: 11,
    paddingVertical: 7,
    borderRadius: RADII.pill,
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
    backgroundColor: COLORS.deepTealLight,
  },
  chipActive: { backgroundColor: COLORS.electricLime, borderColor: COLORS.electricLime },
  chipText: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700", textTransform: "capitalize" },
  chipTextActive: { color: COLORS.deepTeal, fontWeight: "800" },
  input: {
    backgroundColor: COLORS.deepTeal,
    borderColor: COLORS.deepTealBorder,
    borderWidth: 1,
    borderRadius: RADII.sm,
    color: COLORS.textOnDark,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
  },
  switchRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: 4 },
  switchLabel: { color: COLORS.textOnDark, fontSize: 14, fontWeight: "800" },
});
