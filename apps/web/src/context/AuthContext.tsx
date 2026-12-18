"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getToken, setToken, VehicleCategory, webApi } from "@/lib/api";
import type { HgvSpecs, UserProfile, VehicleProfile } from "@/lib/types";

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  vehicleCategory: VehicleCategory;
  vehicles: VehicleProfile[];
  activeVehicle: VehicleProfile | null;
  hgvSpecs: HgvSpecs;
  setVehicleCategory: (cat: VehicleCategory) => void;
  setHgvSpecs: (specs: HgvSpecs) => void;
  setSession: (token: string, userObj: UserProfile) => Promise<void>;
  refreshSession: () => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [vehicleCategory, setVehicleCategory] = useState<VehicleCategory>("two_wheeler");
  const [vehicles, setVehicles] = useState<VehicleProfile[]>([]);
  const [activeVehicle, setActiveVehicle] = useState<VehicleProfile | null>(null);
  const [hgvSpecs, setHgvSpecs] = useState<HgvSpecs>({ height_m: 3.8, weight_tons: 12.0, width_m: 2.4 });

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
      const act = (vehRes.vehicles || []).find((v) => v.is_active) || vehRes.vehicles?.[0] || null;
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
    let active = true;
    const init = async () => {
      const tok = getToken();
      if (!tok) {
        if (active) {
          setUser(null);
          setLoading(false);
        }
        return;
      }
      try {
        const me = await webApi.getMe();
        if (!active) return;
        setUser(me);
        const vehRes = await webApi.listVehicles();
        if (!active) return;
        setVehicles(vehRes.vehicles || []);
        const act = (vehRes.vehicles || []).find((v) => v.is_active) || vehRes.vehicles?.[0] || null;
        setActiveVehicle(act);
        if (act?.category) {
          setVehicleCategory(act.category);
        }
      } catch {
        setToken(null);
        if (active) setUser(null);
      } finally {
        if (active) setLoading(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, []);

  const setSession = useCallback(
    async (token: string, userObj: UserProfile) => {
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
