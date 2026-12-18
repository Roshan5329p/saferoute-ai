"use client";

import React, { useEffect, useState } from "react";
import { CloudRain, Cpu, Info, ShieldAlert, X } from "lucide-react";
import { RiskBadge } from "@/components/RiskBadge";
import { VehicleCategory, webApi } from "@/lib/api";

export function SegmentProfileDrawer({
  segmentId,
  vehicleCategory,
  onClose,
}: {
  segmentId: string | null;
  vehicleCategory: VehicleCategory;
  onClose: () => void;
}) {
  const [profile, setProfile] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!segmentId) return;
    if (segmentId.startsWith("ROUTE-SLICE")) {
      setProfile(null);
      setError("This slice lies outside pre-ingested OSM corridors (route polyline geometry only).");
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    webApi
      .getSegmentProfile(segmentId, vehicleCategory)
      .then((res) => {
        if (active) setProfile(res);
      })
      .catch((err: any) => {
        if (active) setError(err.message || "Could not load road segment profile.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [segmentId, vehicleCategory]);

  if (!segmentId) return null;

  const seg = profile?.segment || {};
  const ml = profile?.ml_prediction || {};
  const ctx = profile?.contextual_assessment || {};

  return (
    <aside className="flex h-full w-80 sm:w-96 shrink-0 flex-col border-l border-[#235763] bg-[#0B2227]/98 text-[#F4F3E9] shadow-2xl backdrop-blur">
      <div className="flex items-center justify-between border-b border-[#235763] px-5 py-4">
        <div>
          <p className="text-[11px] font-bold tracking-wider text-[#E6FF58] uppercase">
            Road Segment Safety Profile
          </p>
          <p className="font-mono-tabular text-xs text-[#9EC0C4]">{segmentId}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg border border-[#235763] p-1.5 text-[#D8EFF0] hover:bg-[#17424C]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-5 text-sm">
        {loading ? <p className="text-xs text-[#D8EFF0]">Analyzing ML, geometry, and live weather...</p> : null}
        {error ? (
          <div className="rounded-xl border border-[#D97706]/40 bg-[#17424C] p-3.5 text-xs text-[#D8EFF0]">
            {error}
          </div>
        ) : null}

        {profile ? (
          <>
            <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-display text-lg font-bold leading-snug text-[#F4F3E9]">
                  {seg.name || seg.segment_id}
                </h3>
                <RiskBadge tier={profile.final_risk_tier} size="sm" />
              </div>
              <p className="text-xs text-[#9EC0C4]">
                Type: <span className="text-[#D8EFF0]">{seg.highway_class || "unknown"}</span> • Vehicle:{" "}
                <span className="text-[#E6FF58] uppercase">{profile.selected_vehicle}</span>
              </p>
              <p className="text-xs text-[#9EC0C4]">
                Data Confidence:{" "}
                <span className="font-bold text-[#D8EFF0] uppercase">{profile.data_confidence}</span>
              </p>
            </div>

            {/* Road Geometry & Conditions */}
            <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-4 space-y-1.5 text-xs">
              <p className="font-bold text-[#D8EFF0] uppercase tracking-wider">Road Geometry & Conditions</p>
              <p>Alignment: {seg.road_geometry || "Unknown"}</p>
              <p>Surface: {seg.surface || "Not tagged in OSM"}</p>
              <p>Width: {seg.width_m ? `${seg.width_m} m` : "Not tagged"} • Bridge: {seg.is_bridge ? "Yes" : "No"}</p>
              <p className="pt-1 text-[#D8EFF0]">{profile.speed_advisory?.advisory_text}</p>
            </div>

            {/* ML Prediction & SHAP */}
            <div className="rounded-2xl border border-[#C99BFA]/30 bg-[#102F36] p-4 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-bold text-[#C99BFA] uppercase">
                  <Cpu className="h-3.5 w-3.5" /> ML Severity ({ml.model_version})
                </span>
                <RiskBadge tier={ml.ml_risk_tier || "UNKNOWN"} size="sm" />
              </div>
              {ml.status === "INSUFFICIENT_DATA" ? (
                <p className="text-[#9EC0C4]">{(ml.insufficient_reasons || []).join(" ")}</p>
              ) : (
                <ul className="space-y-1 text-[#D8EFF0]">
                  {(ml.top_explanations || []).map((e: any, idx: number) => (
                    <li key={idx}>• {e.human_readable}</li>
                  ))}
                </ul>
              )}
              {ml.auxiliary_speed_severity ? (
                <div className="mt-2 rounded-lg border border-[#C99BFA]/30 bg-[#0B2227] p-2.5">
                  <p className="font-bold text-[#C99BFA]">
                    UK STATS19 Aux Benchmark: {ml.auxiliary_speed_severity.predicted_tier}
                  </p>
                  <p className="mt-0.5 text-[11px] text-[#9EC0C4]">{ml.auxiliary_speed_severity.disclaimer}</p>
                </div>
              ) : null}
            </div>

            {/* Rule-based & Live Weather */}
            <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-4 space-y-2 text-xs">
              <p className="flex items-center gap-1.5 font-bold text-[#D8EFF0] uppercase">
                <CloudRain className="h-3.5 w-3.5 text-[#E6FF58]" /> Contextual Rules & Live Weather
              </p>
              <p className="text-[#9EC0C4]">
                {ctx.weather?.status === "ok"
                  ? `${ctx.weather.canonical_weather} • ${ctx.weather.temperature_c}°C • Surface: ${ctx.weather.road_surface}`
                  : "Live weather unavailable"}
              </p>
              {(ctx.adjustments || []).map((a: any, idx: number) => (
                <p key={idx} className="text-[#FBBF24]">
                  • {a.detail}
                </p>
              ))}
              {(ctx.recommended_precautions || []).map((p: string, idx: number) => (
                <p key={idx} className="font-semibold text-[#E6FF58]">
                  → {p}
                </p>
              ))}
            </div>

            {/* Hazards & Provenance */}
            <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-4 space-y-1.5 text-xs">
              <p className="flex items-center gap-1.5 font-bold text-[#D8EFF0] uppercase">
                <ShieldAlert className="h-3.5 w-3.5 text-[#DC2626]" /> Hazards & Evidence
              </p>
              <p>Verified Hazards: {(profile.verified_hazards || []).length}</p>
              <p>Unverified Reports: {(profile.unverified_reports || []).length}</p>
              <p className="flex items-start gap-1 pt-1 text-[11px] text-[#9EC0C4]">
                <Info className="mt-0.5 h-3 w-3 shrink-0" />
                Sources: {(profile.evidence_sources || []).join(", ")}
              </p>
              <p className="text-[11px] text-[#9EC0C4]">
                Last updated: {new Date(profile.last_updated_utc).toLocaleString()}
              </p>
            </div>
          </>
        ) : null}
      </div>
    </aside>
  );
}
