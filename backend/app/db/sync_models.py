"""Synchronize Phase 2 versioned ML model artifacts into MongoDB ml_model_versions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ml.src.inference import MLInferenceService


async def sync_ml_models_to_db(db: Any, ml_service: MLInferenceService) -> None:
    info = ml_service.get_models_info()
    now_utc = datetime.now(timezone.utc)

    for key, payload in info.items():
        meta = payload.get("metadata", {})
        version = meta.get("version")
        if not version:
            continue
        doc = {
            "model_key": key,
            "version": version,
            "algorithm": meta.get("algorithm"),
            "dataset_name": meta.get("dataset_name"),
            "domain": meta.get("domain"),
            "is_auxiliary_cross_domain": bool(meta.get("is_auxiliary_cross_domain", False)),
            "is_active": True,
            "metadata": meta,
            "winner_test_metrics": payload.get("winner_test_metrics"),
            "split_summary": payload.get("split_summary"),
            "shap_global_top15": payload.get("shap_global_top15"),
            "synced_at_utc": now_utc,
        }
        await db["ml_model_versions"].update_one(
            {"version": version},
            {"$set": doc},
            upsert=True,
        )
