import React, { useState } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { PrimaryButton } from "../src/components/ui";
import { setSetting } from "../src/storage/offlineCache";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

const SLIDES = [
  {
    icon: "analytics" as const,
    title: "Segment-Level Road Intelligence",
    body: "Unlike conventional traffic apps, SafeRoute AI scores individual curves, bridges, road surfaces, and weather conditions using explainable ML and OpenStreetMap geometry.",
  },
  {
    icon: "bicycle" as const,
    title: "Tailored for Your Vehicle",
    body: "Two-wheelers get warnings for gravel, potholes, and wet curves; cars avoid flooded stretches; heavy vehicles are protected from narrow bridges and restricted routes.",
  },
  {
    icon: "volume-high" as const,
    title: "Proactive Voice Alerts & Offline Ready",
    body: "Hands-free spoken warnings trigger before you reach sharp bends or verified hazards — with SQLite caching when rural signal drops.",
  },
];

export default function OnboardingScreen() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const current = SLIDES[step];

  const finish = async () => {
    await setSetting("onboarding_done", "true");
    router.replace("/(auth)/login");
  };

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.topRow}>
        <Text style={styles.eyebrow}>IIT MADRAS ROAD SAFETY</Text>
        <TouchableOpacity onPress={finish}>
          <Text style={styles.skip}>Skip</Text>
        </TouchableOpacity>
      </View>

      <View style={styles.center}>
        <View style={styles.iconCircle}>
          <Ionicons name={current.icon} size={44} color={COLORS.deepTeal} />
        </View>
        <Text style={styles.title}>{current.title}</Text>
        <Text style={styles.body}>{current.body}</Text>
      </View>

      <View style={styles.footer}>
        <View style={styles.dots}>
          {SLIDES.map((_, idx) => (
            <View
              key={idx}
              style={[styles.dot, idx === step && styles.dotActive]}
            />
          ))}
        </View>
        <PrimaryButton
          title={step < SLIDES.length - 1 ? "Next" : "Get Started"}
          icon={step < SLIDES.length - 1 ? "arrow-forward" : "shield-checkmark"}
          onPress={() => {
            if (step < SLIDES.length - 1) setStep(step + 1);
            else finish();
          }}
        />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.deepTeal,
    padding: SPACING.lg,
    justifyContent: "space-between",
  },
  topRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  eyebrow: {
    color: COLORS.electricLime,
    fontSize: 11,
    fontWeight: "800",
    letterSpacing: 1.4,
  },
  skip: {
    color: COLORS.icyBlue,
    fontSize: 14,
    fontWeight: "700",
  },
  center: {
    alignItems: "flex-start",
    gap: 16,
  },
  iconCircle: {
    width: 80,
    height: 80,
    borderRadius: RADII.lg,
    backgroundColor: COLORS.electricLime,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 8,
  },
  title: {
    color: COLORS.textOnDark,
    fontSize: 30,
    fontWeight: "900",
    lineHeight: 36,
    letterSpacing: -0.4,
  },
  body: {
    color: COLORS.icyBlue,
    fontSize: 15,
    lineHeight: 23,
  },
  footer: {
    gap: 18,
  },
  dots: {
    flexDirection: "row",
    gap: 8,
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: 99,
    backgroundColor: COLORS.deepTealBorder,
  },
  dotActive: {
    width: 26,
    backgroundColor: COLORS.electricLime,
  },
});
