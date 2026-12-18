"""Automated verification suite for SafeRoute AI ML pipeline & inference service."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from ml.src.api import app
from ml.src.inference import MLInferenceService, SegmentMLRequest

ML_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_and_eda_deduplication():
    manifest_path = ML_ROOT / "data" / "raw" / "manifest.json"
    eda_path = ML_ROOT / "reports" / "eda_summary.json"
    assert manifest_path.exists(), "Raw manifest.json missing"
    assert eda_path.exists(), "EDA summary missing"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in [
        "nhai_accidents",
        "stats19_collision_2023",
        "stats19_vehicle_2023",
        "stats19_collision_2024",
        "stats19_vehicle_2024",
    ]:
        assert key in manifest["datasets"]
        assert len(manifest["datasets"][key]["sha256"]) == 64

    eda = json.loads(eda_path.read_text(encoding="utf-8"))
    nhai = eda["nhai_primary"]
    assert nhai["raw_rows"] == 8116
    assert nhai["exact_duplicates_removed"] > 4000
    assert nhai["clean_rows"] < 4100

    df_nhai = pd.read_csv(ML_ROOT / "data" / "processed" / "nhai_clean.csv")
    train_years = set(df_nhai[df_nhai["year"] <= 2018]["year"])
    test_years = set(df_nhai[df_nhai["year"] >= 2022]["year"])
    assert train_years.isdisjoint(test_years)


def test_leakage_columns_excluded_from_artifacts():
    meta = json.loads((ML_ROOT / "artifacts" / "nhai_v1" / "metadata.json").read_text(encoding="utf-8"))
    transformed = " ".join(meta["transformed_feature_names"])
    for forbidden in ["Causes_D", "Vehicle_Type_Involved_J_V2", "Chainage", "severity"]:
        assert forbidden.lower() not in transformed.lower()


def test_deterministic_prediction_and_shap_grounding():
    svc = MLInferenceService()
    req = SegmentMLRequest(
        segment_id="NH48-SEG-01",
        vehicle_category="two_wheeler",
        area_type="rural",
        road_feature="four_plus_divided",
        road_geometry="sharp_curve",
        weather="heavy_rain",
        road_surface="wet",
        light_condition="dark_unlit",
        speed_limit_kmh=96,
        hour=22,
        day_of_week=6,
    )
    r1 = svc.predict(req)
    r2 = svc.predict(req)

    assert r1.status == "OK"
    assert r1.ml_risk_tier in {"LOW", "MEDIUM", "HIGH"}
    assert r1.class_probabilities == r2.class_probabilities
    assert r1.ml_risk_tier == r2.ml_risk_tier
    assert abs(sum(r1.class_probabilities.values()) - 1.0) < 0.01
    assert 0.0 < r1.max_class_probability <= 1.0
    assert r1.feature_completeness == 1.0
    assert r1.calibration_status == "uncalibrated"
    assert r1.is_experimental_advisory is True
    assert len(r1.top_explanations) > 0
    assert all(exp.human_readable for exp in r1.top_explanations)

    # Ensure auxiliary STATS19 prediction is explicitly flagged as cross-domain
    assert r1.auxiliary_speed_severity is not None
    assert r1.auxiliary_speed_severity.is_auxiliary_cross_domain is True
    assert "cross_domain_uk_stats19_transfer" in r1.ood_flags
    assert "Great Britain" in r1.auxiliary_speed_severity.disclaimer or "STATS19" in r1.auxiliary_speed_severity.disclaimer


def test_reproducibility_calibration_baselines_and_ood():
    metrics = json.loads((ML_ROOT / "artifacts" / "nhai_v1" / "metrics.json").read_text(encoding="utf-8"))
    meta = json.loads((ML_ROOT / "artifacts" / "nhai_v1" / "metadata.json").read_text(encoding="utf-8"))
    assert "dummy_most_frequent" in metrics["baselines"]
    assert "dummy_stratified" in metrics["baselines"]
    assert "top_label_ece" in metrics["winner_test_metrics"]
    assert "brier_score_multiclass" in metrics["winner_test_metrics"]
    assert "fatal_false_negatives" in metrics["winner_test_metrics"]
    assert "winner_spatial_holdout_metrics" in metrics
    assert meta["safety_fitness"]["fit_for_autonomous_safety_gating"] is False

    svc = MLInferenceService()
    ood_req = SegmentMLRequest(
        segment_id="OOD-CHECK",
        vehicle_category="car",
        area_type="rural",
        road_feature="two_lane",
        road_geometry="sharp_curve",
        weather="monsoon_typhoon_custom",
    )
    ood_resp = svc.predict(ood_req)
    assert ood_resp.status == "OK"
    assert any("ood_unseen_weather" in flag for flag in ood_resp.ood_flags)


def test_insufficient_data_never_defaults_to_low():
    svc = MLInferenceService()
    req = SegmentMLRequest(
        segment_id="RURAL-UNMAPPED-99",
        vehicle_category="two_wheeler",
        area_type="unknown",
        road_feature=None,
        road_geometry=None,
        weather=None,
    )
    resp = svc.predict(req)
    assert resp.status == "INSUFFICIENT_DATA"
    assert resp.ml_risk_tier == "UNKNOWN"
    assert resp.class_probabilities is None
    assert resp.max_class_probability == 0.0
    assert resp.feature_completeness == 0.0
    assert len(resp.insufficient_reasons) >= 1


def test_fastapi_endpoints():
    client = TestClient(app)

    h = client.get("/ml/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    m = client.get("/ml/models")
    assert m.status_code == 200
    assert "primary_nhai" in m.json()
    assert m.json()["auxiliary_stats19"]["metadata"]["is_auxiliary_cross_domain"] is True

    p = client.post(
        "/ml/predict",
        json={
            "segment_id": "ECR-SEG-12",
            "vehicle_category": "car",
            "area_type": "rural",
            "road_feature": "two_lane",
            "road_geometry": "slight_curve",
            "weather": "fine",
            "hour": 14,
            "day_of_week": 2,
        },
    )
    assert p.status_code == 200
    body = p.json()
    assert body["status"] == "OK"
    assert body["model_version"].startswith("nhai_v1")

    # Validation error on invalid hour
    bad = client.post("/ml/predict", json={"vehicle_category": "car", "hour": 99})
    assert bad.status_code == 422

    # Batch endpoint
    batch = client.post(
        "/ml/predict/batch",
        json={
            "segments": [
                {
                    "segment_id": "S1",
                    "vehicle_category": "heavy_vehicle",
                    "area_type": "rural",
                    "road_feature": "two_lane",
                    "road_geometry": "steep_incline",
                    "weather": "mist_fog",
                },
                {
                    "segment_id": "S2",
                    "vehicle_category": "car",
                },
            ]
        },
    )
    assert batch.status_code == 200
    bjson = batch.json()
    assert bjson["count"] == 2
    assert bjson["predictions"][0]["status"] == "OK"
    assert bjson["predictions"][1]["ml_risk_tier"] == "UNKNOWN"
