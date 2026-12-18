"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Compass, UserPlus } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { VehicleCategory, webApi } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";

export default function RegisterPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [vehicle, setVehicle] = useState<VehicleCategory>("two_wheeler");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await webApi.register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        default_vehicle_category: vehicle,
      });
      await setSession(res.access_token, res.user);
      router.push("/dashboard");
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Could not register account."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-screen grid-cols-1 bg-[#102F36] lg:grid-cols-2">
      <div className="topo-bg hidden flex-col justify-between border-r border-[#235763] p-12 lg:flex">
        <Link href="/" className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E6FF58] text-[#102F36]">
            <Compass className="h-5 w-5 stroke-[2.5]" />
          </div>
          <span className="font-display text-xl font-bold text-[#F4F3E9]">SAFEROUTE AI</span>
        </Link>
        <div className="space-y-4">
          <h2 className="font-display text-4xl font-bold leading-tight text-[#F4F3E9]">
            Vehicle-Aware <span className="text-[#E6FF58]">Safety Intelligence</span>
          </h2>
          <p className="max-w-md text-sm leading-relaxed text-[#D8EFF0]">
            Choose your primary vehicle category to tailor route recommendations, hazard priorities, and road-segment
            risk scoring.
          </p>
        </div>
        <p className="text-xs text-[#9EC0C4]">Shared FastAPI + MongoDB + ML Backend</p>
      </div>

      <div className="flex items-center justify-center p-8">
        <form
          onSubmit={handleSubmit}
          className="w-full max-w-md space-y-4 rounded-3xl border border-[#235763] bg-[#0B2227] p-8"
        >
          <h1 className="font-display text-2xl font-bold text-[#F4F3E9]">Create Account</h1>

          {error ? (
            <div className="rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 px-3.5 py-2.5 text-xs font-semibold text-[#FCA5A5]">
              {error}
            </div>
          ) : null}

          <div className="space-y-1">
            <label className="text-xs font-bold text-[#D8EFF0]">Full Name</label>
            <input
              type="text"
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Priya Ramanathan"
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-4 py-2.5 text-sm text-[#F4F3E9] focus:border-[#E6FF58] focus:outline-none"
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-bold text-[#D8EFF0]">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="priya@example.com"
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-4 py-2.5 text-sm text-[#F4F3E9] focus:border-[#E6FF58] focus:outline-none"
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-bold text-[#D8EFF0]">Password (min 8 chars)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-4 py-2.5 text-sm text-[#F4F3E9] focus:border-[#E6FF58] focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-bold text-[#D8EFF0]">Default Vehicle Category</label>
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  { id: "two_wheeler", label: "Two-Wheeler" },
                  { id: "car", label: "Car" },
                  { id: "heavy_vehicle", label: "Heavy Vehicle" },
                ] as { id: VehicleCategory; label: string }[]
              ).map((v) => (
                <button
                  key={v.id}
                  type="button"
                  onClick={() => setVehicle(v.id)}
                  className={`rounded-xl border px-2 py-2 text-xs font-bold ${
                    vehicle === v.id
                      ? "border-[#E6FF58] bg-[#E6FF58] text-[#102F36]"
                      : "border-[#235763] bg-[#102F36] text-[#D8EFF0]"
                  }`}
                >
                  {v.label}
                </button>
              ))}
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#E6FF58] py-3 text-sm font-extrabold text-[#102F36] hover:bg-[#CBE43B] disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            {loading ? "Creating account..." : "Create Account"}
          </button>

          <p className="pt-2 text-center text-xs text-[#9EC0C4]">
            Already registered?{" "}
            <Link href="/login" className="font-bold text-[#E6FF58] hover:underline">
              Sign In
            </Link>
          </p>
        </form>
      </div>
    </div>
  );
}
