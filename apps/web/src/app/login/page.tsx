"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Compass, LogIn } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await webApi.login({ email: email.trim(), password });
      await setSession(res.access_token, res.user);
      router.push(res.user?.role === "authority_admin" ? "/admin" : "/dashboard");
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Invalid email or password."));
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
            Predict the Risk. <br />
            <span className="text-[#E6FF58]">Navigate Safer.</span>
          </h2>
          <p className="max-w-md text-sm leading-relaxed text-[#D8EFF0]">
            Access segment-level ML risk intelligence, vehicle-compatible route planning, and community hazard
            verification across desktop and mobile.
          </p>
        </div>
        <p className="text-xs text-[#9EC0C4]">IIT Madras Road Safety Hackathon</p>
      </div>

      <div className="flex items-center justify-center p-8">
        <form
          onSubmit={handleSubmit}
          className="w-full max-w-md space-y-5 rounded-3xl border border-[#235763] bg-[#0B2227] p-8"
        >
          <div>
            <h1 className="font-display text-2xl font-bold text-[#F4F3E9]">Sign In</h1>
            <p className="mt-1 text-xs text-[#9EC0C4]">Sign in with your SafeRoute AI rider or authority account.</p>
          </div>

          {error ? (
            <div className="rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 px-3.5 py-2.5 text-xs font-semibold text-[#FCA5A5]">
              {error}
            </div>
          ) : null}

          <div className="space-y-1.5">
            <label className="text-xs font-bold text-[#D8EFF0]">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="rider@saferoute.ai"
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-4 py-2.5 text-sm text-[#F4F3E9] focus:border-[#E6FF58] focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-bold text-[#D8EFF0]">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full rounded-xl border border-[#235763] bg-[#102F36] px-4 py-2.5 text-sm text-[#F4F3E9] focus:border-[#E6FF58] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#E6FF58] py-3 text-sm font-extrabold text-[#102F36] hover:bg-[#CBE43B] disabled:opacity-50"
          >
            <LogIn className="h-4 w-4" />
            {loading ? "Signing in..." : "Sign In"}
          </button>

          <div className="flex items-center justify-between pt-2 text-xs">
            <Link href="/register" className="font-bold text-[#E6FF58] hover:underline">
              Create an account
            </Link>
            <Link href="/dashboard" className="text-[#D8EFF0] hover:underline">
              Explore map without login →
            </Link>
          </div>
        </form>
      </div>
    </div>
  );
}
