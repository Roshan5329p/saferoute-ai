"""Live Weather Service backed by Open-Meteo with bounded retries, concurrency cap, and MongoDB cache."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx

from backend.app.config import get_settings
from backend.app.observability import metrics_registry

logger = logging.getLogger("saferoute.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL_MINUTES = 15
USER_AGENT = "SafeRouteAI-Weather/1.0"
_HTTP_SEMAPHORE = asyncio.Semaphore(6)


def map_wmo_to_canonical(wmo_code: Optional[int], rain_mm: float = 0.0) -> str:
    if wmo_code is None:
        return "other"
    if wmo_code == 0:
        return "fine"
    if wmo_code in {1, 2, 3}:
        return "cloudy"
    if wmo_code in {45, 48}:
        return "mist_fog"
    if wmo_code in {51, 53, 55, 61, 80}:
        return "heavy_rain" if rain_mm >= 5.0 else "light_rain"
    if wmo_code in {63, 65, 81, 82, 95}:
        return "heavy_rain"
    if wmo_code in {56, 57, 66, 67, 96, 99}:
        return "hail_sleet"
    if wmo_code in {71, 73, 75, 77, 85, 86}:
        return "snow"
    return "other"


class WeatherService:
    def __init__(self, timeout_s: float = 8.0) -> None:
        self.timeout_s = timeout_s

    @staticmethod
    def cell_key(lat: float, lon: float) -> str:
        return f"{round(lat, 2):.2f}:{round(lon, 2):.2f}"

    async def get_weather(self, db: Any, lat: float, lon: float) -> Dict[str, Any]:
        settings = get_settings()
        key = self.cell_key(lat, lon)
        now = datetime.now(timezone.utc)

        cached = await db["weather_observations"].find_one({"cell_key": key}, {"_id": 0})
        if cached:
            expires_at = cached.get("expires_at")
            if isinstance(expires_at, datetime):
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at > now:
                    out = dict(cached)
                    out["status"] = "ok"
                    out["cache_hit"] = True
                    out["observed_at_utc"] = (
                        out["observed_at"].isoformat() if isinstance(out.get("observed_at"), datetime) else out.get("observed_at")
                    )
                    out.pop("observed_at", None)
                    out.pop("expires_at", None)
                    out.pop("location", None)
                    return out

        params: Dict[str, float | str] = {
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "current": "temperature_2m,precipitation,rain,weather_code,visibility,is_day",
            "timezone": "UTC",
        }
        payload: Optional[Dict[str, Any]] = None
        last_failed = False
        max_attempts = max(1, settings.EXTERNAL_HTTP_MAX_RETRIES + 1)
        for attempt in range(max_attempts):
            try:
                async with _HTTP_SEMAPHORE:
                    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=self.timeout_s) as client:
                        resp = await client.get(OPEN_METEO_URL, params=params)
                        resp.raise_for_status()
                        payload = resp.json()
                last_failed = False
                break
            except Exception:
                last_failed = True
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.2 * (attempt + 1))

        if last_failed or payload is None:
            metrics_registry.record_provider_failure("open-meteo")
            logger.warning("Open-Meteo weather request failed for cell=%s", key)
            # Never invent live weather or leak raw exception details to clients
            return {
                "status": "unavailable",
                "cache_hit": False,
                "cell_key": key,
                "source": "open-meteo",
                "error": "Live weather service unavailable.",
                "observed_at_utc": now.isoformat(),
            }

        cur = payload.get("current") or {}
        wmo = cur.get("weather_code")
        rain_mm = float(cur.get("rain") or 0.0)
        precip_mm = float(cur.get("precipitation") or 0.0)
        visibility_m = cur.get("visibility")
        temp_c = cur.get("temperature_2m")
        is_day = bool(cur.get("is_day", 1))

        canonical_weather = map_wmo_to_canonical(int(wmo) if wmo is not None else None, rain_mm=rain_mm)
        is_wet = (rain_mm > 0.1) or (precip_mm > 0.1) or (canonical_weather in {"light_rain", "heavy_rain", "hail_sleet"})
        road_surface = "wet" if is_wet else "dry"
        light_condition = "daylight" if is_day else "dark_unknown"

        obs_doc = {
            "cell_key": key,
            "location": {"type": "Point", "coordinates": [float(lon), float(lat)]},
            "source": "open-meteo",
            "temperature_c": float(temp_c) if temp_c is not None else None,
            "precipitation_mm": precip_mm,
            "rain_mm": rain_mm,
            "wmo_code": int(wmo) if wmo is not None else None,
            "canonical_weather": canonical_weather,
            "road_surface": road_surface,
            "visibility_m": float(visibility_m) if visibility_m is not None else None,
            "is_day": is_day,
            "light_condition": light_condition,
            "observed_at": now,
            "expires_at": now + timedelta(minutes=CACHE_TTL_MINUTES),
        }
        await db["weather_observations"].update_one({"cell_key": key}, {"$set": obs_doc}, upsert=True)

        return {
            "status": "ok",
            "cache_hit": False,
            "cell_key": key,
            "source": "open-meteo",
            "temperature_c": obs_doc["temperature_c"],
            "precipitation_mm": obs_doc["precipitation_mm"],
            "rain_mm": obs_doc["rain_mm"],
            "wmo_code": obs_doc["wmo_code"],
            "canonical_weather": canonical_weather,
            "road_surface": road_surface,
            "visibility_m": obs_doc["visibility_m"],
            "is_day": is_day,
            "light_condition": light_condition,
            "observed_at_utc": now.isoformat(),
        }
