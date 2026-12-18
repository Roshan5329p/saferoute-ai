"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Bar, BarChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertCircle, Crosshair, MapPin, Navigation, Search, ShieldCheck } from "lucide-react";
import { DesktopShell } from "@/components/DesktopShell";
import { RiskBadge } from "@/components/RiskBadge";
import { SegmentProfileDrawer } from "@/components/SegmentProfileDrawer";
import { WebRiskMap } from "@/components/WebRiskMap";
import { useAuth } from "@/context/AuthContext";
import { webApi } from "@/lib/api";
import {
  getErrorMessage,
  type HazardSummary,
  type PlaceResult,
  type RoadSegmentsGeoJson,
  type RouteAnalysisResponse,
} from "@/lib/types";

const CORRIDOR_PRESETS = [
  {
    label: "IIT Madras → Kelambakkam (OMR/ECR)",
    orig: { name: "IIT Madras, Chennai", lat: 12.9915, lon: 80.2337 },
    dest: { name: "Kelambakkam", lat: 12.805, lon: 80.223 },
  },
  {
    label: "Tambaram → Chengalpattu (NH-45)",
    orig: { name: "Tambaram", lat: 12.9249, lon: 80.1 },
    dest: { name: "Chengalpattu", lat: 12.6921, lon: 79.976 },
  },
  {
    label: "Chengapally → Walayar (NH-544)",
    orig: { name: "Chengapally", lat: 11.158, lon: 77.262 },
    dest: { name: "Walayar", lat: 10.842, lon: 76.848 },
  },
];

