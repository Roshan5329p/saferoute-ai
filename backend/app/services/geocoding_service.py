"""Geocoding (Photon autocomplete) & Reverse Geocoding (Nominatim) services."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List

import httpx

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "SafeRouteAI-Geocoder/1.0 (IITM-RoadSafety-Hackathon)"


class GeocodingService:
    def __init__(self, timeout_s: float = 8.0) -> None:
        self.timeout_s = timeout_s
        self._nominatim_lock = asyncio.Lock()
        self._last_nominatim_ts = 0.0

    async def search(
        self,
        query: str,
        lat: float = 12.9915,
        lon: float = 80.2337,
        limit: int = 6,
    ) -> List[Dict[str, Any]]:
        params = {
            "q": query.strip(),
            "lat": lat,
            "lon": lon,
            "limit": limit,
        }
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
            resp = await client.get(PHOTON_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

        results: List[Dict[str, Any]] = []
        for feat in data.get("features", []):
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
                    "name": props.get("name") or display_name or query,
                    "display_name": display_name or props.get("name") or query,
                    "lat": float(coords[1]),
                    "lon": float(coords[0]),
                    "osm_type": props.get("osm_type"),
                    "osm_id": props.get("osm_id"),
                    "category": props.get("osm_value") or props.get("osm_key"),
                    "provider": "photon_osm",
                }
            )
        return results

    async def reverse(self, lat: float, lon: float) -> Dict[str, Any]:
        # Respect Nominatim 1 req/s usage policy
        async with self._nominatim_lock:
            elapsed = time.monotonic() - self._last_nominatim_ts
            if elapsed < 1.05:
                await asyncio.sleep(1.05 - elapsed)
            params = {
                "format": "jsonv2",
                "lat": lat,
                "lon": lon,
                "zoom": 17,
                "addressdetails": 1,
            }
            async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
                resp = await client.get(NOMINATIM_REVERSE_URL, params=params)
                resp.raise_for_status()
                data = resp.json()
            self._last_nominatim_ts = time.monotonic()

        return {
            "lat": float(data.get("lat", lat)),
            "lon": float(data.get("lon", lon)),
            "display_name": data.get("display_name", f"{lat:.5f}, {lon:.5f}"),
            "address": data.get("address", {}),
            "provider": "nominatim_osm",
        }
