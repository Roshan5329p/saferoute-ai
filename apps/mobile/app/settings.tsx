import React, { useCallback, useEffect, useState } from "react";
import { Alert, ScrollView, StyleSheet, Switch, Text, TextInput, View } from "react-native";
import { api, getApiBaseUrl, setApiBaseUrl } from "../src/api/client";
import { Card, PrimaryButton, SecondaryButton, SectionHeader } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { getPermissionsStatus, requestAllNavigationPermissions } from "../src/services/locationTask";
import {
  clearOfflineCache,
  getCacheStats,
  listDiagnosticEvents,
} from "../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

export default function SettingsScreen() {
  const { voiceEnabled, setVoiceEnabled, demoMode, setDemoMode, syncQueuedReports } = useApp();
  const [apiUrl, setApiUrl] = useState("");
  const [perms, setPerms] = useState({ foreground: "unknown", background: "unknown", notifications: "unknown" });
  const [cacheStats, setCacheStats] = useState({ routes: 0, segments: 0, hazards: 0, queuedReports: 0 });
  const [diagCount, setDiagCount] = useState(0);

  const refreshState = useCallback(async () => {
    setApiUrl(await getApiBaseUrl());
    setPerms(await getPermissionsStatus());
    setCacheStats(await getCacheStats());
    const evs = await listDiagnosticEvents(20);
    setDiagCount(evs.length);
  }, []);

  useEffect(() => {
    refreshState();
  }, [refreshState]);

  const handleSaveAndTestApi = async () => {
    if (!apiUrl.startsWith("http")) {
      Alert.alert("Invalid URL", "Enter http://<PC-LAN-IP>:8000 or https://...");
      return;
    }
    await setApiBaseUrl(apiUrl);
    try {
      const h = await api.health();
      Alert.alert("Connected", `Backend OK • ML Model: ${h.ml_primary_model}`);
    } catch (err: any) {
      Alert.alert("Saved URL (Offline/Unreachable)", err.message || "Could not reach backend.");
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <SectionHeader title="Backend Server Connection" subtitle="Set your PC LAN IP when testing on a real phone" />
      <Card style={{ gap: 10 }}>
        <TextInput
          value={apiUrl}
          onChangeText={setApiUrl}
          autoCapitalize="none"
          placeholder="http://192.168.1.10:8000"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />
        <PrimaryButton title="Save & Test Backend Connection" icon="cloud-done" onPress={handleSaveAndTestApi} />
      </Card>

      <SectionHeader title="Navigation & Voice Alerts" />
      <Card style={styles.rowBetween}>
        <View style={{ flex: 1 }}>
          <Text style={styles.itemTitle}>Spoken Voice Hazard Alerts</Text>
          <Text style={styles.itemSub}>Short hands-free warnings before curves & hazards</Text>
        </View>
        <Switch
          value={voiceEnabled}
          onValueChange={setVoiceEnabled}
          trackColor={{ false: COLORS.deepTealBorder, true: COLORS.electricLime }}
          thumbColor={COLORS.deepTeal}
        />
      </Card>

      <SectionHeader title="Location & Demo Corridor Mode" />
      <Card style={styles.rowBetween}>
        <View style={{ flex: 1 }}>
          <Text style={styles.itemTitle}>Tamil Nadu Demo Mode</Text>
          <Text style={styles.itemSub}>Uses IIT Madras campus coordinates only when explicitly enabled</Text>
        </View>
        <Switch
          value={demoMode}
          onValueChange={setDemoMode}
          trackColor={{ false: COLORS.deepTealBorder, true: COLORS.electricLime }}
          thumbColor={COLORS.deepTeal}
        />
      </Card>

      <SectionHeader title="Device Permissions" subtitle="Required for live & background GPS navigation" />
      <Card style={{ gap: 8 }}>
        <Text style={styles.itemSub}>Foreground GPS: {perms.foreground}</Text>
        <Text style={styles.itemSub}>Background GPS: {perms.background}</Text>
        <Text style={styles.itemSub}>Notifications: {perms.notifications}</Text>
        <SecondaryButton
          title="Request GPS & Notification Permissions"
          icon="shield-checkmark"
          onPress={async () => {
            await requestAllNavigationPermissions();
            await refreshState();
          }}
        />
      </Card>

      <SectionHeader title="Offline Rural SQLite Cache" />
      <Card style={{ gap: 8 }}>
        <Text style={styles.itemSub}>
          Cached Routes: {cacheStats.routes} • Segments: {cacheStats.segments} • Hazards: {cacheStats.hazards} • Queued
          Reports: {cacheStats.queuedReports} • Diagnostics Logged: {diagCount}
        </Text>
        <SecondaryButton
          title="Sync Queued Offline Reports"
          icon="sync"
          onPress={async () => {
            const res = await syncQueuedReports();
            await refreshState();
            Alert.alert(
              "Sync Result",
              `Synced ${res.syncedCount} report(s). Permanent conflicts: ${res.permanentFailureCount}. Network aborted: ${res.abortedByNetwork ? "Yes" : "No"}.`
            );
          }}
        />
        <SecondaryButton
          title="Clear Cached Map & Route Data"
          icon="trash"
          onPress={async () => {
            await clearOfflineCache();
            await refreshState();
          }}
        />
      </Card>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 12 },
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
  rowBetween: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  itemTitle: { color: COLORS.textOnDark, fontSize: 15, fontWeight: "800" },
  itemSub: { color: COLORS.icyBlue, fontSize: 12, lineHeight: 18 },
});
