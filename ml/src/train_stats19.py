"""Train, evaluate, explain, and persist the auxiliary UK DfT STATS19 Rural Speed-Severity Model.

Strictly isolated cross-domain auxiliary model (stats19_aux_v1):
- Train: collision_year == 2023
- Untouched Temporal Holdout Test: collision_year == 2024
- Spatial generalization check: 5-fold StratifiedGroupKFold by ONS district on 2023 train set.
- Explicitly labelled as UK cross-domain auxiliary evidence in metadata and API responses.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight
from xgboost import XGBClassifier

from ml.src.codebooks import (
    SEVERITY_LABELS,
    SEVERITY_ORDER,
    STATS19_ALL_MODEL_FEATURES,
    STATS19_MODEL_CATEGORICAL_FEATURES,
    STATS19_MODEL_NUMERIC_FEATURES,
)
from ml.src.metrics_utils import (
    compute_multiclass_brier,
    compute_top_label_ece,
    fatal_false_negative_breakdown,
)

ML_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_PATH = ML_ROOT / "data" / "processed" / "stats19_clean.csv"
MANIFEST_PATH = ML_ROOT / "data" / "raw" / "manifest.json"
ARTIFACT_DIR = ML_ROOT / "artifacts" / "stats19_aux_v1"

RANDOM_STATE = 42
MODEL_VERSION = "stats19_aux_v1.0.0"


def _build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                STATS19_MODEL_CATEGORICAL_FEATURES,
            ),
            ("num", StandardScaler(), STATS19_MODEL_NUMERIC_FEATURES),
        ],
        remainder="drop",
    )


def _evaluate(y_true: np.ndarray, y_pred: np.ndarray, y_prob: np.ndarray) -> Dict[str, Any]:
    labels = [0, 1, 2]
    report = classification_report(
        y_true,
        y_pred,
        labels=labels,
        target_names=SEVERITY_ORDER,
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()
    roc_auc = float(roc_auc_score(y_true, y_prob, multi_class="ovr", average="macro", labels=labels))

    # Binary KSI (Killed or Seriously Injured: tier >= 1 vs Slight: tier == 0)
    y_true_ksi = (y_true >= 1).astype(int)
    y_pred_ksi = (y_pred >= 1).astype(int)
    y_prob_ksi = y_prob[:, 1] + y_prob[:, 2]
    ksi_auc = float(roc_auc_score(y_true_ksi, y_prob_ksi))
    ksi_recall = float(recall_score(y_true_ksi, y_pred_ksi, zero_division=0))

    per_class = {
        name: {
            "precision": round(float(report[name]["precision"]), 4),
            "recall": round(float(report[name]["recall"]), 4),
            "f1": round(float(report[name]["f1-score"]), 4),
            "support": int(report[name]["support"]),
        }
        for name in SEVERITY_ORDER
    }

    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "roc_auc_ovr_macro": round(roc_auc, 4),
        "high_risk_recall": per_class["HIGH"]["recall"],
        "ksi_roc_auc": round(ksi_auc, 4),
        "ksi_recall": round(ksi_recall, 4),
        "brier_score_multiclass": compute_multiclass_brier(y_true, y_prob, num_classes=3),
        "top_label_ece": compute_top_label_ece(y_true, y_prob, n_bins=10),
        "fatal_false_negatives": fatal_false_negative_breakdown(y_true, y_pred),
        "per_class": per_class,
        "confusion_matrix_labels": SEVERITY_ORDER,
        "confusion_matrix": cm,
    }


def _spatial_cv(make_estimator_fn, X: pd.DataFrame, y: np.ndarray, groups: pd.Series, use_sw: bool) -> Dict[str, float]:
    # Subsample up to 40k stratified rows for CV speed if large, keeping district groups intact
    if len(X) > 40000:
        idx = X.groupby(y, group_keys=False).apply(lambda g: g.sample(frac=40000 / len(X), random_state=RANDOM_STATE)).index
        X_cv, y_cv, g_cv = X.loc[idx].reset_index(drop=True), y[idx], groups.loc[idx].reset_index(drop=True)
    else:
        X_cv, y_cv, g_cv = X, y, groups

    sgkf = StratifiedGroupKFold(n_splits=5)
    macro_f1s: List[float] = []
    high_recalls: List[float] = []
    for tr_idx, val_idx in sgkf.split(X_cv, y_cv, g_cv):
        pipe = Pipeline([("prep", _build_preprocessor()), ("clf", make_estimator_fn())])
        if use_sw:
            sw = compute_sample_weight("balanced", y_cv[tr_idx])
            pipe.fit(X_cv.iloc[tr_idx], y_cv[tr_idx], clf__sample_weight=sw)
        else:
            pipe.fit(X_cv.iloc[tr_idx], y_cv[tr_idx])
        preds = pipe.predict(X_cv.iloc[val_idx])
        macro_f1s.append(float(f1_score(y_cv[val_idx], preds, average="macro", zero_division=0)))
        hm = y_cv[val_idx] == 2
        if hm.any():
            high_recalls.append(float((preds[hm] == 2).mean()))

    sp_f1 = float(np.mean(macro_f1s))
    sp_high = float(np.mean(high_recalls)) if high_recalls else 0.0
    return {
        "spatial_district_cv_macro_f1": round(sp_f1, 4),
        "spatial_district_cv_high_recall": round(sp_high, 4),
        "selection_score": round(0.7 * sp_f1 + 0.3 * sp_high, 4),
    }


def _compute_global_shap(pipe: Pipeline, X_sample: pd.DataFrame) -> List[Dict[str, Any]]:
    prep = pipe.named_steps["prep"]
    clf = pipe.named_steps["clf"]
    feature_names = list(prep.get_feature_names_out())
    X_trans = prep.transform(X_sample)
    if hasattr(X_trans, "toarray"):
        X_trans = X_trans.toarray()

    explainer = shap.TreeExplainer(clf)
    shap_vals = explainer.shap_values(X_trans)
    if isinstance(shap_vals, list):
        mean_abs = np.mean([np.mean(np.abs(v), axis=0) for v in shap_vals], axis=0)
        high_abs = np.mean(np.abs(shap_vals[2]), axis=0) if len(shap_vals) > 2 else mean_abs
    elif isinstance(shap_vals, np.ndarray) and shap_vals.ndim == 3:
        mean_abs = np.mean(np.abs(shap_vals), axis=(0, 2))
        high_abs = np.mean(np.abs(shap_vals[:, :, 2]), axis=0) if shap_vals.shape[2] > 2 else mean_abs
    else:
        mean_abs = np.mean(np.abs(shap_vals), axis=0)
        high_abs = mean_abs

    items: List[Dict[str, Any]] = [
        {
            "feature": str(fn),
            "mean_abs_shap": round(float(m), 5),
            "high_risk_mean_abs_shap": round(float(h), 5),
        }
        for fn, m, h in zip(feature_names, mean_abs, high_abs)
    ]
    items.sort(key=lambda x: float(x["mean_abs_shap"]), reverse=True)
    return items[:15]


def train_and_evaluate() -> Dict[str, Any]:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(PROCESSED_PATH)

    train_df = df[df["collision_year"] == 2023].reset_index(drop=True)
    test_df = df[df["collision_year"] == 2024].reset_index(drop=True)

    X_train = train_df[STATS19_ALL_MODEL_FEATURES].copy()
    y_train = train_df["severity_tier"].to_numpy(dtype=int)
    groups_train = train_df["district_group"]

    X_test = test_df[STATS19_ALL_MODEL_FEATURES].copy()
    y_test = test_df["severity_tier"].to_numpy(dtype=int)

    print(f"[STATS19] Train (2023): {len(train_df):,} | Temporal Holdout Test (2024): {len(test_df):,}")

    specs: Dict[str, Dict[str, Any]] = {
        "decision_tree": {
            "use_sw": False,
            "factory": lambda: DecisionTreeClassifier(
                max_depth=8, min_samples_leaf=25, class_weight="balanced", random_state=RANDOM_STATE
            ),
        },
        "random_forest": {
            "use_sw": False,
            "factory": lambda: RandomForestClassifier(
                n_estimators=150,
                max_depth=12,
                min_samples_leaf=15,
                class_weight="balanced_subsample",
                random_state=RANDOM_STATE,
                n_jobs=1,
            ),
        },
        "xgboost": {
            "use_sw": True,
            "factory": lambda: XGBClassifier(
                n_estimators=220,
                max_depth=5,
                learning_rate=0.06,
                subsample=0.85,
                colsample_bytree=0.85,
                objective="multi:softprob",
                num_class=3,
                eval_metric="mlogloss",
                random_state=RANDOM_STATE,
                n_jobs=1,
            ),
        },
    }

    results: Dict[str, Any] = {}
    fitted: Dict[str, Pipeline] = {}

    for name, spec in specs.items():
        cv = _spatial_cv(spec["factory"], X_train, y_train, groups_train, spec["use_sw"])
        pipe = Pipeline([("prep", _build_preprocessor()), ("clf", spec["factory"]())])
        if spec["use_sw"]:
            sw = compute_sample_weight("balanced", y_train)
            pipe.fit(X_train, y_train, clf__sample_weight=sw)
        else:
            pipe.fit(X_train, y_train)

        y_pred = pipe.predict(X_test)
        y_prob = pipe.predict_proba(X_test)
        test_metrics = _evaluate(y_test, y_pred, y_prob)

        results[name] = {"cv_metrics": cv, "temporal_test_metrics": test_metrics}
        fitted[name] = pipe
        print(
            f"  - {name:16s} | CV MacroF1={cv['spatial_district_cv_macro_f1']:.4f} "
            f"| Test MacroF1={test_metrics['macro_f1']:.4f} "
            f"| Test KSI-AUC={test_metrics['ksi_roc_auc']:.4f} "
            f"| Test HIGH Recall={test_metrics['high_risk_recall']:.4f}"
        )

    winner_name = max(specs.keys(), key=lambda n: results[n]["cv_metrics"]["selection_score"])
    winner_pipe = fitted[winner_name]
    print(f"[WINNER-AUX] Selected {winner_name}")

    baselines: Dict[str, Any] = {}
    for strat in ("most_frequent", "stratified"):
        dummy = Pipeline([("prep", _build_preprocessor()), ("clf", DummyClassifier(strategy=strat, random_state=RANDOM_STATE))])
        dummy.fit(X_train, y_train)
        baselines[f"dummy_{strat}"] = _evaluate(y_test, dummy.predict(X_test), dummy.predict_proba(X_test))

    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_STATE)
    sp_tr, sp_te = next(gss.split(X_train, y_train, groups_train))
    sp_pipe = Pipeline([("prep", _build_preprocessor()), ("clf", specs[winner_name]["factory"]())])
    if specs[winner_name]["use_sw"]:
        sp_pipe.fit(X_train.iloc[sp_tr], y_train[sp_tr], clf__sample_weight=compute_sample_weight("balanced", y_train[sp_tr]))
    else:
        sp_pipe.fit(X_train.iloc[sp_tr], y_train[sp_tr])
    spatial_holdout_metrics = _evaluate(
        y_train[sp_te], sp_pipe.predict(X_train.iloc[sp_te]), sp_pipe.predict_proba(X_train.iloc[sp_te])
    )
    spatial_holdout_metrics["held_out_districts"] = int(groups_train.iloc[sp_te].nunique())
    spatial_holdout_metrics["held_out_rows"] = int(len(sp_te))

    shap_sample = X_train.sample(n=min(1000, len(X_train)), random_state=RANDOM_STATE)
    shap_global = _compute_global_shap(winner_pipe, shap_sample)

    sha_2023 = None
    sha_2024 = None
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("datasets", {})
        sha_2023 = manifest.get("stats19_collision_2023", {}).get("sha256")
        sha_2024 = manifest.get("stats19_collision_2024", {}).get("sha256")

    trained_at = datetime.now(timezone.utc).isoformat()
    metrics_payload = {
        "model_version": MODEL_VERSION,
        "selected_algorithm": winner_name,
        "split_summary": {
            "train_rows": int(len(train_df)),
            "train_year": 2023,
            "test_rows": int(len(test_df)),
            "test_year": 2024,
        },
        "candidate_models": results,
        "baselines": baselines,
        "winner_test_metrics": results[winner_name]["temporal_test_metrics"],
        "winner_spatial_holdout_metrics": spatial_holdout_metrics,
        "winner_shap_global_top15": shap_global,
        "trained_at_utc": trained_at,
    }

    known_categories = {
        col: sorted(str(v) for v in X_train[col].dropna().unique().tolist())
        for col in STATS19_MODEL_CATEGORICAL_FEATURES
    }
    metadata_payload = {
        "version": MODEL_VERSION,
        "algorithm": winner_name,
        "dataset_name": "UK DfT STATS19 Road Safety Open Data (2023 Train / 2024 Test)",
        "dataset_sha256": {"collision_2023": sha_2023, "collision_2024": sha_2024},
        "domain": "uk_dft_stats19_2023_2024",
        "is_auxiliary_cross_domain": True,
        "domain_shift_disclaimer": (
            "Cross-domain auxiliary benchmark trained on Great Britain STATS19 collisions to quantify "
            "posted speed-limit, lighting, wet-surface, and vehicle-class severity relationships. "
            "Never presented as Indian historical crash data."
        ),
        "class_labels": SEVERITY_LABELS,
        "categorical_features": STATS19_MODEL_CATEGORICAL_FEATURES,
        "numeric_features": STATS19_MODEL_NUMERIC_FEATURES,
        "all_features": STATS19_ALL_MODEL_FEATURES,
        "known_categories": known_categories,
        "calibration_status": "uncalibrated",
        "safety_fitness": {
            "fit_for_autonomous_safety_gating": False,
            "recommended_use": "cross_domain_research_benchmark_only",
        },
        "transformed_feature_names": list(winner_pipe.named_steps["prep"].get_feature_names_out()),
        "trained_at_utc": trained_at,
    }

    joblib.dump(winner_pipe, ARTIFACT_DIR / "pipeline.joblib")
    (ARTIFACT_DIR / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    (ARTIFACT_DIR / "metadata.json").write_text(json.dumps(metadata_payload, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {MODEL_VERSION} artifacts to {ARTIFACT_DIR}")
    return metrics_payload


if __name__ == "__main__":
    train_and_evaluate()
