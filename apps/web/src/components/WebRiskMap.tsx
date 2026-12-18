"use client";

import React, { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { AnalyzedRoute, HazardSummary, RoadSegmentsGeoJson } from "@/lib/types";

interface WebRiskMapProps {
  center?: [number, number]; // [lon, lat]
  zoom?: number;
  roadSegmentsGeoJson?: RoadSegmentsGeoJson | null;
  routes?: AnalyzedRoute[];
  selectedRouteId?: string | null;
  hazards?: HazardSummary[];
  onSelectSegment?: (segmentId: string) => void;
}

export function WebRiskMap({
  center = [80.2337, 12.9915],
  zoom = 12,
  roadSegmentsGeoJson,
  routes,
  selectedRouteId,
  hazards = [],
  onSelectSegment,
}: WebRiskMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const readyRef = useRef(false);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const onSelectRef = useRef(onSelectSegment);

  useEffect(() => {
    onSelectRef.current = onSelectSegment;
  }, [onSelectSegment]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: "https://tiles.openfreemap.org/styles/liberty",
      center,
      zoom,
    });
    map.addControl(new maplibregl.NavigationControl(), "top-right");

    map.on("load", () => {
      readyRef.current = true;
      map.addSource("road-segments", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "road-segments-line",
        type: "line",
        source: "road-segments",
        paint: {
          "line-color": [
            "match",
            ["get", "road_geometry"],
            "sharp_curve",
            "#DC2626",
            "slight_curve",
            "#D97706",
            "#16A34A",
          ],
          "line-width": 4,
          "line-opacity": 0.72,
        },
      });

      map.addSource("alt-routes", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "alt-routes-line",
        type: "line",
        source: "alt-routes",
        paint: {
          "line-color": "#9EC0C4",
          "line-width": 4,
          "line-dasharray": [2, 1.5],
          "line-opacity": 0.65,
        },
      });

      map.addSource("selected-route-segments", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "selected-route-casing",
        type: "line",
        source: "selected-route-segments",
        paint: {
          "line-color": "#102F36",
          "line-width": 9,
          "line-opacity": 0.8,
        },
      });
      map.addLayer({
        id: "selected-route-line",
        type: "line",
        source: "selected-route-segments",
        paint: {
          "line-color": ["coalesce", ["get", "risk_color"], "#64748B"],
          "line-width": 5.5,
          "line-opacity": 0.98,
        },
      });

      const handleClick = (e: maplibregl.MapLayerMouseEvent) => {
        const feat = e.features?.[0];
        const sid = feat?.properties?.segment_id;
        if (sid && onSelectRef.current) {
          onSelectRef.current(String(sid));
        }
      };

      map.on("click", "road-segments-line", handleClick);
      map.on("click", "selected-route-line", handleClick);
      map.on("mouseenter", "road-segments-line", () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", "road-segments-line", () => (map.getCanvas().style.cursor = ""));
      map.on("mouseenter", "selected-route-line", () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", "selected-route-line", () => (map.getCanvas().style.cursor = ""));
    });

    mapRef.current = map;
    return () => {
      markersRef.current.forEach((m) => m.remove());
      map.remove();
      mapRef.current = null;
      readyRef.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !readyRef.current) return;

    const segSrc = map.getSource("road-segments") as maplibregl.GeoJSONSource | undefined;
    if (segSrc && roadSegmentsGeoJson) {
      segSrc.setData(roadSegmentsGeoJson as GeoJSON.FeatureCollection);
    }

    const selected = (routes || []).find((r) => r.route_id === selectedRouteId) || routes?.[0];
    const altFeatures: GeoJSON.Feature[] = (routes || [])
      .filter((r) => !selected || r.route_id !== selected.route_id)
      .map((r) => ({
        type: "Feature",
        geometry: r.geometry,
        properties: { route_id: r.route_id },
      }));

    const altSrc = map.getSource("alt-routes") as maplibregl.GeoJSONSource | undefined;
    if (altSrc) {
      altSrc.setData({ type: "FeatureCollection", features: altFeatures });
    }

    const selectedSegFeatures: GeoJSON.Feature[] = (selected?.segments || []).map((s) => ({
      type: "Feature",
      geometry: s.geometry,
      properties: {
        segment_id: s.segment_id,
        final_risk_tier: s.final_risk_tier,
        risk_color: s.risk_color,
      },
    }));

    const selSrc = map.getSource("selected-route-segments") as maplibregl.GeoJSONSource | undefined;
    if (selSrc) {
      selSrc.setData({ type: "FeatureCollection", features: selectedSegFeatures });
      if (selectedSegFeatures.length > 0) {
        const bounds = new maplibregl.LngLatBounds();
        (selected?.segments || []).forEach((seg) => {
          seg.geometry.coordinates.forEach((c) => bounds.extend(c));
        });
        if (!bounds.isEmpty()) {
          map.fitBounds(bounds, { padding: 56, duration: 500 });
        }
      }
    }
  }, [roadSegmentsGeoJson, routes, selectedRouteId]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    hazards.forEach((h) => {
      const coords = h.location?.coordinates;
      if (!coords || coords.length < 2) return;
      const el = document.createElement("div");
      el.className = "h-3.5 w-3.5 rounded-full border-2 border-white shadow-md cursor-pointer";
      el.style.backgroundColor = h.status === "verified" ? "#DC2626" : "#D97706";

      // Build popup DOM nodes with textContent (XSS-safe — never inject HTML strings)
      const popupNode = document.createElement("div");
      popupNode.style.color = "#102F36";
      popupNode.style.fontSize = "12px";

      const titleEl = document.createElement("strong");
      titleEl.textContent = String(h.category || "hazard").replace(/_/g, " ");
      popupNode.appendChild(titleEl);
      popupNode.appendChild(document.createElement("br"));

      const statusSpan = document.createElement("span");
      statusSpan.textContent = `${h.status === "verified" ? "Verified Hazard" : "Unverified Report"} (${
        h.freshness_status || "unknown"
      })`;
      popupNode.appendChild(statusSpan);

      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([coords[0], coords[1]])
        .setPopup(new maplibregl.Popup({ offset: 12 }).setDOMContent(popupNode))
        .addTo(map);
      markersRef.current.push(marker);
    });
  }, [hazards]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#102F36]">
      <div ref={containerRef} className="h-full w-full" />

      <div className="pointer-events-none absolute top-4 left-4 flex flex-wrap items-center gap-3 rounded-xl border border-[#235763] bg-[#102F36]/92 px-3.5 py-2 text-xs text-[#F4F3E9] shadow-lg backdrop-blur">
        <span className="flex items-center gap-1.5 font-semibold">
          <span className="h-2.5 w-2.5 rounded-full bg-[#16A34A]" /> Low Risk
        </span>
        <span className="flex items-center gap-1.5 font-semibold">
          <span className="h-2.5 w-2.5 rounded-full bg-[#D97706]" /> Medium Risk
        </span>
        <span className="flex items-center gap-1.5 font-semibold">
          <span className="h-2.5 w-2.5 rounded-full bg-[#DC2626]" /> High Risk
        </span>
        <span className="flex items-center gap-1.5 font-semibold">
          <span className="h-2.5 w-2.5 rounded-full bg-[#64748B]" /> Unknown Data
        </span>
      </div>
    </div>
  );
}
