"""Codebooks and canonical feature mappers for SafeRoute AI ML models.

Provides explicit mappings for:
1. NHAI / IRC:53-2012 Form A coding (primary India-native dataset)
2. UK DfT STATS19 coding (auxiliary cross-domain rural speed-severity dataset)
3. Canonical SafeRoute API inputs -> model feature frames + missing/out-of-domain checks.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

SEVERITY_LABELS: Dict[int, str] = {
    0: "LOW",
    1: "MEDIUM",
    2: "HIGH",
}
SEVERITY_ORDER: List[str] = ["LOW", "MEDIUM", "HIGH"]

# ---------------------------------------------------------------------------
# NHAI (IRC:53-2012 Form A / Khanum et al. Zenodo 10.5281/zenodo.16946653)
# ---------------------------------------------------------------------------

NHAI_SEVERITY_TO_TIER: Dict[int, int] = {
    1: 2,  # Fatal -> HIGH
    2: 1,  # Grievous Injury -> MEDIUM
    3: 0,  # Minor Injury -> LOW
    4: 0,  # No Injury / Property Damage Only -> LOW
}

NHAI_SEVERITY_RAW_NAMES: Dict[int, str] = {
    1: "fatal",
    2: "grievous_injury",
    3: "minor_injury",
    4: "no_injury_pdo",
}

NHAI_AREA_TYPE: Dict[int, str] = {
    1: "urban",
    2: "rural",
}

NHAI_ROAD_FEATURE: Dict[int, str] = {
    1: "single_lane",
    2: "two_lane",
    3: "three_plus_undivided",
    4: "four_plus_divided",
}

NHAI_ROAD_GEOMETRY: Dict[int, str] = {
    1: "straight",
    2: "slight_curve",
    3: "sharp_curve",
    4: "flat",
    5: "gentle_incline",
    6: "steep_incline",
    7: "hump",
    8: "dip",
}

NHAI_WEATHER: Dict[int, str] = {
    1: "fine",
    2: "mist_fog",
    3: "cloudy",
    4: "light_rain",
    5: "heavy_rain",
    6: "hail_sleet",
    7: "snow",
    8: "strong_wind",
    9: "dust_storm",
    10: "very_hot",
    11: "very_cold",
    12: "other",
}

# IRC:53 Vehicle Type Involved (J) -> SafeRoute canonical vehicle category
NHAI_VEHICLE_TO_CATEGORY: Dict[int, str] = {
    1: "car",            # Car / Jeep / Van / Taxi
    2: "car",            # SUV / MUV / LMV
    3: "heavy_vehicle",  # Bus
    4: "heavy_vehicle",  # Mini Bus / LCV passenger
    5: "heavy_vehicle",  # Truck / Lorry
    6: "two_wheeler",    # Motorized Two-Wheeler (Motorcycle / Scooter)
    7: "other",          # Three-Wheeler / Auto-rickshaw
    8: "other",          # Cycle / Non-motorized
    9: "other",          # Pedestrian / Animal-drawn
    10: "heavy_vehicle", # Tractor / Trailer
    11: "heavy_vehicle", # Multi-axle / Articulated / Container
    12: "heavy_vehicle", # Tanker / Heavy Goods
    13: "other",          # Tempo / Light Goods
    14: "other",          # Other / Unknown
}

NHAI_MODEL_CATEGORICAL_FEATURES: List[str] = [
    "area_type",
    "road_feature",
    "road_geometry",
    "weather",
    "vehicle_category",
]

NHAI_MODEL_NUMERIC_FEATURES: List[str] = [
    "day_of_week",
    "hour",
    "hour_sin",
    "hour_cos",
    "is_night",
    "is_weekend",
]

NHAI_ALL_MODEL_FEATURES: List[str] = NHAI_MODEL_CATEGORICAL_FEATURES + NHAI_MODEL_NUMERIC_FEATURES

# ---------------------------------------------------------------------------
# UK DfT STATS19 (2023-2024 Auxiliary Cross-Domain Benchmark)
# ---------------------------------------------------------------------------

STATS19_SEVERITY_TO_TIER: Dict[int, int] = {
    1: 2,  # Fatal -> HIGH
    2: 1,  # Serious -> MEDIUM
    3: 0,  # Slight -> LOW
}

STATS19_VEHICLE_TO_CATEGORY: Dict[int, str] = {
    2: "two_wheeler",   # Motorcycle 50cc and under
    3: "two_wheeler",   # Motorcycle 125cc and under
    4: "two_wheeler",   # Motorcycle over 125cc and up to 500cc
    5: "two_wheeler",   # Motorcycle over 500cc
    23: "two_wheeler",  # Electric motorcycle
    97: "two_wheeler",  # Motorcycle - unknown cc
    8: "car",           # Taxi/Private hire car
    9: "car",           # Car
    11: "heavy_vehicle",  # Bus or coach (17+ passenger seats)
    19: "heavy_vehicle",  # Van / Goods 3.5t mgw or under
    20: "heavy_vehicle",  # Goods over 3.5t and under 7.5t
    21: "heavy_vehicle",  # Goods 7.5t mgw and over
}

STATS19_URBAN_RURAL: Dict[int, str] = {
    1: "urban",
    2: "rural",
}

STATS19_LIGHT_CONDITIONS: Dict[int, str] = {
    1: "daylight",
    4: "dark_lit",
    5: "dark_unlit",
    6: "dark_no_lighting",
    7: "dark_unknown",
}

STATS19_WEATHER: Dict[int, str] = {
    1: "fine",
    2: "rain",
    3: "snow",
    4: "fine_wind",
    5: "rain_wind",
    6: "snow_wind",
    7: "fog_mist",
    8: "other",
}

STATS19_ROAD_SURFACE: Dict[int, str] = {
    1: "dry",
    2: "wet",
    3: "snow",
    4: "frost_ice",
    5: "flood",
}

STATS19_ROAD_TYPE: Dict[int, str] = {
    1: "roundabout",
    2: "one_way_street",
    3: "dual_carriageway",
    6: "single_carriageway",
    7: "slip_road",
    9: "unknown",
    12: "one_way_or_slip",
}

STATS19_ROAD_CLASS: Dict[int, str] = {
    1: "motorway",
    2: "a_m",
    3: "a_road",
    4: "b_road",
    5: "c_road",
    6: "unclassified",
}

STATS19_MODEL_CATEGORICAL_FEATURES: List[str] = [
    "vehicle_category",
    "area_type",
    "road_type",
    "first_road_class",
    "light_condition",
    "weather_condition",
    "road_surface",
]

STATS19_MODEL_NUMERIC_FEATURES: List[str] = [
    "speed_limit_kmh",
    "is_junction",
    "hour_sin",
    "hour_cos",
    "is_night",
    "is_weekend",
]

STATS19_ALL_MODEL_FEATURES: List[str] = STATS19_MODEL_CATEGORICAL_FEATURES + STATS19_MODEL_NUMERIC_FEATURES


# ---------------------------------------------------------------------------
# Runtime canonical mapping helpers
# ---------------------------------------------------------------------------

VALID_VEHICLE_CATEGORIES = {"two_wheeler", "car", "heavy_vehicle", "other"}
VALID_AREA_TYPES = set(NHAI_AREA_TYPE.values())
VALID_ROAD_FEATURES = set(NHAI_ROAD_FEATURE.values())
VALID_ROAD_GEOMETRIES = set(NHAI_ROAD_GEOMETRY.values())
VALID_NHAI_WEATHERS = set(NHAI_WEATHER.values())


def cyclical_hour_features(hour: int) -> Tuple[float, float]:
    h = int(hour) % 24
    angle = 2.0 * math.pi * (h / 24.0)
    return math.sin(angle), math.cos(angle)


def is_night_hour(hour: int) -> int:
    h = int(hour) % 24
    return 1 if (h >= 19 or h <= 5) else 0


def map_canonical_weather_to_stats19(weather: Optional[str]) -> str:
    w = (weather or "").strip().lower()
    if w in {"fine", "very_hot", "very_cold", "cloudy"}:
        return "fine"
    if w in {"light_rain", "heavy_rain", "rain"}:
        return "rain"
    if w in {"mist_fog", "fog_mist", "dust_storm"}:
        return "fog_mist"
    if w in {"strong_wind"}:
        return "fine_wind"
    if w in {"snow", "hail_sleet"}:
        return "snow"
    if w in {"rain_wind"}:
        return "rain_wind"
    return "other"


def count_known_nhai_core_fields(payload: Dict[str, Any]) -> Tuple[int, List[str]]:
    """Counts how many of the 4 core observable NHAI road/env attributes are known.

    Used by the insufficient-data gate so unknown roads are NEVER defaulted to LOW RISK.
    """
    core_checks = {
        "area_type": VALID_AREA_TYPES,
        "road_feature": VALID_ROAD_FEATURES,
        "road_geometry": VALID_ROAD_GEOMETRIES,
        "weather": VALID_NHAI_WEATHERS,
    }
    missing: List[str] = []
    known = 0
    for field, allowed in core_checks.items():
        val = (payload.get(field) or "").strip().lower()
        if val in allowed:
            known += 1
        else:
            missing.append(field)
    return known, missing


def build_nhai_feature_row(payload: Dict[str, Any]) -> Dict[str, Any]:
    hour = int(payload.get("hour", 12)) % 24
    day_of_week = int(payload.get("day_of_week", 3))
    if day_of_week < 1 or day_of_week > 7:
        day_of_week = 3
    hour_sin, hour_cos = cyclical_hour_features(hour)

    area = (payload.get("area_type") or "unknown").strip().lower()
    road_feature = (payload.get("road_feature") or "unknown").strip().lower()
    road_geometry = (payload.get("road_geometry") or "unknown").strip().lower()
    weather = (payload.get("weather") or "unknown").strip().lower()
    vehicle = (payload.get("vehicle_category") or "car").strip().lower()

    return {
        "area_type": area if area in VALID_AREA_TYPES else "unknown",
        "road_feature": road_feature if road_feature in VALID_ROAD_FEATURES else "unknown",
        "road_geometry": road_geometry if road_geometry in VALID_ROAD_GEOMETRIES else "unknown",
        "weather": weather if weather in VALID_NHAI_WEATHERS else "other",
        "vehicle_category": vehicle if vehicle in VALID_VEHICLE_CATEGORIES else "car",
        "day_of_week": day_of_week,
        "hour": hour,
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "is_night": is_night_hour(hour),
        "is_weekend": 1 if day_of_week in {6, 7} else 0,
    }


def build_stats19_feature_row(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Builds a STATS19 feature dict if speed_limit_kmh and vehicle_category are available."""
    speed = payload.get("speed_limit_kmh")
    if speed is None or float(speed) <= 0:
        return None
    vehicle = (payload.get("vehicle_category") or "car").strip().lower()
    if vehicle not in {"two_wheeler", "car", "heavy_vehicle"}:
        return None

    hour = int(payload.get("hour", 12)) % 24
    day_of_week = int(payload.get("day_of_week", 3))
    hour_sin, hour_cos = cyclical_hour_features(hour)
    night = is_night_hour(hour)

    area = (payload.get("area_type") or "rural").strip().lower()
    if area not in {"urban", "rural"}:
        area = "rural"

    light = (payload.get("light_condition") or "").strip().lower()
    if light not in set(STATS19_LIGHT_CONDITIONS.values()):
        light = "dark_unlit" if night else "daylight"

    weather_s19 = map_canonical_weather_to_stats19(payload.get("weather"))

    surface = (payload.get("road_surface") or "").strip().lower()
    if surface not in set(STATS19_ROAD_SURFACE.values()):
        surface = "wet" if weather_s19 in {"rain", "rain_wind"} else "dry"

    road_type = (payload.get("road_type") or "").strip().lower()
    if road_type not in set(STATS19_ROAD_TYPE.values()):
        rf = (payload.get("road_feature") or "").strip().lower()
        road_type = "dual_carriageway" if rf == "four_plus_divided" else "single_carriageway"

    road_class = (payload.get("first_road_class") or "").strip().lower()
    if road_class not in set(STATS19_ROAD_CLASS.values()):
        road_class = "a_road" if area == "rural" else "c_road"

    return {
        "vehicle_category": vehicle,
        "area_type": area,
        "road_type": road_type,
        "first_road_class": road_class,
        "light_condition": light,
        "weather_condition": weather_s19,
        "road_surface": surface,
        "speed_limit_kmh": float(speed),
        "is_junction": 1 if payload.get("is_junction") else 0,
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "is_night": night,
        "is_weekend": 1 if day_of_week in {6, 7} else 0,
    }


