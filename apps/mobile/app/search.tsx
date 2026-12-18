import React, { useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../src/api/client";
import { Card, EmptyState, LoadingSkeleton } from "../src/components/ui";
import { useApp } from "../src/context/AppContext";
import { COLORS, RADII, SPACING } from "../src/theme/tokens";

const DEMO_CORRIDOR_PRESETS = [
  { name: "Kelambakkam (OMR Corridor)", lat: 12.805, lon: 80.223 },
  { name: "Tambaram (GST Road / NH-45)", lat: 12.9249, lon: 80.1 },
  { name: "Chengalpattu (NH-45 Rural Highway)", lat: 12.6921, lon: 79.976 },
  { name: "Kovalam Coastal Bend (ECR)", lat: 12.7926, lon: 80.251 },
];

export default function DestinationSearchScreen() {
  const router = useRouter();
  const { currentLocation, setSelectedDestination } = useApp();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const loc = currentLocation || { lat: 12.9915, lon: 80.2337 };
        const res = await api.searchPlaces(q, loc.lat, loc.lon);
        setResults(res.results || []);
      } catch {
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [currentLocation, query]);

  const chooseDestination = (dest: { name: string; lat: number; lon: number }) => {
    setSelectedDestination(dest);
    router.push("/route-comparison");
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.searchBox}>
        <Ionicons name="search" size={20} color={COLORS.deepTeal} />
        <TextInput
          value={query}
          onChangeText={setQuery}
          autoFocus
          placeholder="Search town, highway, or landmark..."
          placeholderTextColor={COLORS.textMutedOnLight}
          style={styles.input}
        />
        {query.length > 0 ? (
          <TouchableOpacity onPress={() => setQuery("")}>
            <Ionicons name="close-circle" size={20} color={COLORS.deepTeal} />
          </TouchableOpacity>
        ) : null}
      </View>

      {loading ? <LoadingSkeleton label="Searching OpenStreetMap places..." /> : null}

      {results.length > 0 ? (
        <View style={{ gap: 8 }}>
          {results.map((item, idx) => (
            <TouchableOpacity
              key={`${item.osm_id || idx}`}
              onPress={() =>
                chooseDestination({
                  name: item.name || item.display_name,
                  lat: item.lat,
                  lon: item.lon,
                })
              }
            >
              <Card style={styles.resultCard}>
                <Ionicons name="location" size={20} color={COLORS.electricLime} />
                <View style={{ flex: 1 }}>
                  <Text style={styles.resTitle}>{item.name}</Text>
                  <Text style={styles.resSub}>{item.display_name}</Text>
                </View>
                <Ionicons name="chevron-forward" size={18} color={COLORS.textMutedOnDark} />
              </Card>
            </TouchableOpacity>
          ))}
        </View>
      ) : query.trim().length >= 2 && !loading ? (
        <Card>
          <EmptyState icon="search" title="No matches found" message="Try a nearby town or select a corridor below." />
        </Card>
      ) : null}

      <Text style={styles.sectionLabel}>TAMIL NADU DEMO CORRIDORS</Text>
      <View style={{ gap: 8 }}>
        {DEMO_CORRIDOR_PRESETS.map((preset) => (
          <TouchableOpacity key={preset.name} onPress={() => chooseDestination(preset)}>
            <Card style={styles.resultCard}>
              <Ionicons name="navigate-circle" size={20} color={COLORS.icyBlue} />
              <View style={{ flex: 1 }}>
                <Text style={styles.resTitle}>{preset.name}</Text>
                <Text style={styles.resSub}>
                  {preset.lat.toFixed(4)}, {preset.lon.toFixed(4)}
                </Text>
              </View>
              <Ionicons name="arrow-forward" size={18} color={COLORS.electricLime} />
            </Card>
          </TouchableOpacity>
        ))}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.deepTeal },
  content: { padding: SPACING.md, paddingBottom: 40, gap: 14 },
  searchBox: {
    backgroundColor: COLORS.electricLime,
    borderRadius: RADII.md,
    paddingHorizontal: 14,
    paddingVertical: 10,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  input: { flex: 1, color: COLORS.deepTeal, fontSize: 15, fontWeight: "700" },
  resultCard: { flexDirection: "row", alignItems: "center", gap: 12 },
  resTitle: { color: COLORS.textOnDark, fontSize: 15, fontWeight: "800" },
  resSub: { color: COLORS.textMutedOnDark, fontSize: 12, marginTop: 2 },
  sectionLabel: { color: COLORS.icyBlue, fontSize: 11, fontWeight: "800", letterSpacing: 1.2, marginTop: 6 },
});
