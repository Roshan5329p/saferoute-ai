"""Reusable ML Inference Service for SafeRoute AI.

Loads versioned trained pipelines and metadata ONCE at initialization:
- Primary model: nhai_v1 (NHAI Indian Highways crash severity)
- Auxiliary model: stats19_aux_v1 (UK DfT STATS19 cross-domain speed-severity benchmark)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, cast

import joblib
import numpy as np
import pandas as pd
import shap
from pydantic import BaseModel, Field

from ml.src.codebooks import (
    NHAI_ALL_MODEL_FEATURES,
    SEVERITY_LABELS,
    SEVERITY_ORDER,
    STATS19_ALL_MODEL_FEATURES,
    build_nhai_feature_row,
    build_stats19_feature_row,
    count_known_nhai_core_fields,
    humanize_feature_name,
)

ML_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_ROOT = ML_ROOT / "artifacts"


class SegmentMLRequest(BaseModel):
    segment_id: Optional[str] = Field(default=None, description="Optional road segment ID")
    vehicle_category: Literal["two_wheeler", "car", "heavy_vehicle", "other"] = "car"
    area_type: Optional[str] = Field(default=None, description="urban | rural | unknown")
    road_feature: Optional[str] = Field(
        default=None,
        description="single_lane | two_lane | three_plus_undivided | four_plus_divided | unknown",
    )
    road_geometry: Optional[str] = Field(
        default=None,
        description="straight | slight_curve | sharp_curve | flat | gentle_incline | steep_incline | hump | dip | unknown",
    )
    weather: Optional[str] = Field(
        default=None,
        description="fine | mist_fog | cloudy | light_rain | heavy_rain | hail_sleet | snow | strong_wind | dust_storm | very_hot | very_cold | other | unknown",
    )
    road_surface: Optional[str] = Field(default=None, description="dry | wet | snow | frost_ice | flood")
    light_condition: Optional[str] = Field(
        default=None, description="daylight | dark_lit | dark_unlit | dark_no_lighting | dark_unknown"
    )
    speed_limit_kmh: Optional[float] = Field(default=None, ge=0, le=200)
    hour: int = Field(default=12, ge=0, le=23)
    day_of_week: int = Field(default=3, ge=1, le=7, description="1=Mon .. 7=Sun (or IRC day index)")
    is_junction: bool = False
    road_type: Optional[str] = None
    first_road_class: Optional[str] = None


class ShapExplanation(BaseModel):
    feature: str
    direction: Literal["increases_risk", "decreases_risk", "neutral"]
    impact: float
    human_readable: str


class AuxiliarySpeedSeverity(BaseModel):
    is_auxiliary_cross_domain: bool = True
    domain: str
    model_version: str
    predicted_tier: Literal["LOW", "MEDIUM", "HIGH"]
    class_probabilities: Dict[str, float]
    ksi_probability: float
    top_explanations: List[ShapExplanation]
    disclaimer: str


class SegmentMLResponse(BaseModel):
    segment_id: Optional[str] = None
    status: Literal["OK", "INSUFFICIENT_DATA"]
    ml_risk_tier: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]
    class_probabilities: Optional[Dict[str, float]] = None
    max_class_probability: float
    feature_completeness: float
    calibration_status: Literal["uncalibrated", "calibrated"] = "uncalibrated"
    test_ece: Optional[float] = None
    test_brier_score: Optional[float] = None
    ood_flags: List[str] = Field(default_factory=list)
    is_experimental_advisory: bool = True
    insufficient_reasons: List[str] = Field(default_factory=list)
    top_explanations: List[ShapExplanation] = Field(default_factory=list)
    model_version: str
    dataset_source: str
    prediction_timestamp_utc: str
    auxiliary_speed_severity: Optional[AuxiliarySpeedSeverity] = None
    disclaimers: List[str] = Field(default_factory=list)


def _extract_row_shap(
    explainer: Any,
    prep: Any,
    df_row: pd.DataFrame,
    row_dict: Dict[str, Any],
    target_class_idx: int,
    top_k: int = 4,
) -> List[ShapExplanation]:
    X_trans = prep.transform(df_row)
    if hasattr(X_trans, "toarray"):
        X_trans = X_trans.toarray()
    feature_names = list(prep.get_feature_names_out())

    vals = explainer.shap_values(X_trans)
    if isinstance(vals, list):
        class_vec = np.asarray(vals[target_class_idx])[0]
    elif isinstance(vals, np.ndarray) and vals.ndim == 3:
        class_vec = vals[0, :, target_class_idx]
    elif isinstance(vals, np.ndarray) and vals.ndim == 2:
        class_vec = vals[0, :]
    else:
        class_vec = np.asarray(vals).ravel()

    # Keep active one-hot features (val > 0) or numeric features so we don't cite absent categories
    trans_row = np.asarray(X_trans)[0]
    candidates: List[Tuple[str, float]] = []
    for fname, tval, sval in zip(feature_names, trans_row, class_vec):
        if str(fname).startswith("cat__") and abs(float(tval)) < 1e-9:
            continue
        candidates.append((str(fname), float(sval)))

    candidates.sort(key=lambda item: abs(item[1]), reverse=True)
    explanations: List[ShapExplanation] = []
    seen_readable = set()
    for fname, sval in candidates:
        readable = humanize_feature_name(fname, row_dict)
        if readable in seen_readable:
            continue
        seen_readable.add(readable)
        if target_class_idx == 0:
            # For LOW (minor/PDO), positive SHAP pushes toward minor outcome (lower risk);
            # negative SHAP pushes away from minor outcome (higher risk).
            if sval > 1e-4:
                direction: Literal["increases_risk", "decreases_risk", "neutral"] = "decreases_risk"
                phrase = f"Supports minor/lower-severity outcome: {readable}"
            elif sval < -1e-4:
                direction = "increases_risk"
                phrase = f"Shifts away from minor-only outcome (elevates severe risk): {readable}"
            else:
                direction = "neutral"
                phrase = f"Neutral contribution from {readable}"
        else:
            sev_name = SEVERITY_LABELS[target_class_idx].lower()
            if sval > 1e-4:
                direction = "increases_risk"
                phrase = f"Associated with higher {sev_name}-severity likelihood: {readable}"
            elif sval < -1e-4:
                direction = "decreases_risk"
                phrase = f"Associated with lower {sev_name}-severity likelihood: {readable}"
            else:
                direction = "neutral"
                phrase = f"Neutral contribution from {readable}"
        explanations.append(
            ShapExplanation(
                feature=fname,
                direction=direction,
                impact=round(sval, 4),
                human_readable=phrase,
            )
        )
        if len(explanations) >= top_k:
            break
    return explanations


class MLInferenceService:
    def __init__(self, artifacts_root: Path = ARTIFACTS_ROOT) -> None:
        self.artifacts_root = artifacts_root
        nhai_dir = artifacts_root / "nhai_v1"
        stats_dir = artifacts_root / "stats19_aux_v1"

        if not (nhai_dir / "pipeline.joblib").exists():
            raise FileNotFoundError(f"Primary NHAI model artifact not found at {nhai_dir}")

        self.nhai_pipeline = joblib.load(nhai_dir / "pipeline.joblib")
        self.nhai_metadata = json.loads((nhai_dir / "metadata.json").read_text(encoding="utf-8"))
        self.nhai_metrics = json.loads((nhai_dir / "metrics.json").read_text(encoding="utf-8"))
        self.nhai_explainer = self._build_explainer(self.nhai_pipeline, self.nhai_metadata["algorithm"])

        self.stats19_pipeline = None
        self.stats19_metadata: Optional[Dict[str, Any]] = None
        self.stats19_metrics: Optional[Dict[str, Any]] = None
        self.stats19_explainer = None

        if (stats_dir / "pipeline.joblib").exists():
            self.stats19_pipeline = joblib.load(stats_dir / "pipeline.joblib")
            self.stats19_metadata = json.loads((stats_dir / "metadata.json").read_text(encoding="utf-8"))
            self.stats19_metrics = json.loads((stats_dir / "metrics.json").read_text(encoding="utf-8"))
            self.stats19_explainer = self._build_explainer(
                self.stats19_pipeline, self.stats19_metadata["algorithm"]
            )

    @staticmethod
    def _build_explainer(pipe: Any, algorithm: str) -> Any:
        clf = pipe.named_steps["clf"]
        if algorithm in {"decision_tree", "random_forest", "xgboost"}:
            return shap.TreeExplainer(clf)
        # Linear fallback uses zero background in standardized space
        n_features = len(pipe.named_steps["prep"].get_feature_names_out())
        return shap.LinearExplainer(clf, np.zeros((1, n_features)))

    def get_models_info(self) -> Dict[str, Any]:
        models: Dict[str, Any] = {
            "primary_nhai": {
                "metadata": self.nhai_metadata,
                "winner_test_metrics": self.nhai_metrics.get("winner_test_metrics"),
                "split_summary": self.nhai_metrics.get("split_summary"),
                "shap_global_top15": self.nhai_metrics.get("winner_shap_global_top15"),
            }
        }
        if self.stats19_metadata and self.stats19_metrics:
            models["auxiliary_stats19"] = {
                "metadata": self.stats19_metadata,
                "winner_test_metrics": self.stats19_metrics.get("winner_test_metrics"),
                "split_summary": self.stats19_metrics.get("split_summary"),
                "shap_global_top15": self.stats19_metrics.get("winner_shap_global_top15"),
            }
        return models

    def predict(self, req: SegmentMLRequest) -> SegmentMLResponse:
        now_utc = datetime.now(timezone.utc).isoformat()
        payload_dict = req.model_dump()
        known_count, missing_core = count_known_nhai_core_fields(payload_dict)
        completeness = round(known_count / 4.0, 4)

        winner_metrics = self.nhai_metrics.get("winner_test_metrics") or {}
        test_ece = winner_metrics.get("top_label_ece")
        test_brier = winner_metrics.get("brier_score_multiclass")
        cal_status = self.nhai_metadata.get("calibration_status", "uncalibrated")

        # Detect out-of-distribution inputs prior to feature fallback normalization
        ood_flags: List[str] = []
        known_cats = self.nhai_metadata.get("known_categories") or {}
        for col in ("area_type", "road_feature", "road_geometry", "weather", "vehicle_category"):
            raw_val = payload_dict.get(col)
            if raw_val is not None:
                norm_val = str(raw_val).strip().lower()
                if norm_val and norm_val not in set(known_cats.get(col, [])):
                    ood_flags.append(f"ood_unseen_{col}:{norm_val}")

        base_disclaimers = [
            "EXPERIMENTAL ADVISORY: Model estimates conditional crash severity given collision context, NOT future accident probability.",
            "Tree probabilities are UNCALIBRATED empirical leaf frequencies; max_class_probability is NOT a calibrated confidence guarantee.",
            "Rule-based geometry, legal/vehicle restrictions, and verified hazards are evaluated separately by the Road Intelligence Engine.",
        ]

        if known_count < 3:
            return SegmentMLResponse(
                segment_id=req.segment_id,
                status="INSUFFICIENT_DATA",
                ml_risk_tier="UNKNOWN",
                class_probabilities=None,
                max_class_probability=0.0,
                feature_completeness=completeness,
                calibration_status=cal_status,
                test_ece=test_ece,
                test_brier_score=test_brier,
                ood_flags=ood_flags + ["insufficient_core_attributes"],
                is_experimental_advisory=True,
                insufficient_reasons=[
                    f"Only {known_count}/4 core roadway/environmental attributes provided (minimum 3 required).",
                    f"Missing or unknown attributes: {', '.join(missing_core)}.",
                ],
                top_explanations=[],
                model_version=self.nhai_metadata["version"],
                dataset_source=self.nhai_metadata["dataset_name"],
                prediction_timestamp_utc=now_utc,
                auxiliary_speed_severity=None,
                disclaimers=base_disclaimers,
            )

        nhai_row = build_nhai_feature_row(payload_dict)
        df_nhai = pd.DataFrame([nhai_row], columns=NHAI_ALL_MODEL_FEATURES)
        probs = self.nhai_pipeline.predict_proba(df_nhai)[0]
        pred_idx = int(np.argmax(probs))
        pred_tier = cast(Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"], SEVERITY_LABELS[pred_idx])
        prob_dict = {SEVERITY_ORDER[i]: round(float(probs[i]), 4) for i in range(3)}
        max_prob = round(float(max(probs)), 4)

        if any(nhai_row.get(k) in {"unknown", "other"} for k in ("area_type", "road_feature", "road_geometry")):
            if "fallback_unknown_category_mapped" not in ood_flags:
                ood_flags.append("fallback_unknown_category_mapped")

        explanations = _extract_row_shap(
            self.nhai_explainer,
            self.nhai_pipeline.named_steps["prep"],
            df_nhai,
            nhai_row,
            target_class_idx=pred_idx,
            top_k=4,
        )

        aux_result: Optional[AuxiliarySpeedSeverity] = None
        if self.stats19_pipeline is not None and self.stats19_metadata is not None:
            s19_row = build_stats19_feature_row(payload_dict)
            if s19_row is not None:
                if "cross_domain_uk_stats19_transfer" not in ood_flags:
                    ood_flags.append("cross_domain_uk_stats19_transfer")
                df_s19 = pd.DataFrame([s19_row], columns=STATS19_ALL_MODEL_FEATURES)
                s19_probs = self.stats19_pipeline.predict_proba(df_s19)[0]
                s19_idx = int(np.argmax(s19_probs))
                s19_exps = _extract_row_shap(
                    self.stats19_explainer,
                    self.stats19_pipeline.named_steps["prep"],
                    df_s19,
                    {**payload_dict, **s19_row},
                    target_class_idx=s19_idx,
                    top_k=3,
                )
                aux_result = AuxiliarySpeedSeverity(
                    is_auxiliary_cross_domain=True,
                    domain=self.stats19_metadata["domain"],
                    model_version=self.stats19_metadata["version"],
                    predicted_tier=SEVERITY_LABELS[s19_idx],  # type: ignore[arg-type]
                    class_probabilities={SEVERITY_ORDER[i]: round(float(s19_probs[i]), 4) for i in range(3)},
                    ksi_probability=round(float(s19_probs[1] + s19_probs[2]), 4),
                    top_explanations=s19_exps,
                    disclaimer=self.stats19_metadata["domain_shift_disclaimer"],
                )

        return SegmentMLResponse(
            segment_id=req.segment_id,
            status="OK",
            ml_risk_tier=pred_tier,
            class_probabilities=prob_dict,
            max_class_probability=max_prob,
            feature_completeness=completeness,
            calibration_status=cal_status,
            test_ece=test_ece,
            test_brier_score=test_brier,
            ood_flags=ood_flags,
            is_experimental_advisory=True,
            insufficient_reasons=[],
            top_explanations=explanations,
            model_version=self.nhai_metadata["version"],
            dataset_source=self.nhai_metadata["dataset_name"],
            prediction_timestamp_utc=now_utc,
            auxiliary_speed_severity=aux_result,
            disclaimers=base_disclaimers,
        )
