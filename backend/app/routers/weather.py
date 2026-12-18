"""Weather API endpoint."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.app.db.mongo import get_database
from backend.app.services.weather_service import WeatherService

router = APIRouter(prefix="/weather", tags=["Weather"])
_weather_service = WeatherService()


@router.get("/current")
async def get_current_weather(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    res = await _weather_service.get_weather(db=db, lat=lat, lon=lon)
    if res.get("status") != "ok":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Live weather service unavailable: {res.get('error', 'unknown error')}",
        )
    return res