def humanize_feature_name(raw_name: str, row_values: Dict[str, Any]) -> str:
    """Translates an encoded feature or base column name into readable safety context."""
    clean = raw_name
    for prefix in ("cat__", "num__"):
        if clean.startswith(prefix):
            clean = clean[len(prefix) :]
            break

    labels = {
        "vehicle_category": f"vehicle type ({row_values.get('vehicle_category', 'unknown')})",
        "area_type": f"road environment ({row_values.get('area_type', 'unknown')})",
        "road_feature": f"carriageway configuration ({row_values.get('road_feature', 'unknown')})",
        "road_geometry": f"road alignment/geometry ({row_values.get('road_geometry', 'unknown')})",
        "weather": f"weather conditions ({row_values.get('weather', 'unknown')})",
        "weather_condition": f"weather conditions ({row_values.get('weather_condition', 'unknown')})",
        "road_surface": f"road surface ({row_values.get('road_surface', 'unknown')})",
        "light_condition": f"lighting ({row_values.get('light_condition', 'unknown')})",
        "speed_limit_kmh": f"posted speed limit ({row_values.get('speed_limit_kmh', 'unknown')} km/h)",
        "road_type": f"road type ({row_values.get('road_type', 'unknown')})",
        "first_road_class": f"road class ({row_values.get('first_road_class', 'unknown')})",
        "is_junction": "junction proximity" if row_values.get("is_junction") else "non-junction stretch",
        "is_night": "night-time hours" if row_values.get("is_night") else "daytime hours",
        "is_weekend": "weekend travel pattern" if row_values.get("is_weekend") else "weekday travel pattern",
        "hour": f"time of day ({row_values.get('hour', 12):02d}:00)",
        "hour_sin": f"time-of-day cycle ({row_values.get('hour', 12):02d}:00)",
        "hour_cos": f"time-of-day cycle ({row_values.get('hour', 12):02d}:00)",
        "day_of_week": f"day of week ({row_values.get('day_of_week', 3)})",
    }

    if clean in labels:
        return labels[clean]

    # OneHotEncoded format: "<col>_<value>"
    for col in sorted(labels.keys(), key=len, reverse=True):
        if clean.startswith(col + "_"):
            val = clean[len(col) + 1 :]
            return f"{col.replace('_', ' ')} = {val.replace('_', ' ')}"

    return clean.replace("_", " ")


def verify_required_columns(columns: Iterable[str], required: Iterable[str], dataset_name: str) -> None:
    col_set = set(columns)
    missing = [c for c in required if c not in col_set]
    if missing:
        raise ValueError(f"{dataset_name} missing required columns: {missing}")
