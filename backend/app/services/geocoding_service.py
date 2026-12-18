"""Geocoding (Photon autocomplete) & Reverse Geocoding (Nominatim) with retries, concurrency cap, and TTL cache."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from backend.app.config import get_settings
from backend.app.observability import metrics_registry

logger = logging.getLogger("saferoute.geocoder")

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "SafeRouteAI-Geocoder/1.0 (IITM-RoadSafety-Hackathon)"
_HTTP_SEMAPHORE = asyncio.Semaphore(6)
_CACHE_TTL_S = 300.0


class GeocodingService:
    def __init__(self, timeout_s: float = 8.0) -> None:
        self.timeout_s = timeout_s
        self._nominatim_lock = asyncio.Lock()
        self._last_nominatim_ts = 0.0
        self._search_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
        self._reverse_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    async def search(
        self,
        query: str,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        limit: int = 6,
    ) -> List[Dict[str, Any]]:
        settings = get_settings()
        q_norm = query.strip()
        bias_key = f"{round(lat, 2)}:{round(lon, 2)}" if (lat is not None and lon is not None) else "global"
        cache_key = f"{q_norm.lower()}|{bias_key}|{limit}"
        now_m = time.monotonic()
        cached = self._search_cache.get(cache_key)
        if cached and (now_m - cached[0]) < _CACHE_TTL_S:
            return cached[1]

        params: Dict[str, Any] = {"q": q_norm, "limit": limit}
        if lat is not None and lon is not None:
            params["lat"] = lat
            params["lon"] = lon

        max_attempts = max(1, settings.EXTERNAL_HTTP_MAX_RETRIES + 1)
        data: Optional[Dict[str, Any]] = None
        for attempt in range(max_attempts):
            try:
                async with _HTTP_SEMAPHORE:
                    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
                        resp = await client.get(PHOTON_URL, params=params)
                        resp.raise_for_status()
                        data = resp.json()
                break
            except Exception:
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.2 * (attempt + 1))
                else:
                    metrics_registry.record_provider_failure("photon")
                    logger.warning("Photon geocoding failed")
                    raise

        results: List[Dict[str, Any]] = []
        for feat in (data or {}).get("features", []):
            coords = feat.get("geometry", {}).get("coordinates", [])
            props = feat.get("properties", {})
            if len(coords) < 2:
                continue
            label_parts = [
                props.get("name"),
                props.get("street"),
                props.get("city") or props.get("district") or props.get("county"),
                props.get("state"),
                props.get("country"),
            ]
            display_name = ", ".join(str(p) for p in label_parts if p)
            results.append(
                {
                    "name": props.get("name") or display_name or q_norm,
                    "display_name": display_name or props.get("name") or q_norm,
                    "lat": float(coords[1]),
                    "lon": float(coords[0]),
                    "osm_type": props.get("osm_type"),
                    "osm_id": props.get("osm_id"),
                    "category": props.get("osm_value") or props.get("osm_key"),
                    "provider": "photon_osm",
                }
            )
        if len(self._search_cache) > 256:
            self._search_cache.clear()
        self._search_cache[cache_key] = (now_m, results)
        return results

    async def reverse(self, lat: float, lon: float) -> Dict[str, Any]:
        settings = get_settings()
        cache_key = f"{round(lat, 4):.4f}:{round(lon, 4):.4f}"
        now_m = time.monotonic()
        cached = self._reverse_cache.get(cache_key)
        if cached and (now_m - cached[0]) < _CACHE_TTL_S:
            return cached[1]

        # Respect Nominatim 1 req/s usage policy
        async with self._nominatim_lock:
            elapsed = time.monotonic() - self._last_nominatim_ts
            if elapsed < 1.05:
                await asyncio.sleep(1.05 - elapsed)
            params: Dict[str, str | int | float] = {
                "format": "jsonv2",
                "lat": lat,
                "lon": lon,
                "zoom": 17,
                "addressdetails": 1,
            }
            max_attempts = max(1, settings.EXTERNAL_HTTP_MAX_RETRIES + 1)
            data: Optional[Dict[str, Any]] = None
            for attempt in range(max_attempts):
                try:
                    async with _HTTP_SEMAPHORE:
                        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
                            resp = await client.get(NOMINATIM_REVERSE_URL, params=params)
                            resp.raise_for_status()
                            data = resp.json()
                    break
                except Exception:
                    if attempt + 1 < max_attempts:
                        await asyncio.sleep(0.3 * (attempt + 1))
                    else:
                        metrics_registry.record_provider_failure("nominatim")
                        logger.warning("Nominatim reverse geocoding failed")
                        raise
            self._last_nominatim_ts = time.monotonic()

        out = {
            "lat": float((data or {}).get("lat", lat)),
            "lon": float((data or {}).get("lon", lon)),
            "display_name": (data or {}).get("display_name", f"{lat:.5f}, {lon:.5f}"),
            "address": (data or {}).get("address", {}),
            "provider": "nominatim_osm",
        }
        if len(self._reverse_cache) > 256:
            self._reverse_cache.clear()
        self._reverse_cache[cache_key] = (now_m, out)
        return out
