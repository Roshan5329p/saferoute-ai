import React, { useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { api } from "../../src/api/client";
import { Card, PrimaryButton, SecondaryButton } from "../../src/components/ui";
import { useApp } from "../../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../../src/theme/tokens";

export default function LoginScreen() {
  const router = useRouter();
  const { setUserSession } = useApp();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  const handleLogin = async () => {
    if (!email.trim() || !password) {
      Alert.alert("Missing details", "Please enter both email and password.");
      return;
    }
    setLoading(true);
    try {
      const res = await api.login({ email: email.trim(), password });
      await setUserSession(res.access_token, res.user);
      router.replace("/(tabs)/home");
    } catch (err: any) {
      Alert.alert("Sign In Failed", err.message || "Check your credentials and Backend URL in Settings.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.heading}>Welcome back to SafeRoute AI</Text>
      <Text style={styles.sub}>
        Sign in to sync your vehicle profile, track active journeys, and submit verified road hazard reports.
      </Text>

      <Card style={styles.formCard}>
        <Text style={styles.label}>Email</Text>
        <TextInput
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          keyboardType="email-address"
          placeholder="rider@saferoute.ai"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <Text style={styles.label}>Password</Text>
        <TextInput
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          placeholder="Minimum 8 characters"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <PrimaryButton title="Sign In" icon="log-in" loading={loading} onPress={handleLogin} />

        <View style={styles.linksRow}>
          <Link href="/(auth)/register" asChild>
            <TouchableOpacity>
              <Text style={styles.linkText}>New rider? Create an account</Text>
            </TouchableOpacity>
          </Link>
        </View>
      </Card>

      <SecondaryButton
        title="Explore Map Without Account"
        icon="map"
        onPress={() => router.replace("/(tabs)/home")}
        style={{ marginTop: SPACING.md }}
      />
      <SecondaryButton
        title="Configure Backend Server URL"
        icon="settings"
        onPress={() => router.push("/settings")}
        style={{ marginTop: SPACING.sm }}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.lg, paddingBottom: 40 },
  heading: { color: COLORS.textOnDark, fontSize: 26, fontWeight: "900", marginTop: 8 },
  sub: { color: COLORS.icyBlue, fontSize: 13, lineHeight: 20, marginTop: 6, marginBottom: SPACING.lg },
  formCard: { gap: 12 },
  label: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
  input: {
    backgroundColor: COLORS.deepTeal,
    borderColor: COLORS.deepTealBorder,
    borderWidth: 1,
    borderRadius: RADII.sm,
    color: COLORS.textOnDark,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
  },
  linksRow: { marginTop: 8, alignItems: "center" },
  linkText: { color: COLORS.electricLime, fontSize: 13, fontWeight: "700" },
});
