import React, { useCallback, useEffect, useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, View } from "react-native";
import { api } from "../src/api/client";
import { Card, EmptyState, PrimaryButton, RiskBadge, SecondaryButton, SectionHeader } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { listOfflineReports, QueuedHazardReport } from "../src/storage/offlineCache";
import { COLORS, SPACING } from "../src/theme/tokens";

export default function ReportHistoryScreen() {
  const { user, syncQueuedReports } = useApp();
  const [reports, setReports] = useState<any[]>([]);
  const [queued, setQueued] = useState<QueuedHazardReport[]>([]);

  const load = useCallback(async () => {
    const q = await listOfflineReports();
    setQueued(q);
    if (!user) return;
    try {
      const res = await api.listMyReports();
      setReports(res.reports || []);
    } catch {
      // Offline fallback
    }
  }, [user]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      {queued.length > 0 ? (
        <Card variant="ice" style={{ gap: 8 }}>
          <Text style={styles.qTitle}>{queued.length} Offline Queued Report(s)</Text>
          <PrimaryButton
            title="Sync Queued Reports Now"
            icon="sync"
            onPress={async () => {
              const count = await syncQueuedReports();
              await load();
              Alert.alert("Sync Complete", `Uploaded ${count} queued report(s).`);
            }}
          />
        </Card>
      ) : null}

      <SectionHeader title="My Submitted Hazard Reports" subtitle="Tracks pending, verified, and resolved states" />
      {reports.length === 0 ? (
        <Card>
          <EmptyState
            icon="document-text"
            title="No submitted reports"
            message={user ? "Reports you submit appear here." : "Sign in to view your report history."}
          />
        </Card>
      ) : (
        <View style={{ gap: 10 }}>
          {reports.map((rep) => (
            <Card key={rep.report_id} style={{ gap: 6 }}>
              <View style={styles.row}>
                <Text style={styles.cat}>{String(rep.category).replace(/_/g, " ").toUpperCase()}</Text>
                <RiskBadge
                  tier={rep.status === "verified" ? "HIGH" : rep.status === "resolved" ? "LOW" : "MEDIUM"}
                  compact
                />
              </View>
              <Text style={styles.desc}>{rep.description}</Text>
              <Text style={styles.meta}>
                Status: {rep.trust_label} • Confirmations: {rep.confirmations_count}
              </Text>
              {rep.status === "pending" || rep.status === "verified" ? (
                <SecondaryButton
                  title="Mark Resolved"
                  icon="checkmark-done"
                  onPress={async () => {
                    await api.resolveReport(rep.report_id);
                    await load();
                  }}
                />
              ) : null}
            </Card>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 12 },
  qTitle: { color: COLORS.deepTeal, fontSize: 14, fontWeight: "900" },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  cat: { color: COLORS.icyBlue, fontSize: 13, fontWeight: "800" },
  desc: { color: COLORS.textOnDark, fontSize: 13, lineHeight: 19 },
  meta: { color: COLORS.textMutedOnDark, fontSize: 11 },
});
