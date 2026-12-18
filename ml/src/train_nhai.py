"""Train, tune, evaluate, explain, and persist the primary NHAI Highway Severity Model (nhai_v1).

Strict leakage controls:
- Dataset already deduplicated prior to split (ml.src.eda_and_clean).
- Temporal holdout test set: year >= 2022 (2022-2023), completely untouched during CV/tuning/selection.
- Training set: year <= 2018 (2013-2018).
- Model selection uses 5-fold StratifiedGroupKFold (grouped by highway chainage_block) inside train.
- Only pre-crash runtime-observable features are included.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight
from xgboost import XGBClassifier

from ml.src.codebooks import (
    NHAI_ALL_MODEL_FEATURES,
    NHAI_MODEL_CATEGORICAL_FEATURES,
    NHAI_MODEL_NUMERIC_FEATURES,
    SEVERITY_LABELS,
    SEVERITY_ORDER,
)
from ml.src.metrics_utils import (
    compute_multiclass_brier,
    compute_top_label_ece,
    fatal_false_negative_breakdown,
)

ML_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_PATH = ML_ROOT / "data" / "processed" / "nhai_clean.csv"
MANIFEST_PATH = ML_ROOT / "data" / "raw" / "manifest.json"
ARTIFACT_DIR = ML_ROOT / "artifacts" / "nhai_v1"

RANDOM_STATE = 42
MODEL_VERSION = "nhai_v1.0.0"


def _build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                NHAI_MODEL_CATEGORICAL_FEATURES,
            ),
            ("num", StandardScaler(), NHAI_MODEL_NUMERIC_FEATURES),
        ],
        remainder="drop",
    )


def _evaluate_predictions(y_true: np.ndarray, y_pred: np.ndarray, y_prob: np.ndarray) -> Dict[str, Any]:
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
    try:
        roc_auc = float(roc_auc_score(y_true, y_prob, multi_class="ovr", average="macro", labels=labels))
    except ValueError:
        roc_auc = None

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
        "roc_auc_ovr_macro": round(roc_auc, 4) if roc_auc is not None else None,
        "high_risk_recall": per_class["HIGH"]["recall"],
        "brier_score_multiclass": compute_multiclass_brier(y_true, y_prob, num_classes=3),
        "top_label_ece": compute_top_label_ece(y_true, y_prob, n_bins=10),
        "fatal_false_negatives": fatal_false_negative_breakdown(y_true, y_pred),
        "per_class": per_class,
        "confusion_matrix_labels": SEVERITY_ORDER,
        "confusion_matrix": cm,
    }


def _cross_val_score_model(
    make_estimator_fn,
    X: pd.DataFrame,
    y: np.ndarray,
    groups: pd.Series,
    use_sample_weight: bool = False,
) -> Dict[str, float]:
    sgkf = StratifiedGroupKFold(n_splits=5)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)

    def _run_cv(splitter, split_groups=None) -> Tuple[float, float]:
        macro_f1s: List[float] = []
        high_recalls: List[float] = []
        iter_splits = splitter.split(X, y, split_groups) if split_groups is not None else splitter.split(X, y)
        for tr_idx, val_idx in iter_splits:
            X_tr, X_val = X.iloc[tr_idx], X.iloc[val_idx]
            y_tr, y_val = y[tr_idx], y[val_idx]
            pipe = Pipeline([("prep", _build_preprocessor()), ("clf", make_estimator_fn())])
            if use_sample_weight:
                sw = compute_sample_weight(class_weight="balanced", y=y_tr)
                pipe.fit(X_tr, y_tr, clf__sample_weight=sw)
            else:
                pipe.fit(X_tr, y_tr)
            preds = pipe.predict(X_val)
            macro_f1s.append(float(f1_score(y_val, preds, average="macro", zero_division=0)))
            high_mask = y_val == 2
            if high_mask.any():
                high_recalls.append(float((preds[high_mask] == 2).mean()))
        return float(np.mean(macro_f1s)), float(np.mean(high_recalls)) if high_recalls else 0.0

    sp_f1, sp_high = _run_cv(sgkf, groups)
    st_f1, st_high = _run_cv(skf, None)
    return {
        "spatial_group_cv_macro_f1": round(sp_f1, 4),
        "spatial_group_cv_high_recall": round(sp_high, 4),
        "stratified_cv_macro_f1": round(st_f1, 4),
        "stratified_cv_high_recall": round(st_high, 4),
        "selection_score": round(0.7 * sp_f1 + 0.3 * sp_high, 4),
    }


def _tune_candidates(X_train: pd.DataFrame, y_train: np.ndarray, groups: pd.Series) -> Dict[str, Any]:
    candidates: Dict[str, Dict[str, Any]] = {}

    # 1. Decision Tree baseline (light depth tuning)
    best_dt_cfg = {"max_depth": 6, "min_samples_leaf": 10}
    best_dt_cv = {"selection_score": -1.0}
    for depth in [4, 6, 8]:
        for leaf in [5, 15]:
            cv = _cross_val_score_model(
                lambda d=depth, leaf_sz=leaf: DecisionTreeClassifier(
                    max_depth=d, min_samples_leaf=leaf_sz, class_weight="balanced", random_state=RANDOM_STATE
                ),
                X_train,
                y_train,
                groups,
            )
            if cv["selection_score"] > best_dt_cv["selection_score"]:
                best_dt_cv = cv
                best_dt_cfg = {"max_depth": depth, "min_samples_leaf": leaf}
    candidates["decision_tree"] = {
        "params": best_dt_cfg,
        "cv": best_dt_cv,
        "use_sample_weight": False,
        "factory": lambda cfg=best_dt_cfg: DecisionTreeClassifier(
            **cfg, class_weight="balanced", random_state=RANDOM_STATE
        ),
    }

    # 2. Random Forest (tuned via spatial-block CV)
    best_rf_cfg: Dict[str, Any] = {"n_estimators": 250, "max_depth": 8, "min_samples_leaf": 5}
    best_rf_cv = {"selection_score": -1.0}
    for n_est in [200, 350]:
        for rf_depth in [6, 10, None]:
            for leaf in [3, 8]:
                cv = _cross_val_score_model(
                    lambda n=n_est, d=rf_depth, leaf_sz=leaf: RandomForestClassifier(
                        n_estimators=n,
                        max_depth=d,
                        min_samples_leaf=leaf_sz,
                        class_weight="balanced_subsample",
                        random_state=RANDOM_STATE,
                        n_jobs=1,
                    ),
                    X_train,
                    y_train,
                    groups,
                )
                if cv["selection_score"] > best_rf_cv["selection_score"]:
                    best_rf_cv = cv
                    best_rf_cfg = {"n_estimators": n_est, "max_depth": rf_depth, "min_samples_leaf": leaf}
    candidates["random_forest"] = {
        "params": best_rf_cfg,
        "cv": best_rf_cv,
        "use_sample_weight": False,
        "factory": lambda cfg=best_rf_cfg: RandomForestClassifier(
            **cfg, class_weight="balanced_subsample", random_state=RANDOM_STATE, n_jobs=1
        ),
    }

    # 3. XGBoost (tuned via spatial-block CV with inverse-frequency weights)
    best_xgb_cfg = {"n_estimators": 200, "max_depth": 4, "learning_rate": 0.05, "subsample": 0.85}
    best_xgb_cv = {"selection_score": -1.0}
    for n_est in [150, 250]:
        for depth in [3, 5]:
            for lr in [0.03, 0.08]:
                cv = _cross_val_score_model(
                    lambda n=n_est, d=depth, lr_val=lr: XGBClassifier(
                        n_estimators=n,
                        max_depth=d,
                        learning_rate=lr_val,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        objective="multi:softprob",
                        num_class=3,
                        eval_metric="mlogloss",
                        random_state=RANDOM_STATE,
                        n_jobs=1,
                    ),
                    X_train,
                    y_train,
                    groups,
                    use_sample_weight=True,
                )
                if cv["selection_score"] > best_xgb_cv["selection_score"]:
                    best_xgb_cv = cv
                    best_xgb_cfg = {"n_estimators": n_est, "max_depth": depth, "learning_rate": lr, "subsample": 0.85}
    candidates["xgboost"] = {
        "params": best_xgb_cfg,
        "cv": best_xgb_cv,
        "use_sample_weight": True,
        "factory": lambda cfg=best_xgb_cfg: XGBClassifier(
            **cfg,
            colsample_bytree=0.85,
            objective="multi:softprob",
            num_class=3,
            eval_metric="mlogloss",
            random_state=RANDOM_STATE,
            n_jobs=1,
        ),
    }

    # 4. Logistic Regression baseline
    lr_cv = _cross_val_score_model(
        lambda: LogisticRegression(class_weight="balanced", max_iter=1000, random_state=RANDOM_STATE),
        X_train,
        y_train,
        groups,
    )
    candidates["logistic_regression"] = {
        "params": {"C": 1.0, "class_weight": "balanced"},
        "cv": lr_cv,
        "use_sample_weight": False,
        "factory": lambda: LogisticRegression(class_weight="balanced", max_iter=1000, random_state=RANDOM_STATE),
    }

    return candidates


def _compute_global_shap(pipe: Pipeline, X_sample: pd.DataFrame, model_name: str) -> List[Dict[str, Any]]:
    prep = pipe.named_steps["prep"]
    clf = pipe.named_steps["clf"]
    feature_names = list(prep.get_feature_names_out())
    X_trans = prep.transform(X_sample)
    if hasattr(X_trans, "toarray"):
        X_trans = X_trans.toarray()

    if model_name in {"decision_tree", "random_forest", "xgboost"}:
        explainer = shap.TreeExplainer(clf)
        shap_vals = explainer.shap_values(X_trans)
    else:
        explainer = shap.LinearExplainer(clf, X_trans)
        shap_vals = explainer.shap_values(X_trans)

    # Normalize shape across shap versions: list of (n, f), or 3D ndarray (n, f, c)
    if isinstance(shap_vals, list):
        arr = np.mean([np.abs(v) for v in shap_vals], axis=0)
        mean_abs = np.mean(arr, axis=0)
        high_abs = np.mean(np.abs(shap_vals[2]), axis=0) if len(shap_vals) > 2 else mean_abs
    elif isinstance(shap_vals, np.ndarray) and shap_vals.ndim == 3:
        mean_abs = np.mean(np.abs(shap_vals), axis=(0, 2))
        high_abs = np.mean(np.abs(shap_vals[:, :, 2]), axis=0) if shap_vals.shape[2] > 2 else mean_abs
    else:
        mean_abs = np.mean(np.abs(shap_vals), axis=0)
        high_abs = mean_abs

    items: List[Dict[str, Any]] = []
    for fname, m_val, h_val in zip(feature_names, mean_abs, high_abs):
        items.append(
            {
                "feature": str(fname),
                "mean_abs_shap": round(float(m_val), 5),
                "high_risk_mean_abs_shap": round(float(h_val), 5),
            }
        )
    items.sort(key=lambda x: float(x["mean_abs_shap"]), reverse=True)
    return items[:15]


def train_and_evaluate() -> Dict[str, Any]:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(PROCESSED_PATH)

    # Verify strict temporal disjointness (raw exact duplicates already removed in eda_and_clean)
    train_df = df[df["year"] <= 2018].reset_index(drop=True)
    test_df = df[df["year"] >= 2022].reset_index(drop=True)
    assert set(train_df["year"]).isdisjoint(set(test_df["year"])), "Train and test years overlap!"

    X_train = train_df[NHAI_ALL_MODEL_FEATURES].copy()
    y_train = train_df["severity_tier"].to_numpy(dtype=int)
    groups_train = train_df["chainage_block"]

    X_test = test_df[NHAI_ALL_MODEL_FEATURES].copy()
    y_test = test_df["severity_tier"].to_numpy(dtype=int)

    unique_test_classes = set(np.unique(y_test).tolist())
    if unique_test_classes != {0, 1, 2}:
        raise RuntimeError(f"NHAI temporal holdout missing classes! Present: {unique_test_classes}")

    print(f"[NHAI] Train (2013-2018): {len(train_df):,} | Temporal Holdout Test (2022-2023): {len(test_df):,}")

    candidates = _tune_candidates(X_train, y_train, groups_train)

    results_table: Dict[str, Any] = {}
    fitted_pipelines: Dict[str, Pipeline] = {}

    for name, spec in candidates.items():
        pipe = Pipeline([("prep", _build_preprocessor()), ("clf", spec["factory"]())])
        if spec["use_sample_weight"]:
            sw = compute_sample_weight(class_weight="balanced", y=y_train)
            pipe.fit(X_train, y_train, clf__sample_weight=sw)
        else:
            pipe.fit(X_train, y_train)

        y_pred = pipe.predict(X_test)
        y_prob = pipe.predict_proba(X_test)
        test_metrics = _evaluate_predictions(y_test, y_pred, y_prob)

        results_table[name] = {
            "tuned_params": spec["params"],
            "cv_metrics": spec["cv"],
            "temporal_test_metrics": test_metrics,
        }
        fitted_pipelines[name] = pipe
        print(
            f"  - {name:20s} | CV MacroF1={spec['cv']['spatial_group_cv_macro_f1']:.4f} "
            f"| Test Acc={test_metrics['accuracy']:.4f} "
            f"| Test MacroF1={test_metrics['macro_f1']:.4f} "
            f"| Test HIGH Recall={test_metrics['high_risk_recall']:.4f}"
        )

    # Select winner strictly by spatial-block CV selection_score (never peeking at test set!)
    winner_name = max(candidates.keys(), key=lambda n: candidates[n]["cv"]["selection_score"])
    winner_pipe = fitted_pipelines[winner_name]
    print(f"[WINNER] Selected {winner_name} via Spatial-Block CV selection_score={candidates[winner_name]['cv']['selection_score']:.4f}")

    # Dummy baselines for honest comparison against chance/majority class
    baselines: Dict[str, Any] = {}
    for strat in ("most_frequent", "stratified"):
        dummy = Pipeline([("prep", _build_preprocessor()), ("clf", DummyClassifier(strategy=strat, random_state=RANDOM_STATE))])
        dummy.fit(X_train, y_train)
        d_pred = dummy.predict(X_test)
        d_prob = dummy.predict_proba(X_test)
        baselines[f"dummy_{strat}"] = _evaluate_predictions(y_test, d_pred, d_prob)

    # Explicit spatial holdout evaluation (20% of unique 10km chainage blocks held out completely)
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_STATE)
    sp_tr_idx, sp_te_idx = next(gss.split(X_train, y_train, groups_train))
    sp_pipe = Pipeline([("prep", _build_preprocessor()), ("clf", candidates[winner_name]["factory"]())])
    if candidates[winner_name]["use_sample_weight"]:
        sp_sw = compute_sample_weight(class_weight="balanced", y=y_train[sp_tr_idx])
        sp_pipe.fit(X_train.iloc[sp_tr_idx], y_train[sp_tr_idx], clf__sample_weight=sp_sw)
    else:
        sp_pipe.fit(X_train.iloc[sp_tr_idx], y_train[sp_tr_idx])
    spatial_holdout_metrics = _evaluate_predictions(
        y_train[sp_te_idx], sp_pipe.predict(X_train.iloc[sp_te_idx]), sp_pipe.predict_proba(X_train.iloc[sp_te_idx])
    )
    spatial_holdout_metrics["held_out_blocks"] = int(groups_train.iloc[sp_te_idx].nunique())
    spatial_holdout_metrics["held_out_rows"] = int(len(sp_te_idx))

    # Permutation importance on untouched temporal test set
    perm = permutation_importance(
        winner_pipe, X_test, y_test, n_repeats=10, random_state=RANDOM_STATE, scoring="f1_macro", n_jobs=1
    )
    perm_raw: List[Dict[str, Any]] = [
        {
            "feature": feat,
            "importance_mean": round(float(m), 5),
            "importance_std": round(float(s), 5),
        }
        for feat, m, s in zip(NHAI_ALL_MODEL_FEATURES, perm.importances_mean, perm.importances_std)
    ]
    perm_items = sorted(
        perm_raw,
        key=lambda x: float(x["importance_mean"]),
        reverse=True,
    )

    # Global SHAP on up to 500 stratified train rows
    shap_sample = X_train.sample(n=min(500, len(X_train)), random_state=RANDOM_STATE)
    shap_global = _compute_global_shap(winner_pipe, shap_sample, winner_name)

    dataset_sha = None
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        dataset_sha = manifest.get("datasets", {}).get("nhai_accidents", {}).get("sha256")

    trained_at = datetime.now(timezone.utc).isoformat()
    metrics_payload = {
        "model_version": MODEL_VERSION,
        "selected_algorithm": winner_name,
        "selection_criterion": "0.7 * spatial_group_cv_macro_f1 + 0.3 * spatial_group_cv_high_recall (train-only CV)",
        "split_summary": {
            "train_rows": int(len(train_df)),
            "train_years": "2013-2018",
            "test_rows": int(len(test_df)),
            "test_years": "2022-2023",
            "train_class_counts": {SEVERITY_LABELS[int(k)]: int(v) for k, v in pd.Series(y_train).value_counts().items()},
            "test_class_counts": {SEVERITY_LABELS[int(k)]: int(v) for k, v in pd.Series(y_test).value_counts().items()},
        },
        "candidate_models": results_table,
        "baselines": baselines,
        "winner_test_metrics": results_table[winner_name]["temporal_test_metrics"],
        "winner_spatial_holdout_metrics": spatial_holdout_metrics,
        "winner_shap_global_top15": shap_global,
        "winner_permutation_importance_test": perm_items,
        "trained_at_utc": trained_at,
    }

    known_categories = {
        col: sorted(str(v) for v in X_train[col].dropna().unique().tolist())
        for col in NHAI_MODEL_CATEGORICAL_FEATURES
    }
    winner_test = results_table[winner_name]["temporal_test_metrics"]
    metadata_payload = {
        "version": MODEL_VERSION,
        "algorithm": winner_name,
        "dataset_name": "NHAI Selected Indian Highways Crash Dataset (Zenodo 10.5281/zenodo.16946653)",
        "dataset_sha256": dataset_sha,
        "domain": "india_nhai_highways",
        "is_auxiliary_cross_domain": False,
        "prediction_target": "Conditional crash severity tier (LOW=Minor/PDO, MEDIUM=Grievous, HIGH=Fatal) given collision context",
        "class_labels": SEVERITY_LABELS,
        "categorical_features": NHAI_MODEL_CATEGORICAL_FEATURES,
        "numeric_features": NHAI_MODEL_NUMERIC_FEATURES,
        "all_features": NHAI_ALL_MODEL_FEATURES,
        "known_categories": known_categories,
        "calibration_status": "uncalibrated",
        "safety_fitness": {
            "fit_for_autonomous_safety_gating": False,
            "recommended_use": "experimental_advisory_and_shap_research_only",
            "rationale": (
                f"Temporal holdout macro_f1={winner_test['macro_f1']}, high_risk_recall={winner_test['high_risk_recall']}, "
                f"roc_auc={winner_test['roc_auc_ovr_macro']}, top_label_ece={winner_test['top_label_ece']} "
                "indicate weak discriminative power from pre-crash static attributes alone; gated off in safety scoring."
            ),
        },
        "excluded_leakage_columns": ["Causes_D", "Vehicle_Type_Involved_J_V2", "Accident_Location_A_Chainage_km"],
        "transformed_feature_names": list(winner_pipe.named_steps["prep"].get_feature_names_out()),
        "limitations": [
            "Predicts conditional crash severity if a crash occurs, NOT absolute future crash probability (no AADT traffic exposure denominator).",
            "Trained on 4 NHAI National Highway corridors (Maharashtra, Jharkhand/WB, Tamil Nadu); rural district roads outside NH corridors rely on feature transfer plus OSM geometry rules.",
            "Original Zenodo CSV contained ~2x exact duplicate rows (8,116 -> 4,053); deduplicated prior to all splitting.",
            "Probabilities are uncalibrated tree leaf empirical frequencies; max_class_probability is NOT a calibrated certainty guarantee.",
        ],
        "trained_at_utc": trained_at,
    }

    joblib.dump(winner_pipe, ARTIFACT_DIR / "pipeline.joblib")
    (ARTIFACT_DIR / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    (ARTIFACT_DIR / "metadata.json").write_text(json.dumps(metadata_payload, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {MODEL_VERSION} artifacts to {ARTIFACT_DIR}")
    return metrics_payload


if __name__ == "__main__":
    train_and_evaluate()
