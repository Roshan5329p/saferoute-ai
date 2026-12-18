import React, { useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api, VehicleCategory } from "../src/api/client";
import { Card, PrimaryButton } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

const CATEGORIES: {
  id: VehicleCategory;
  title: string;
  icon: keyof typeof Ionicons.glyphMap;
  focus: string;
}[] = [
  {
    id: "two_wheeler",
    title: "Two-Wheeler",
    icon: "bicycle",
    focus: "Prioritizes potholes, loose gravel, oil spills, wet curves, and unlit bends.",
  },
  {
    id: "car",
    title: "Car / Passenger Vehicle",
    icon: "car-sport",
    focus: "Balances curve safety, flooding, narrow roads, visibility, and intersections.",
  },
  {
    id: "heavy_vehicle",
    title: "Heavy Vehicle (Bus / Truck)",
    icon: "bus",
    focus: "Enforces HGV restrictions, height/weight limits, narrow bridges, and tight turning radii.",
  },
];

export default function VehicleSelectScreen() {
  const router = useRouter();
  const { user, vehicleCategory, vehicles, selectVehicleCategory, refreshUserAndVehicles } = useApp();
  const [selected, setSelected] = useState<VehicleCategory>(vehicleCategory);
  const [label, setLabel] = useState("");
  const [heightM, setHeightM] = useState("3.8");
  const [weightT, setWeightT] = useState("12.0");
  const [saving, setSaving] = useState(false);

  const handleConfirm = async () => {
    setSaving(true);
    try {
      const existing = vehicles.find((v) => v.category === selected);
      if (user) {
        if (existing && !label.trim() && selected !== "heavy_vehicle") {
          await selectVehicleCategory(selected, existing.vehicle_id);
        } else {
          const created = await api.createVehicle({
            category: selected,
            label: label.trim() || `My ${selected.replace("_", " ")}`,
            height_m: selected === "heavy_vehicle" ? parseFloat(heightM) || 3.8 : null,
            weight_tons: selected === "heavy_vehicle" ? parseFloat(weightT) || 12.0 : null,
            set_active: true,
          });
          await selectVehicleCategory(selected, created.vehicle_id);
          await refreshUserAndVehicles();
        }
      } else {
        await selectVehicleCategory(selected);
      }
      router.replace("/(tabs)/home");
    } catch (err: any) {
      Alert.alert("Vehicle Save Error", err.message || "Could not update vehicle.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.heading}>Choose Your Vehicle</Text>
      <Text style={styles.sub}>
        SafeRoute AI adapts segment risk, route filtering, and spoken alerts to your vehicle dynamics.
      </Text>

      <View style={{ gap: 12 }}>
        {CATEGORIES.map((cat) => {
          const active = selected === cat.id;
          return (
            <TouchableOpacity key={cat.id} activeOpacity={0.85} onPress={() => setSelected(cat.id)}>
              <Card style={active ? { ...styles.card, ...styles.cardActive } : styles.card}>
                <View style={styles.row}>
                  <View style={[styles.iconBox, active && styles.iconBoxActive]}>
                    <Ionicons name={cat.icon} size={24} color={active ? COLORS.deepTeal : COLORS.icyBlue} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.catTitle}>{cat.title}</Text>
                    <Text style={styles.catFocus}>{cat.focus}</Text>
                  </View>
                  <Ionicons
                    name={active ? "checkmark-circle" : "ellipse-outline"}
                    size={24}
                    color={active ? COLORS.electricLime : COLORS.deepTealBorder}
                  />
                </View>
              </Card>
            </TouchableOpacity>
          );
        })}
      </View>

      <Card style={{ marginTop: SPACING.md, gap: 10 }}>
        <Text style={styles.label}>Vehicle Label (optional)</Text>
        <TextInput
          value={label}
          onChangeText={setLabel}
          placeholder={`e.g. Daily ${selected.replace("_", " ")}`}
          placeholderTextColor={COLORS.textMutedOnDark}
          style={styles.input}
        />

        {selected === "heavy_vehicle" ? (
          <View style={styles.hgvRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.label}>Height (m)</Text>
              <TextInput value={heightM} onChangeText={setHeightM} keyboardType="decimal-pad" style={styles.input} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.label}>Weight (tons)</Text>
              <TextInput value={weightT} onChangeText={setWeightT} keyboardType="decimal-pad" style={styles.input} />
            </View>
          </View>
        ) : null}
      </Card>

      <PrimaryButton
        title="Confirm Vehicle Profile"
        icon="checkmark"
        loading={saving}
        onPress={handleConfirm}
        style={{ marginTop: SPACING.lg }}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.lg, paddingBottom: 40 },
  heading: { color: COLORS.textOnDark, fontSize: 24, fontWeight: "900" },
  sub: { color: COLORS.icyBlue, fontSize: 13, lineHeight: 20, marginTop: 6, marginBottom: SPACING.md },
  card: { borderWidth: 1.5 },
  cardActive: { borderColor: COLORS.electricLime, backgroundColor: "#143B44" },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  iconBox: {
    width: 48,
    height: 48,
    borderRadius: 14,
    backgroundColor: COLORS.deepTeal,
    alignItems: "center",
    justifyContent: "center",
  },
  iconBoxActive: { backgroundColor: COLORS.electricLime },
  catTitle: { color: COLORS.textOnDark, fontSize: 16, fontWeight: "800" },
  catFocus: { color: COLORS.textMutedOnDark, fontSize: 12, marginTop: 3, lineHeight: 17 },
  label: { color: COLORS.icyBlue, fontSize: 12, fontWeight: "700" },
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
  hgvRow: { flexDirection: "row", gap: 12, marginTop: 4 },
});
