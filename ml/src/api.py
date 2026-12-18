"""FastAPI router and standalone app for SafeRoute AI ML inference."""

from __future__ import annotations

from functools import lru_cache
from typing import List

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel, Field

from ml.src.inference import MLInferenceService, SegmentMLRequest, SegmentMLResponse

router = APIRouter(prefix="/ml", tags=["ML Inference"])


@lru_cache(maxsize=1)
def get_ml_service() -> MLInferenceService:
    return MLInferenceService()


class BatchMLRequest(BaseModel):
    segments: List[SegmentMLRequest] = Field(..., min_length=1, max_length=200)


class BatchMLResponse(BaseModel):
    count: int
    predictions: List[SegmentMLResponse]


@router.get("/health")
def ml_health():
    svc = get_ml_service()
    return {
        "status": "ok",
        "primary_model_version": svc.nhai_metadata["version"],
        "auxiliary_model_version": svc.stats19_metadata["version"] if svc.stats19_metadata else None,
    }


@router.get("/models")
def ml_models():
    svc = get_ml_service()
    return svc.get_models_info()


@router.post("/predict", response_model=SegmentMLResponse)
def ml_predict(req: SegmentMLRequest) -> SegmentMLResponse:
    svc = get_ml_service()
    return svc.predict(req)


@router.post("/predict/batch", response_model=BatchMLResponse)
def ml_predict_batch(req: BatchMLRequest) -> BatchMLResponse:
    svc = get_ml_service()
    preds = [svc.predict(seg) for seg in req.segments]
    return BatchMLResponse(count=len(preds), predictions=preds)


def create_app() -> FastAPI:
    app = FastAPI(title="SafeRoute AI ML Inference Service", version="1.0.0")
    app.include_router(router)
    return app


app = create_app()
