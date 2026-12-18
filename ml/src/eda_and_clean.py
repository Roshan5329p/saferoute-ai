"""Exploratory Data Analysis, validation, deduplication, and leakage-free cleaning.

Outputs:
- ml/data/processed/nhai_clean.csv
- ml/data/processed/stats19_clean.csv
- ml/reports/eda_summary.json
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from ml.src.codebooks import (
    NHAI_AREA_TYPE,
    NHAI_ROAD_FEATURE,
    NHAI_ROAD_GEOMETRY,
    NHAI_SEVERITY_RAW_NAMES,
    NHAI_SEVERITY_TO_TIER,
    NHAI_VEHICLE_TO_CATEGORY,
    NHAI_WEATHER,
    SEVERITY_LABELS,
    STATS19_LIGHT_CONDITIONS,
    STATS19_ROAD_CLASS,
    STATS19_ROAD_SURFACE,
    STATS19_ROAD_TYPE,
    STATS19_SEVERITY_TO_TIER,
    STATS19_URBAN_RURAL,
    STATS19_VEHICLE_TO_CATEGORY,
    STATS19_WEATHER,
    cyclical_hour_features,
    is_night_hour,
    verify_required_columns,
)

ML_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ML_ROOT / "data" / "raw"
PROCESSED_DIR = ML_ROOT / "data" / "processed"
REPORTS_DIR = ML_ROOT / "reports"


def _parse_hour(series: pd.Series) -> pd.Series:
    def _extract(val: Any) -> float:
        s = str(val).strip()
        if not s or s.lower() == "nan":
            return np.nan
        parts = s.split(":")
        try:
            h = int(parts[0])
            return float(h) if 0 <= h <= 23 else np.nan
        except ValueError:
            return np.nan

    return series.apply(_extract)


def clean_nhai() -> Dict[str, Any]:
    raw_path = RAW_DIR / "nhai_accidents.csv"
    df_raw = pd.read_csv(raw_path)

    required = [
        "Date",
        "Day_of_Week",
        "Time_of_Accident",
        "Accident_Location_A",
        "Accident_Location_A_Chainage_km",
        "Accident_Severity_C",
        "Causes_D",
        "Road_Feature_E",
        "Road_Condition_F",
        "Weather_Conditions_H",
        "Vehicle_Type_Involved_J_V1",
        "Vehicle_Type_Involved_J_V2",
    ]
    verify_required_columns(df_raw.columns, required, "NHAI raw CSV")

    raw_rows = int(len(df_raw))
    missing_raw = {
        col: {
            "count": int(df_raw[col].isna().sum()),
            "pct": round(float(df_raw[col].isna().mean() * 100.0), 2),
        }
        for col in df_raw.columns
    }

    # Exact row deduplication BEFORE any splitting to prevent train/test leakage
    df = df_raw.drop_duplicates().copy()
    dedup_rows = int(len(df))
    exact_duplicates_removed = raw_rows - dedup_rows

    # Parse dates (dayfirst DD/MM/YYYY)
    parsed_date = pd.to_datetime(df["Date"].astype(str).str.strip(), dayfirst=True, errors="coerce")
    df["year"] = parsed_date.dt.year
    df["month"] = parsed_date.dt.month

    invalid_date_rows = int(df["year"].isna().sum())
    df = df.dropna(subset=["year"]).copy()
    df["year"] = df["year"].astype(int)
    df["month"] = df["month"].astype(int)

    # Outlier check on year (e.g. single 2003 typo/anomalous record outside 2013-2023 span)
    year_counts_before = {int(k): int(v) for k, v in df["year"].value_counts().sort_index().items()}
    anomalous_year_rows = int((df["year"] < 2013).sum())
    df = df[df["year"] >= 2013].copy()

    # Parse hour & cyclical time features
    df["hour"] = _parse_hour(df["Time_of_Accident"])
    invalid_time_rows = int(df["hour"].isna().sum())
    median_hour = int(df["hour"].median()) if not df["hour"].dropna().empty else 12
    df["hour"] = df["hour"].fillna(median_hour).astype(int)

    df["day_of_week"] = pd.to_numeric(df["Day_of_Week"], errors="coerce").fillna(3).astype(int)
    df["is_night"] = df["hour"].apply(is_night_hour)
    df["is_weekend"] = df["day_of_week"].isin([6, 7]).astype(int)
    hour_sincos = df["hour"].apply(cyclical_hour_features)
    df["hour_sin"] = hour_sincos.apply(lambda x: x[0])
    df["hour_cos"] = hour_sincos.apply(lambda x: x[1])

    # Map codebooks to canonical semantic strings
    df["area_type"] = df["Accident_Location_A"].map(NHAI_AREA_TYPE).fillna("unknown")
    df["road_feature"] = df["Road_Feature_E"].map(NHAI_ROAD_FEATURE).fillna("unknown")
    df["road_geometry"] = df["Road_Condition_F"].map(NHAI_ROAD_GEOMETRY).fillna("unknown")
    df["weather"] = df["Weather_Conditions_H"].map(NHAI_WEATHER).fillna("other")
    df["vehicle_category"] = df["Vehicle_Type_Involved_J_V1"].map(NHAI_VEHICLE_TO_CATEGORY).fillna("other")

    # Target mapping (Accident_Severity_C: 1=Fatal->HIGH(2), 2=Grievous->MEDIUM(1), 3/4=Minor/PDO->LOW(0))
    df["raw_severity_code"] = pd.to_numeric(df["Accident_Severity_C"], errors="coerce").astype("Int64")
    df = df[df["raw_severity_code"].isin(NHAI_SEVERITY_TO_TIER.keys())].copy()
    df["severity_tier"] = df["raw_severity_code"].map(NHAI_SEVERITY_TO_TIER).astype(int)
    df["severity_label"] = df["severity_tier"].map(SEVERITY_LABELS)
    df["raw_severity_name"] = df["raw_severity_code"].map(NHAI_SEVERITY_RAW_NAMES)

    # Spatial block ONLY for StratifiedGroupKFold cross-validation (never passed as model feature)
    chainage_num = pd.to_numeric(df["Accident_Location_A_Chainage_km"], errors="coerce").fillna(0.0)
    df["chainage_block"] = df["area_type"].astype(str) + "_" + (chainage_num // 10.0).astype(int).astype(str)

    # Strictly keep ONLY clean observable features + target + split/CV columns (DROP Causes_D & V2 leakage)
    keep_cols = [
        "year",
        "month",
        "day_of_week",
        "hour",
        "hour_sin",
        "hour_cos",
        "is_night",
        "is_weekend",
        "area_type",
        "road_feature",
        "road_geometry",
        "weather",
        "vehicle_category",
        "chainage_block",
        "raw_severity_code",
        "raw_severity_name",
        "severity_tier",
        "severity_label",
    ]
    df_clean = df[keep_cols].reset_index(drop=True)

    out_path = PROCESSED_DIR / "nhai_clean.csv"
    df_clean.to_csv(out_path, index=False)

    tier_counts = {str(k): int(v) for k, v in df_clean["severity_label"].value_counts().items()}
    raw_sev_counts = {str(k): int(v) for k, v in df_clean["raw_severity_name"].value_counts().items()}
    year_counts_after = {int(k): int(v) for k, v in df_clean["year"].value_counts().sort_index().items()}
    vehicle_counts = {str(k): int(v) for k, v in df_clean["vehicle_category"].value_counts().items()}
    temporal_split_counts = {
        "train_le_2018": int((df_clean["year"] <= 2018).sum()),
        "test_ge_2022": int((df_clean["year"] >= 2022).sum()),
    }

    print(
        f"[NHAI] raw={raw_rows:,} -> dedup={dedup_rows:,} "
        f"(removed {exact_duplicates_removed:,} exact duplicates) -> clean={len(df_clean):,} | "
        f"train(<=2018)={temporal_split_counts['train_le_2018']:,}, "
        f"test(>=2022)={temporal_split_counts['test_ge_2022']:,}"
    )

    return {
        "raw_rows": raw_rows,
        "exact_duplicates_removed": exact_duplicates_removed,
        "invalid_date_rows_dropped": invalid_date_rows,
        "anomalous_pre2013_rows_dropped": anomalous_year_rows,
        "invalid_time_rows_imputed_median": invalid_time_rows,
        "clean_rows": int(len(df_clean)),
        "leakage_columns_excluded": ["Causes_D", "Vehicle_Type_Involved_J_V2", "Accident_Location_A_Chainage_km"],
        "missing_values_raw": missing_raw,
        "year_counts_before_outlier_drop": year_counts_before,
        "year_counts_clean": year_counts_after,
        "raw_severity_distribution": raw_sev_counts,
        "target_severity_tier_distribution": tier_counts,
        "vehicle_category_distribution": vehicle_counts,
        "temporal_split_counts": temporal_split_counts,
        "output_path": str(out_path.relative_to(ML_ROOT)).replace("\\", "/"),
    }


def _load_stats19_year(year: int) -> Dict[str, Any]:
    coll_path = RAW_DIR / f"stats19_collision_{year}.csv"
    veh_path = RAW_DIR / f"stats19_vehicle_{year}.csv"

    coll_cols = [
        "collision_index",
        "collision_year",
        "collision_severity",
        "day_of_week",
        "time",
        "local_authority_ons_district",
        "first_road_class",
        "road_type",
        "speed_limit",
        "junction_detail",
        "light_conditions",
        "weather_conditions",
        "road_surface_conditions",
        "urban_or_rural_area",
    ]
    veh_cols = ["collision_index", "vehicle_type"]

    df_coll = pd.read_csv(coll_path, usecols=coll_cols, low_memory=False)
    df_veh = pd.read_csv(veh_path, usecols=veh_cols, low_memory=False)

    raw_coll_rows = int(len(df_coll))
    raw_veh_rows = int(len(df_veh))

    df_veh["vehicle_category"] = df_veh["vehicle_type"].map(STATS19_VEHICLE_TO_CATEGORY)
    df_veh = df_veh.dropna(subset=["vehicle_category"]).copy()
    # Deduplicate per (collision_index, vehicle_category) so multi-car collisions don't multiply identical target rows
    df_veh = df_veh.drop_duplicates(subset=["collision_index", "vehicle_category"])

    df = df_coll.merge(df_veh[["collision_index", "vehicle_category"]], on="collision_index", how="inner")
    merged_rows = int(len(df))

    # Drop STATS19 unknown (-1) on core fields: target, speed_limit, urban_or_rural_area, light, weather, surface
    core_numeric_filters = (
        df["collision_severity"].isin(STATS19_SEVERITY_TO_TIER.keys())
        & (pd.to_numeric(df["speed_limit"], errors="coerce") > 0)
        & df["urban_or_rural_area"].isin(STATS19_URBAN_RURAL.keys())
        & df["light_conditions"].isin(STATS19_LIGHT_CONDITIONS.keys())
        & df["weather_conditions"].isin(STATS19_WEATHER.keys())
        & df["road_surface_conditions"].isin(STATS19_ROAD_SURFACE.keys())
    )
    df = df[core_numeric_filters].copy()
    after_unknown_drop = int(len(df))

    df["hour"] = _parse_hour(df["time"]).fillna(12).astype(int)
    df["day_of_week"] = pd.to_numeric(df["day_of_week"], errors="coerce").fillna(3).astype(int)
    df["is_night"] = df["hour"].apply(is_night_hour)
    df["is_weekend"] = df["day_of_week"].isin([1, 7]).astype(int)  # STATS19: 1=Sunday, 7=Saturday
    hour_sincos = df["hour"].apply(cyclical_hour_features)
    df["hour_sin"] = hour_sincos.apply(lambda x: x[0])
    df["hour_cos"] = hour_sincos.apply(lambda x: x[1])

    df["area_type"] = df["urban_or_rural_area"].map(STATS19_URBAN_RURAL)
    df["is_rural"] = (df["area_type"] == "rural").astype(int)
    df["speed_limit_mph"] = pd.to_numeric(df["speed_limit"], errors="coerce").astype(int)
    df["speed_limit_kmh"] = (df["speed_limit_mph"] * 1.60934).round().astype(int)

    df["road_type"] = df["road_type"].map(STATS19_ROAD_TYPE).fillna("unknown")
    df["first_road_class"] = df["first_road_class"].map(STATS19_ROAD_CLASS).fillna("unclassified")
    df["is_junction"] = (pd.to_numeric(df["junction_detail"], errors="coerce").fillna(0) > 0).astype(int)
    df["light_condition"] = df["light_conditions"].map(STATS19_LIGHT_CONDITIONS)
    df["weather_condition"] = df["weather_conditions"].map(STATS19_WEATHER)
    df["road_surface"] = df["road_surface_conditions"].map(STATS19_ROAD_SURFACE)
    df["district_group"] = df["local_authority_ons_district"].astype(str).fillna("unknown")

    df["severity_tier"] = df["collision_severity"].map(STATS19_SEVERITY_TO_TIER).astype(int)
    df["severity_label"] = df["severity_tier"].map(SEVERITY_LABELS)

    keep_cols = [
        "collision_year",
        "district_group",
        "vehicle_category",
        "area_type",
        "is_rural",
        "speed_limit_mph",
        "speed_limit_kmh",
        "road_type",
        "first_road_class",
        "is_junction",
        "light_condition",
        "weather_condition",
        "road_surface",
        "hour",
        "hour_sin",
        "hour_cos",
        "is_night",
        "is_weekend",
        "severity_tier",
        "severity_label",
    ]
    df_out = df[keep_cols].reset_index(drop=True)

    return {
        "df": df_out,
        "audit": {
            "year": year,
            "raw_collisions": raw_coll_rows,
            "raw_vehicles": raw_veh_rows,
            "merged_vehicle_category_rows": merged_rows,
            "dropped_unknown_minus1_rows": merged_rows - after_unknown_drop,
            "clean_rows": after_unknown_drop,
            "severity_distribution": {str(k): int(v) for k, v in df_out["severity_label"].value_counts().items()},
            "vehicle_distribution": {str(k): int(v) for k, v in df_out["vehicle_category"].value_counts().items()},
            "rural_pct": round(float(df_out["is_rural"].mean() * 100.0), 2),
        },
    }


def clean_stats19() -> Dict[str, Any]:
    y2023 = _load_stats19_year(2023)
    y2024 = _load_stats19_year(2024)

    df_all = pd.concat([y2023["df"], y2024["df"]], ignore_index=True)
    out_path = PROCESSED_DIR / "stats19_clean.csv"
    df_all.to_csv(out_path, index=False)

    print(
        f"[STATS19] 2023 clean={len(y2023['df']):,} | 2024 clean={len(y2024['df']):,} | "
        f"total={len(df_all):,}"
    )

    return {
        "total_clean_rows": int(len(df_all)),
        "by_year": {
            "2023_train": y2023["audit"],
            "2024_temporal_test": y2024["audit"],
        },
        "output_path": str(out_path.relative_to(ML_ROOT)).replace("\\", "/"),
    }


def run_eda_and_clean() -> Dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    nhai_summary = clean_nhai()
    stats19_summary = clean_stats19()

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "nhai_primary": nhai_summary,
        "stats19_auxiliary": stats19_summary,
    }
    report_path = REPORTS_DIR / "eda_summary.json"
    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DONE] EDA summary written to {report_path}")
    return summary


if __name__ == "__main__":
    run_eda_and_clean()
