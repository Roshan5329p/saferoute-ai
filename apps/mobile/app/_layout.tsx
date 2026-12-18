import React from "react";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { AppProvider } from "../src/context/AppContext";
import { COLORS } from "../src/theme/tokens";
import "../src/services/locationTask";

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <AppProvider>
        <StatusBar style="light" />
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: COLORS.deepTeal },
            headerTintColor: COLORS.textOnDark,
            headerTitleStyle: { fontWeight: "800" },
            contentStyle: { backgroundColor: COLORS.deepTeal },
          }}
        >
          <Stack.Screen name="index" options={{ headerShown: false }} />
          <Stack.Screen name="onboarding" options={{ headerShown: false }} />
          <Stack.Screen name="(auth)/login" options={{ title: "Sign In" }} />
          <Stack.Screen name="(auth)/register" options={{ title: "Create Account" }} />
          <Stack.Screen name="vehicle-select" options={{ title: "Select Vehicle" }} />
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="search" options={{ title: "Destination Search" }} />
          <Stack.Screen name="route-comparison" options={{ title: "Route Safety Comparison" }} />
          <Stack.Screen name="route-risk-details" options={{ title: "Road-Risk Breakdown" }} />
          <Stack.Screen name="segment/[id]" options={{ title: "Road Segment Profile" }} />
          <Stack.Screen name="active-navigation" options={{ headerShown: false }} />
          <Stack.Screen name="report-hazard" options={{ title: "Report Road Hazard" }} />
          <Stack.Screen name="report-history" options={{ title: "Report History" }} />
          <Stack.Screen name="journey-summary" options={{ title: "Journey Summary" }} />
          <Stack.Screen name="settings" options={{ title: "Settings & Permissions" }} />
        </Stack>
      </AppProvider>
    </SafeAreaProvider>
  );
}
