"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getToken, setToken, VehicleCategory, webApi } from "@/lib/api";

interface AuthContextValue {
  user: any | null;
  loading: boolean;
  vehicleCategory: VehicleCategory;
  vehicles: any[];
  activeVehicle: any | null;
  hgvSpecs: { height_m: number; weight_tons: number; width_m: number };
  setVehicleCategory: (cat: VehicleCategory) => void;
  setHgvSpecs: (specs: { height_m: number; weight_tons: number; width_m: number }) => void;
  setSession: (token: string, userObj: any) => Promise<void>;
  refreshSession: () => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [vehicleCategory, setVehicleCategory] = useState<VehicleCategory>("two_wheeler");
  const [vehicles, setVehicles] = useState<any[]>([]);
  const [activeVehicle, setActiveVehicle] = useState<any | null>(null);
  const [hgvSpecs, setHgvSpecs] = useState({ height_m: 3.8, weight_tons: 12.0, width_m: 2.4 });

  const refreshSession = useCallback(async () => {
    const tok = getToken();
    if (!tok) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await webApi.getMe();
      setUser(me);
      const vehRes = await webApi.listVehicles();
      setVehicles(vehRes.vehicles || []);
      const act = (vehRes.vehicles || []).find((v: any) => v.is_active) || vehRes.vehicles?.[0] || null;
      setActiveVehicle(act);
      if (act?.category) {
        setVehicleCategory(act.category);
      }
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshSession();
  }, [refreshSession]);

  const setSession = useCallback(
    async (token: string, userObj: any) => {
      setToken(token);
      setUser(userObj);
      await refreshSession();
    },
    [refreshSession]
  );

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
    setVehicles([]);
    setActiveVehicle(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        vehicleCategory,
        vehicles,
        activeVehicle,
        hgvSpecs,
        setVehicleCategory,
        setHgvSpecs,
        setSession,
        refreshSession,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
