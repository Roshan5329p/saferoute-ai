import React, { useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { api, VehicleCategory } from "../../src/api/client";
import { Card, PrimaryButton } from "../../src/components/ui";
import { useApp } from "../../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../../src/theme/tokens";

const VEHICLE_OPTIONS: { id: VehicleCategory; label: string }[] = [
  { id: "two_wheeler", label: "Two-Wheeler" },
  { id: "car", label: "Car / SUV" },
  { id: "heavy_vehicle", label: "Bus / Truck" },
];

export default function RegisterScreen() {
  const router = useRouter();
  const { setUserSession } = useApp();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [vehicle, setVehicle] = useState<VehicleCategory>("two_wheeler");
  const [loading, setLoading] = useState(false);

  const handleRegister = async () => {
    if (fullName.trim().length < 2 || !email.trim() || password.length < 8) {
      Alert.alert("Validation", "Enter your name, valid email, and a password of at least 8 characters.");
      return;
    }
    setLoading(true);
    try {
      const res = await api.register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        default_vehicle_category: vehicle,
      });
      await setUserSession(res.access_token, res.user);
      router.replace("/vehicle-select");
    } catch (err: any) {
      Alert.alert("Registration Failed", err.message || "Could not create account.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.heading}>Create SafeRoute Profile</Text>
      <Text style={styles.sub}>Personalize road-risk scoring and alerts for your primary vehicle.</Text>

      <Card style={styles.formCard}>
        <Text style={styles.label}>Full Name</Text>
        <TextInput
          value={fullName}
          onChangeText={setFullName}
          placeholder="Arjun Kumar"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <Text style={styles.label}>Email</Text>
        <TextInput
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          keyboardType="email-address"
          placeholder="arjun@example.com"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <Text style={styles.label}>Password (min 8 chars)</Text>
        <TextInput
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          placeholder="••••••••"
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        <Text style={styles.label}>Primary Vehicle</Text>
        <View style={styles.chipRow}>
          {VEHICLE_OPTIONS.map((opt) => (
            <TouchableOpacity
              key={opt.id}
              onPress={() => setVehicle(opt.id)}
              style={[styles.chip, vehicle === opt.id && styles.chipActive]}
            >
              <Text style={[styles.chipText, vehicle === opt.id && styles.chipTextActive]}>{opt.label}</Text>
            </TouchableOpacity>
          ))}
        </View>

        <PrimaryButton title="Create Account" icon="person-add" loading={loading} onPress={handleRegister} />
      </Card>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.lg, paddingBottom: 40 },
  heading: { color: COLORS.textOnDark, fontSize: 24, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 13, marginTop: 6, marginBottom: SPACING.lg },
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
  chipRow: { flexDirection: "row", gap: 8, flexWrap: "wrap", marginBottom: 4 },
  chip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: RADII.pill,
    borderWidth: 1,
    borderColor: COLORS.deepTealBorder,
    backgroundColor: COLORS.deepTeal,
  },
  chipActive: { backgroundColor: COLORS.electricLime, borderColor: COLORS.electricLime },
  chipText: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
  chipTextActive: { color: COLORS.deepTeal, fontWeight: "800" },
});