export default function DashboardPage() {
  const { vehicleCategory, hgvSpecs, setHgvSpecs } = useAuth();

  const [demoMode, setDemoMode] = useState(true);
  const [originQuery, setOriginQuery] = useState("IIT Madras, Chennai");
  const [destQuery, setDestQuery] = useState("Kelambakkam");
  const [originCoord, setOriginCoord] = useState<{ lat: number; lon: number }>({ lat: 12.9915, lon: 80.2337 });
  const [destCoord, setDestCoord] = useState<{ lat: number; lon: number }>({ lat: 12.805, lon: 80.223 });
  const [searchResults, setSearchResults] = useState<PlaceResult[]>([]);
  const [activeSearchField, setActiveSearchField] = useState<"origin" | "dest" | null>(null);

  const [segmentsGeoJson, setSegmentsGeoJson] = useState<RoadSegmentsGeoJson | null>(null);
  const [hazards, setHazards] = useState<HazardSummary[]>([]);
  const [analysis, setAnalysis] = useState<RouteAnalysisResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [selectedSegmentId, setSelectedSegmentId] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [mapLoadError, setMapLoadError] = useState<string | null>(null);

  const loadMapData = useCallback(async (lat: number, lon: number) => {
    setMapLoadError(null);
    try {
      const [segs, hzs] = await Promise.all([
        webApi.getRoadSegments(lat, lon, 4000),
        webApi.getNearbyHazards(lat, lon, 6000),
      ]);
      setSegmentsGeoJson(segs);
      setHazards(hzs.hazards || []);
    } catch (err: unknown) {
      setMapLoadError(getErrorMessage(err, "Could not load road segments or hazards from backend."));
    }
  }, []);

  useEffect(() => {
    let active = true;
    const initLoad = async () => {
      try {
        const [segs, hzs] = await Promise.all([
          webApi.getRoadSegments(originCoord.lat, originCoord.lon, 4000),
          webApi.getNearbyHazards(originCoord.lat, originCoord.lon, 6000),
        ]);
        if (active) {
          setSegmentsGeoJson(segs);
          setHazards(hzs.hazards || []);
          setMapLoadError(null);
        }
      } catch (err: unknown) {
        if (active) {
          setMapLoadError(getErrorMessage(err, "Backend road overlay unavailable."));
        }
      }
    };
    void initLoad();
    return () => {
      active = false;
    };
  }, [originCoord.lat, originCoord.lon]);

  const useBrowserOrigin = () => {
    if (!navigator.geolocation) {
      setErrorMsg("Browser geolocation is unavailable. Enter origin place manually or select a corridor preset.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setDemoMode(false);
        setOriginQuery("Current GPS Location");
        setOriginCoord({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        setErrorMsg(null);
      },
      (geoErr) => {
        setErrorMsg(`Location access denied (${geoErr.message}). Search an origin place or use a Tamil Nadu demo preset.`);
      }
    );
  };

  const runPlaceSearch = async (q: string, field: "origin" | "dest") => {
    setActiveSearchField(field);
    if (q.trim().length < 2) {
      setSearchResults([]);
      return;
    }
    try {
      const res = await webApi.searchPlaces(q, originCoord.lat, originCoord.lon);
      setSearchResults(res.results || []);
    } catch (err: unknown) {
      setSearchResults([]);
      setErrorMsg(getErrorMessage(err, "Place search unavailable."));
    }
  };

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setErrorMsg(null);
    try {
      const res = await webApi.analyzeRoutes({
        origin_lat: originCoord.lat,
        origin_lon: originCoord.lon,
        dest_lat: destCoord.lat,
        dest_lon: destCoord.lon,
        vehicle_category: vehicleCategory,
        height_m: vehicleCategory === "heavy_vehicle" ? hgvSpecs.height_m : null,
        weight_tons: vehicleCategory === "heavy_vehicle" ? hgvSpecs.weight_tons : null,
        width_m: vehicleCategory === "heavy_vehicle" ? hgvSpecs.width_m : null,
      });
      setAnalysis(res);
      setSelectedRouteId(res.recommended_route_id || res.routes?.[0]?.route_id || null);
      void loadMapData(originCoord.lat, originCoord.lon);
    } catch (err: unknown) {
      setErrorMsg(getErrorMessage(err, "Route safety analysis failed. Ensure FastAPI backend is running."));
    } finally {
      setAnalyzing(false);
    }
  };

  const chartData = useMemo(() => {
    return (analysis?.routes || []).map((r) => {
      const exp = r.exposure_breakdown_m || { low_risk_m: 0, medium_risk_m: 0, high_risk_m: 0, unknown_m: 0 };
      return {
        name: `Route ${r.alternative_index + 1}`,
        Low: Number(((exp.low_risk_m || 0) / 1000).toFixed(2)),
        Medium: Number(((exp.medium_risk_m || 0) / 1000).toFixed(2)),
        High: Number(((exp.high_risk_m || 0) / 1000).toFixed(2)),
        Unknown: Number(((exp.unknown_m || 0) / 1000).toFixed(2)),
      };
    });
  }, [analysis]);

  return (
    <DesktopShell
      title="Desktop Route Planner & Risk Map"
      subtitle="Decision-support assessment of compliant routes using road geometry, weather, and verified hazards"
    >
      <div className="flex h-[calc(100vh-65px)] overflow-hidden">
        {/* Left Route Planning & Analytics Drawer */}
        <section className="flex w-[360px] shrink-0 flex-col gap-4 overflow-y-auto border-r border-[#235763] bg-[#0B2227] p-5 xl:w-[400px]">
          {demoMode ? (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-[#73784A] bg-[#17424C] px-3 py-2 text-[11px] font-bold text-[#E6FF58]">
              <span>Demo Corridor Active (IITM Chennai)</span>
              <button
                type="button"
                onClick={useBrowserOrigin}
                className="inline-flex items-center gap-1 rounded-lg bg-[#E6FF58] px-2 py-1 text-[10px] font-extrabold text-[#102F36]"
              >
                <Crosshair className="h-3 w-3" /> Use My GPS
              </button>
            </div>
          ) : null}

          {/* Quick Corridor Presets */}
          <div>
            <p className="mb-1.5 text-[11px] font-bold tracking-wider text-[#9EC0C4] uppercase">
              Pre-Ingested Tamil Nadu Corridors
            </p>
            <div className="flex flex-wrap gap-1.5">
              {CORRIDOR_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => {
                    setDemoMode(true);
                    setOriginQuery(p.orig.name);
                    setOriginCoord({ lat: p.orig.lat, lon: p.orig.lon });
                    setDestQuery(p.dest.name);
                    setDestCoord({ lat: p.dest.lat, lon: p.dest.lon });
                  }}
                  className="rounded-lg border border-[#235763] bg-[#102F36] px-2.5 py-1 text-[11px] font-semibold text-[#D8EFF0] hover:border-[#E6FF58]"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {/* Origin & Destination Inputs */}
          <div className="space-y-2.5 rounded-2xl border border-[#235763] bg-[#102F36] p-4">
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-bold text-[#9EC0C4] uppercase">Origin</label>
                <button
                  type="button"
                  onClick={useBrowserOrigin}
                  className="text-[10px] font-bold text-[#E6FF58] hover:underline"
                >
                  Use Browser Location
                </button>
              </div>
              <div className="flex items-center gap-2 rounded-xl border border-[#235763] bg-[#0B2227] px-3 py-2">
                <MapPin className="h-4 w-4 text-[#D8EFF0]" />
                <input
                  value={originQuery}
                  onChange={(e) => {
                    setOriginQuery(e.target.value);
                    void runPlaceSearch(e.target.value, "origin");
                  }}
                  className="w-full bg-transparent text-sm text-[#F4F3E9] focus:outline-none"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-bold text-[#9EC0C4] uppercase">Destination</label>
              <div className="flex items-center gap-2 rounded-xl border border-[#235763] bg-[#0B2227] px-3 py-2">
                <Search className="h-4 w-4 text-[#E6FF58]" />
                <input
                  value={destQuery}
                  onChange={(e) => {
                    setDestQuery(e.target.value);
                    void runPlaceSearch(e.target.value, "dest");
                  }}
                  className="w-full bg-transparent text-sm text-[#F4F3E9] focus:outline-none"
                />
              </div>
            </div>

            {searchResults.length > 0 && activeSearchField ? (
              <div className="max-h-40 divide-y divide-[#235763] overflow-y-auto rounded-xl border border-[#235763] bg-[#0B2227]">
                {searchResults.map((item, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => {
                      if (activeSearchField === "origin") {
                        setDemoMode(false);
                        setOriginQuery(item.name);
                        setOriginCoord({ lat: item.lat, lon: item.lon });
                      } else {
                        setDestQuery(item.name);
                        setDestCoord({ lat: item.lat, lon: item.lon });
                      }
                      setSearchResults([]);
                      setActiveSearchField(null);
                    }}
                    className="block w-full px-3 py-2 text-left text-xs text-[#D8EFF0] hover:bg-[#17424C]"
                  >
                    <p className="font-bold text-[#F4F3E9]">{item.name}</p>
                    <p className="truncate text-[11px] text-[#9EC0C4]">{item.display_name}</p>
                  </button>
                ))}
              </div>
            ) : null}

            {vehicleCategory === "heavy_vehicle" ? (
              <div className="grid grid-cols-3 gap-2 pt-1">
                <div>
                  <label className="text-[10px] text-[#9EC0C4]">Height (m)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={hgvSpecs.height_m}
                    onChange={(e) => setHgvSpecs({ ...hgvSpecs, height_m: parseFloat(e.target.value) || 3.8 })}
                    className="w-full rounded-lg border border-[#235763] bg-[#0B2227] px-2 py-1 text-xs"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-[#9EC0C4]">Weight (t)</label>
                  <input
                    type="number"
                    step="0.5"
                    value={hgvSpecs.weight_tons}
                    onChange={(e) => setHgvSpecs({ ...hgvSpecs, weight_tons: parseFloat(e.target.value) || 12.0 })}
                    className="w-full rounded-lg border border-[#235763] bg-[#0B2227] px-2 py-1 text-xs"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-[#9EC0C4]">Width (m)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={hgvSpecs.width_m}
                    onChange={(e) => setHgvSpecs({ ...hgvSpecs, width_m: parseFloat(e.target.value) || 2.4 })}
                    className="w-full rounded-lg border border-[#235763] bg-[#0B2227] px-2 py-1 text-xs"
                  />
                </div>
              </div>
            ) : null}

            <button
              type="button"
              onClick={handleAnalyze}
              disabled={analyzing}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#E6FF58] py-3 text-sm font-extrabold text-[#102F36] hover:bg-[#CBE43B] disabled:opacity-50"
            >
              <Navigation className="h-4 w-4" />
              {analyzing ? "Evaluating Constraints & Risk..." : "Compare Route Alternatives"}
            </button>
          </div>

          {mapLoadError ? (
            <div className="flex items-start gap-2 rounded-xl border border-[#D97706]/40 bg-[#D97706]/15 p-3 text-xs text-[#FDE68A]">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Map overlay unavailable: {mapLoadError}</span>
            </div>
          ) : null}

          {errorMsg ? (
            <div className="flex items-start gap-2 rounded-xl border border-[#DC2626]/40 bg-[#DC2626]/15 p-3 text-xs text-[#FCA5A5]">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          ) : null}

          {analysis?.tradeoff_explanation ? (
            <div
              className={`rounded-2xl p-3.5 text-xs ${
                analysis.route_status === "NO_COMPLIANT_ROUTE"
                  ? "border border-[#DC2626] bg-[#FEE2E2] text-[#7F1D1D]"
                  : "bg-[#D8EFF0] text-[#102F36]"
              }`}
            >
              <p className="flex items-center gap-1.5 font-extrabold uppercase">
                <ShieldCheck className="h-4 w-4" />
                {analysis.route_status === "NO_COMPLIANT_ROUTE"
                  ? "No Compliant Route Found"
                  : "Decision-Support Trade-Off"}
              </p>
              <p className="mt-1 leading-relaxed font-medium">{analysis.tradeoff_explanation}</p>
            </div>
          ) : null}

          {/* Alternative Route Comparison Cards */}
          <div className="space-y-2.5">
            {(analysis?.routes || []).map((rt) => {
              const selected = rt.route_id === selectedRouteId;
              const recommended = rt.route_id === analysis?.recommended_route_id;
              const badgeTier =
                rt.route_risk_label === "LOW" ||
                rt.route_risk_label === "MEDIUM" ||
                rt.route_risk_label === "HIGH" ||
                rt.route_risk_label === "PROHIBITED"
                  ? rt.route_risk_label
                  : "UNKNOWN";
              return (
                <button
                  key={rt.route_id}
                  type="button"
                  onClick={() => setSelectedRouteId(rt.route_id)}
                  className={`w-full rounded-2xl border p-3.5 text-left transition ${
                    selected
                      ? "border-[#E6FF58] bg-[#17424C]"
                      : "border-[#235763] bg-[#102F36] hover:border-[#9EC0C4]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-extrabold text-[#E6FF58]">
                      Route {rt.alternative_index + 1} {recommended ? "• LOWER RISK OPTION" : ""}
                    </span>
                    <RiskBadge tier={badgeTier} size="sm" />
                  </div>
                  <p className="font-mono-tabular mt-1.5 text-sm font-bold text-[#F4F3E9]">
                    {(rt.distance_m / 1000).toFixed(1)} km • {Math.round(rt.duration_s / 60)} min •{" "}
                    {rt.composite_risk_score != null
                      ? `Heuristic ${rt.composite_risk_score}/100`
                      : "Insufficient Coverage"}
                  </p>
                  <p className="mt-1 text-[11px] text-[#9EC0C4]">
                    High-Risk Segments: {rt.high_risk_segment_count} • Corridor Coverage: {rt.known_coverage_pct}%
                  </p>
                  {rt.outside_corridor_coverage ? (
                    <p className="mt-1 text-[11px] font-semibold text-[#FDE68A]">
                      Partially/fully outside pre-ingested Tamil Nadu corridors — verify local road signage.
                    </p>
                  ) : null}
                  {!rt.vehicle_compatible ? (
                    <p className="mt-1 text-[11px] font-bold text-[#FCA5A5]">
                      Prohibited for {vehicleCategory.replace("_", " ")}:{" "}
                      {(rt.prohibition_reasons || [])[0] || "Restricted segment encountered."}
                    </p>
                  ) : null}
                </button>
              );
            })}
          </div>

          {/* Recharts Route Exposure Comparison */}
          {chartData.length > 0 ? (
            <div className="rounded-2xl border border-[#235763] bg-[#102F36] p-3.5">
              <p className="mb-2 text-[11px] font-bold tracking-wider text-[#D8EFF0] uppercase">
                Risk Exposure Comparison (km)
              </p>
              <div className="h-44 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <XAxis dataKey="name" stroke="#9EC0C4" fontSize={11} />
                    <YAxis stroke="#9EC0C4" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "#0B2227", borderColor: "#235763", fontSize: 12 }} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="Low" stackId="a" fill="#16A34A" />
                    <Bar dataKey="Medium" stackId="a" fill="#D97706" />
                    <Bar dataKey="High" stackId="a" fill="#DC2626" />
                    <Bar dataKey="Unknown" stackId="a" fill="#64748B" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          ) : null}
        </section>

        {/* Center Interactive Map + Overlay Segment Inspector */}
        <section className="relative min-w-0 flex-1">
          <WebRiskMap
            center={[originCoord.lon, originCoord.lat]}
            roadSegmentsGeoJson={segmentsGeoJson}
            routes={analysis?.routes}
            selectedRouteId={selectedRouteId}
            hazards={hazards}
            onSelectSegment={(sid) => setSelectedSegmentId(sid)}
          />
          {selectedSegmentId ? (
            <div className="absolute top-0 right-0 bottom-0 z-20">
              <SegmentProfileDrawer
                segmentId={selectedSegmentId}
                vehicleCategory={vehicleCategory}
                onClose={() => setSelectedSegmentId(null)}
              />
            </div>
          ) : null}
        </section>
      </div>
    </DesktopShell>
  );
}
