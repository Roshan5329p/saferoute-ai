import React from "react";
import {
  ActivityIndicator,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
  ViewStyle,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { COLORS, RADII, RISK_META, RiskTier, SPACING } from "../theme/tokens";

export function RiskBadge({ tier, compact = false }: { tier: string; compact?: boolean }) {
  const norm: RiskTier =
    tier === "LOW" || tier === "MEDIUM" || tier === "HIGH" || tier === "PROHIBITED" ? tier : "UNKNOWN";
  const meta = RISK_META[norm];
  return (
    <View style={[styles.badge, { backgroundColor: meta.bg, borderColor: meta.color }, compact && styles.badgeCompact]}>
      <Ionicons name={meta.icon} size={compact ? 13 : 15} color={meta.color} />
      <Text style={[styles.badgeText, { color: meta.color }, compact && styles.badgeTextCompact]}>
        {meta.label}
      </Text>
    </View>
  );
}

export function PrimaryButton({
  title,
  onPress,
  loading = false,
  disabled = false,
  icon,
  style,
}: {
  title: string;
  onPress: () => void;
  loading?: boolean;
  disabled?: boolean;
  icon?: keyof typeof Ionicons.glyphMap;
  style?: ViewStyle;
}) {
  return (
    <TouchableOpacity
      activeOpacity={0.85}
      disabled={disabled || loading}
      onPress={onPress}
      style={[
        styles.primaryBtn,
        (disabled || loading) && styles.btnDisabled,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={COLORS.deepTeal} />
      ) : (
        <View style={styles.btnInner}>
          {icon ? <Ionicons name={icon} size={18} color={COLORS.deepTeal} style={{ marginRight: 8 }} /> : null}
          <Text style={styles.primaryBtnText}>{title}</Text>
        </View>
      )}
    </TouchableOpacity>
  );
}

export function SecondaryButton({
  title,
  onPress,
  icon,
  style,
}: {
  title: string;
  onPress: () => void;
  icon?: keyof typeof Ionicons.glyphMap;
  style?: ViewStyle;
}) {
  return (
    <TouchableOpacity activeOpacity={0.8} onPress={onPress} style={[styles.secondaryBtn, style]}>
      <View style={styles.btnInner}>
        {icon ? <Ionicons name={icon} size={17} color={COLORS.icyBlue} style={{ marginRight: 7 }} /> : null}
        <Text style={styles.secondaryBtnText}>{title}</Text>
      </View>
    </TouchableOpacity>
  );
}

export function Card({
  children,
  variant = "dark",
  style,
}: {
  children: React.ReactNode;
  variant?: "dark" | "light" | "ice";
  style?: ViewStyle;
}) {
  const bg =
    variant === "light"
      ? COLORS.warmOffWhite
      : variant === "ice"
        ? COLORS.icyBlue
        : COLORS.deepTealLight;
  const borderColor = variant === "dark" ? COLORS.deepTealBorder : "rgba(16,47,54,0.12)";
  return <View style={[styles.card, { backgroundColor: bg, borderColor }, style]}>{children}</View>;
}

export function SectionHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
}) {
  return (
    <View style={styles.sectionHeader}>
      <View style={{ flex: 1 }}>
        <Text style={styles.sectionTitle}>{title}</Text>
        {subtitle ? <Text style={styles.sectionSubtitle}>{subtitle}</Text> : null}
      </View>
      {right}
    </View>
  );
}

export function OfflineBanner({
  isOffline,
  lastUpdatedUtc,
  queuedCount = 0,
}: {
  isOffline: boolean;
  lastUpdatedUtc?: string | null;
  queuedCount?: number;
}) {
  if (!isOffline && queuedCount === 0) return null;
  const formatted = lastUpdatedUtc ? new Date(lastUpdatedUtc).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
  return (
    <View style={styles.offlineBanner}>
      <Ionicons name={isOffline ? "cloud-offline" : "sync"} size={16} color={COLORS.deepTeal} />
      <Text style={styles.offlineText}>
        {isOffline
          ? `Offline Mode — showing cached data${formatted ? ` (updated ${formatted})` : ""}. Live weather & routing unavailable.`
          : `${queuedCount} queued hazard report(s) waiting to sync.`}
      </Text>
    </View>
  );
}

export function EmptyState({
  icon,
  title,
  message,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  message: string;
}) {
  return (
    <View style={styles.emptyState}>
      <Ionicons name={icon} size={36} color={COLORS.textMutedOnDark} />
      <Text style={styles.emptyTitle}>{title}</Text>
      <Text style={styles.emptyMsg}>{message}</Text>
    </View>
  );
}

export function LoadingSkeleton({ label = "Loading safety intelligence..." }: { label?: string }) {
  return (
    <View style={styles.loadingBox}>
      <ActivityIndicator size="large" color={COLORS.electricLime} />
      <Text style={styles.loadingText}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: RADII.pill,
    borderWidth: 1,
    alignSelf: "flex-start",
    gap: 5,
  },
  badgeCompact: {
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  badgeText: {
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 0.6,
  },
  badgeTextCompact: {
    fontSize: 10,
  },
  primaryBtn: {
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.md,
    paddingVertical: 15,
    paddingHorizontal: 18,
    alignItems: "center",
    justifyContent: "center",
  },
  secondaryBtn: {
    backgroundColor: "rgba(216, 239, 240, 0.10)",
    borderColor: COLORS.deepTealBorder,
    borderWidth: 1,
    borderRadius: RADII.md,
    paddingVertical: 13,
    paddingHorizontal: 16,
    alignItems: "center",
    justifyContent: "center",
  },
  btnDisabled: {
    opacity: 0.55,
  },
  btnInner: {
    flexDirection: "row",
    alignItems: "center",
  },
  primaryBtnText: {
    color: COLORS.deepTeal,
    fontSize: 15,
    fontWeight: "800",
    letterSpacing: 0.2,
  },
  secondaryBtnText: {
    color: COLORS.icyBlue,
    fontSize: 14,
    fontWeight: "700",
  },
  card: {
    borderRadius: RADII.md,
    borderWidth: 1,
    padding: SPACING.md,
  },
  sectionHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: SPACING.sm,
  },
  sectionTitle: {
    color: COLORS.textOnDark,
    fontSize: 18,
    fontWeight: "800",
    letterSpacing: -0.2,
  },
  sectionSubtitle: {
    color: COLORS.textMutedOnDark,
    fontSize: 12,
    marginTop: 2,
  },
  offlineBanner: {
    backgroundColor: COLORS.icyBlue,
    borderRadius: RADII.sm,
    paddingHorizontal: 12,
    paddingVertical: 9,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginBottom: SPACING.sm,
  },
  offlineText: {
    color: COLORS.deepTeal,
    fontSize: 12,
    fontWeight: "700",
    flex: 1,
  },
  emptyState: {
    alignItems: "center",
    paddingVertical: 32,
    paddingHorizontal: 20,
    gap: 8,
  },
  emptyTitle: {
    color: COLORS.textOnDark,
    fontSize: 16,
    fontWeight: "700",
  },
  emptyMsg: {
    color: COLORS.textMutedOnDark,
    fontSize: 13,
    textAlign: "center",
    lineHeight: 19,
  },
  loadingBox: {
    paddingVertical: 40,
    alignItems: "center",
    gap: 12,
  },
  loadingText: {
    color: COLORS.icyBlue,
    fontSize: 13,
    fontWeight: "600",
  },
});
