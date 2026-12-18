"""Pluggable Routing Provider: OpenRouteService (Car + HGV) with zero-key OSRM fallback, bounded retries & cache."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from backend.app.config import get_settings
from backend.app.observability import metrics_registry

logger = logging.getLogger("saferoute.routing")

ORS_BASE_URL = "https://api.openrouteservice.org/v2/directions"
OSRM_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
USER_AGENT = "SafeRouteAI-Router/1.0"
_HTTP_SEMAPHORE = asyncio.Semaphore(6)
_ROUTE_CACHE_TTL_S = 180.0


class RoutingService:
    def __init__(self, timeout_s: float = 12.0) -> None:
        self.timeout_s = timeout_s
        self._cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}

    async def generate_routes(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_category: str = "car",
        height_m: Optional[float] = None,
        weight_tons: Optional[float] = None,
        width_m: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        settings = get_settings()
        cache_key = (
            f"{origin_lat:.4f},{origin_lon:.4f}->{dest_lat:.4f},{dest_lon:.4f}"
            f"|{vehicle_category}|{height_m}|{weight_tons}|{width_m}"
        )
        now_m = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and (now_m - cached[0]) < _ROUTE_CACHE_TTL_S:
            return [dict(r) for r in cached[1]]

        ors_key = (settings.ORS_API_KEY or "").strip()
        routes: Optional[List[Dict[str, Any]]] = None
        if ors_key:
            try:
                routes = await self._fetch_ors(
                    ors_key=ors_key,
                    origin_lat=origin_lat,
                    origin_lon=origin_lon,
                    dest_lat=dest_lat,
                    dest_lon=dest_lon,
                    vehicle_category=vehicle_category,
                    height_m=height_m,
                    weight_tons=weight_tons,
                    width_m=width_m,
                )
            except Exception:
                metrics_registry.record_provider_failure("openrouteservice")
                logger.warning("OpenRouteService failed; falling back to OSRM")

        if routes is None:
            routes = await self._fetch_osrm(
                origin_lat=origin_lat,
                origin_lon=origin_lon,
                dest_lat=dest_lat,
                dest_lon=dest_lon,
                vehicle_category=vehicle_category,
            )

        if len(self._cache) > 128:
            self._cache.clear()
        self._cache[cache_key] = (now_m, routes)
        return [dict(r) for r in routes]

    async def _fetch_ors(
        self,
        ors_key: str,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_category: str,
        height_m: Optional[float],
        weight_tons: Optional[float],
        width_m: Optional[float],
    ) -> List[Dict[str, Any]]:
        profile = "driving-hgv" if vehicle_category == "heavy_vehicle" else "driving-car"
        url = f"{ORS_BASE_URL}/{profile}/geojson"
        body: Dict[str, Any] = {
            "coordinates": [[origin_lon, origin_lat], [dest_lon, dest_lat]],
            "alternative_routes": {"target_count": 3, "weight_factor": 1.4, "share_factor": 0.6},
            "instructions": True,
        }
        if profile == "driving-hgv":
            restrictions: Dict[str, Any] = {}
            if height_m:
                restrictions["height"] = height_m
            if weight_tons:
                restrictions["weight"] = weight_tons
            if width_m:
                restrictions["width"] = width_m
            if restrictions:
                body["options"] = {"vehicle_type": "hgv", "profile_params": {"restrictions": restrictions}}

        headers = {"Authorization": ors_key, "Content-Type": "application/json", "User-Agent": USER_AGENT}
        async with _HTTP_SEMAPHORE:
            async with httpx.AsyncClient(headers=headers, timeout=self.timeout_s) as client:
                resp = await client.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()

        routes_out: List[Dict[str, Any]] = []
        for idx, feat in enumerate(data.get("features", [])):
            props = feat.get("properties", {})
            summary = props.get("summary", {})
            steps = []
            for seg in props.get("segments", []):
                for st in seg.get("steps", []):
                    steps.append(
                        {
                            "instruction": st.get("instruction", "Continue"),
                            "distance_m": float(st.get("distance", 0.0)),
                            "duration_s": float(st.get("duration", 0.0)),
                            "name": st.get("name", ""),
                        }
                    )
            routes_out.append(
                {
                    "alternative_index": idx,
                    "provider": f"openrouteservice_{profile}",
                    "hgv_restriction_check_required": False,
                    "distance_m": float(summary.get("distance", 0.0)),
                    "duration_s": float(summary.get("duration", 0.0)),
                    "geometry": feat.get("geometry"),
                    "steps": steps,
                }
            )
        return routes_out

    async def _fetch_osrm(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_category: str,
    ) -> List[Dict[str, Any]]:
        settings = get_settings()
        url = f"{OSRM_BASE_URL}/{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
        params = {
            "alternatives": "true",
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
        }
        max_attempts = max(1, settings.EXTERNAL_HTTP_MAX_RETRIES + 1)
        data: Optional[Dict[str, Any]] = None
        for attempt in range(max_attempts):
            try:
                async with _HTTP_SEMAPHORE:
                    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
                        resp = await client.get(url, params=params)
                        resp.raise_for_status()
                        data = resp.json()
                break
            except Exception:
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.25 * (attempt + 1))
                else:
                    metrics_registry.record_provider_failure("osrm")
                    logger.warning("OSRM routing provider failed after retries")
                    raise

        if (data or {}).get("code") != "Ok" or not (data or {}).get("routes"):
            metrics_registry.record_provider_failure("osrm")
            raise RuntimeError("OSRM routing returned non-Ok response")

        routes_out: List[Dict[str, Any]] = []
        for idx, rt in enumerate((data or {})["routes"]):
            steps = []
            for leg in rt.get("legs", []):
                for st in leg.get("steps", []):
                    maneuver = st.get("maneuver", {})
                    m_type = maneuver.get("type", "continue").replace("_", " ")
                    m_mod = maneuver.get("modifier", "")
                    road_name = st.get("name") or "unnamed road"
                    instr = f"{m_type.title()} {m_mod} onto {road_name}".strip()
                    steps.append(
                        {
                            "instruction": instr,
                            "distance_m": float(st.get("distance", 0.0)),
                            "duration_s": float(st.get("duration", 0.0)),
                            "name": road_name,
                            "location": maneuver.get("location"),
                        }
                    )
            routes_out.append(
                {
                    "alternative_index": idx,
                    "provider": "osrm_public_fallback",
                    "hgv_restriction_check_required": vehicle_category == "heavy_vehicle",
                    "distance_m": float(rt.get("distance", 0.0)),
                    "duration_s": float(rt.get("duration", 0.0)),
                    "geometry": rt.get("geometry"),
                    "steps": steps,
                }
            )
        return routes_out
