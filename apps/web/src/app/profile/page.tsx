"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, Plus, Trash2 } from "lucide-react";
import { DesktopShell } from "@/components/DesktopShell";
import { useAuth } from "@/context/AuthContext";
import { VehicleCategory, webApi } from "@/lib/api";

export default function ProfilePage() {
  const { user, vehicles, refreshSession } = useAuth();
  const [journeys, setJourneys] = useState<any[]>([]);
  const [cat, setCat] = useState<VehicleCategory>("two_wheeler");
  const [label, setLabel] = useState("");
  const [heightM, setHeightM] = useState("3.8");
  const [weightT, setWeightT] = useState("12.0");

  const loadJourneys = useCallback(async () => {
    if (!user) return;
    try {
      const res = await webApi.listJourneyHistory();
      setJourneys(res.journeys || []);
    } catch {
      setJourneys([]);
    }
  }, [user]);

  useEffect(() => {
    loadJourneys();
  }, [loadJourneys]);

  const handleAddVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    await webApi.createVehicle({
      category: cat,
      label: label.trim() || `My ${cat.replace("_", " ")}`,
      height_m: cat === "heavy_vehicle" ? parseFloat(heightM) : null,
      weight_tons: cat === "heavy_vehicle" ? parseFloat(weightT) : null,
      set_active: true,
    });
    setLabel("");
    await refreshSession();
  };

  return (
    <DesktopShell title="User Profile & Vehicles" subtitle="Manage multi-vehicle specs and private journey summaries">
      <div className="mx-auto max-w-5xl space-y-6 p-8">
        {!user ? (
          <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-8 text-center space-y-4">
            <h2 className="font-display text-xl font-bold">Sign in to manage saved vehicles &amp; journeys</h2>
            <Link
              href="/login"
              className="inline-block rounded-xl bg-[#E6FF58] px-6 py-3 text-sm font-extrabold text-[#102F36]"
            >
              Sign In
            </Link>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Saved Vehicles */}
              <div className="space-y-4 rounded-3xl border border-[#235763] bg-[#0B2227] p-6">
                <h2 className="font-display text-lg font-bold text-[#F4F3E9]">Saved Vehicles</h2>
                <div className="space-y-2.5">
                  {vehicles.map((v) => (
                    <div
                      key={v.vehicle_id}
                      className={`flex items-center justify-between rounded-2xl border p-3.5 ${
                        v.is_active ? "border-[#E6FF58] bg-[#17424C]" : "border-[#235763] bg-[#102F36]"
                      }`}
                    >
                      <div>
                        <p className="font-bold text-[#F4F3E9]">{v.label}</p>
                        <p className="text-xs text-[#9EC0C4] uppercase">
                          {v.category.replace("_", " ")}
                          {v.height_m ? ` • H:${v.height_m}m • W:${v.weight_tons}t` : ""}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {!v.is_active ? (
                          <button
                            type="button"
                            onClick={async () => {
                              await webApi.selectVehicle(v.vehicle_id);
                              await refreshSession();
                            }}
                            className="rounded-lg bg-[#E6FF58] px-3 py-1 text-xs font-extrabold text-[#102F36]"
                          >
                            Select
                          </button>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-xs font-bold text-[#E6FF58]">
                            <Check className="h-3.5 w-3.5" /> Active
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={async () => {
                            await webApi.deleteVehicle(v.vehicle_id);
                            await refreshSession();
                          }}
                          className="rounded-lg border border-[#235763] p-1.5 text-[#9EC0C4] hover:text-[#DC2626]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Add Vehicle Form */}
              <form
                onSubmit={handleAddVehicle}
                className="space-y-4 rounded-3xl border border-[#235763] bg-[#0B2227] p-6"
              >
                <h2 className="font-display text-lg font-bold text-[#F4F3E9]">Add Vehicle Profile</h2>
                <div className="grid grid-cols-3 gap-2">
                  {(["two_wheeler", "car", "heavy_vehicle"] as VehicleCategory[]).map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setCat(c)}
                      className={`rounded-xl border py-2 text-xs font-bold uppercase ${
                        cat === c
                          ? "border-[#E6FF58] bg-[#E6FF58] text-[#102F36]"
                          : "border-[#235763] bg-[#102F36] text-[#D8EFF0]"
                      }`}
                    >
                      {c.replace("_", " ")}
                    </button>
                  ))}
                </div>
                <input
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  placeholder="Vehicle label (e.g. Royal Enfield / Delivery Truck)"
                  className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-3.5 py-2.5 text-sm"
                />
                {cat === "heavy_vehicle" ? (
                  <div className="grid grid-cols-2 gap-3">
                    <input
                      value={heightM}
                      onChange={(e) => setHeightM(e.target.value)}
                      placeholder="Height (m)"
                      className="rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-sm"
                    />
                    <input
                      value={weightT}
                      onChange={(e) => setWeightT(e.target.value)}
                      placeholder="Weight (tons)"
                      className="rounded-xl border border-[#235763] bg-[#102F36] px-3 py-2 text-sm"
                    />
                  </div>
                ) : null}
                <button
                  type="submit"
                  className="inline-flex items-center gap-2 rounded-xl bg-[#E6FF58] px-5 py-2.5 text-sm font-extrabold text-[#102F36]"
                >
                  <Plus className="h-4 w-4" />
                  Save Vehicle
                </button>
              </form>
            </div>

            {/* Journey History */}
            <div className="rounded-3xl border border-[#235763] bg-[#0B2227] p-6">
              <h2 className="font-display mb-4 text-lg font-bold text-[#F4F3E9]">Private Journey History</h2>
              {journeys.length === 0 ? (
                <p className="text-xs text-[#9EC0C4]">No completed journeys recorded on this account yet.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#235763] text-[#9EC0C4] uppercase">
                    <tr>
                      <th className="py-2">Destination</th>
                      <th className="py-2">Vehicle</th>
                      <th className="py-2">Distance</th>
                      <th className="py-2">Alerts</th>
                      <th className="py-2">Started</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#235763]">
                    {journeys.map((j) => (
                      <tr key={j.journey_id}>
                        <td className="py-2.5 font-bold">{j.dest_name || "Route Trip"}</td>
                        <td className="py-2.5 uppercase text-[#D8EFF0]">{j.vehicle_category}</td>
                        <td className="font-mono-tabular py-2.5">
                          {(Number(j.distance_traveled_m || 0) / 1000).toFixed(2)} km
                        </td>
                        <td className="font-mono-tabular py-2.5">{j.alerts_triggered_count || 0}</td>
                        <td className="py-2.5 text-[#9EC0C4]">{new Date(j.started_at).toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </DesktopShell>
  );
}
