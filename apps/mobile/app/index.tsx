import React, { useEffect } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { useApp } from "../src/context/AppContext";
import { getSetting } from "../src/storage/offlineCache";
import { COLORS, SPACING } from "../src/theme/tokens";

export default function SplashScreen() {
  const router = useRouter();
  const { loadingAuth, user } = useApp();

  useEffect(() => {
    if (loadingAuth) return;
    const timer = setTimeout(async () => {
      const done = await getSetting("onboarding_done");
      if (done !== "true") {
        router.replace("/onboarding");
      } else if (user) {
        router.replace("/(tabs)/home");
      } else {
        router.replace("/(auth)/login");
      }
    }, 650);
    return () => clearTimeout(timer);
  }, [loadingAuth, router, user]);

  return (
    <View style={styles.container}>
      <View style={styles.logoBadge}>
        <Ionicons name="shield-checkmark" size={44} color={COLORS.deepTeal} />
      </View>
      <Text style={styles.brand}>SAFEROUTE AI</Text>
      <Text style={styles.tagline}>Predict the Risk. Navigate Safer. Protect Every Journey.</Text>
      <ActivityIndicator size="small" color={COLORS.electricLime} style={{ marginTop: SPACING.xl }} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.deepTeal,
    alignItems: "center",
    justifyContent: "center",
    padding: SPACING.xl,
  },
  logoBadge: {
    width: 84,
    height: 84,
    borderRadius: 24,
    backgroundColor: COLORS.electricLime,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: SPACING.lg,
  },
  brand: {
    color: COLORS.textOnDark,
    fontSize: 30,
    fontWeight: "900",
    letterSpacing: 1.5,
  },
  tagline: {
    color: COLORS.icyBlue,
    fontSize: 13,
    textAlign: "center",
    marginTop: 8,
    lineHeight: 20,
  },
});
