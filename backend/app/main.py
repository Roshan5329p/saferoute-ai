"""SafeRoute AI Shared FastAPI Backend Entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import close_db, connect_db, get_database
from backend.app.db.sync_models import sync_ml_models_to_db
from backend.app.middleware import SecurityAndObservabilityMiddleware
from backend.app.observability import configure_structured_logging, metrics_registry, request_id_ctx
from backend.app.routers import admin, auth, maps, navigation, reports, roads, vehicles, weather
from ml.src.api import get_ml_service
from ml.src.api import router as ml_router

configure_structured_logging()
logger = logging.getLogger("saferoute.backend")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_settings().validate_production_security()
    logger.info("Initializing SafeRoute AI backend services...")
    db = await connect_db()
    await ensure_indexes(db)
    ml_service = get_ml_service()
    await sync_ml_models_to_db(db, ml_service)
    logger.info("MongoDB connected, indexes verified, ML models loaded & synced.")
    try:
        yield
    finally:
        await close_db()
        logger.info("MongoDB connection closed.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Shared backend for SafeRoute AI Mobile, Web, and Authority Administration platforms.",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityAndObservabilityMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX or None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
        req_id = request_id_ctx.get("unknown")
        logger.exception("Unhandled error during %s %s request_id=%s", request.method, request.url.path, req_id)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": req_id},
            headers={"X-Request-ID": req_id},
        )

    @app.get("/health", tags=["Health"])
    async def root_health():
        ml_svc = get_ml_service()
        return {
            "status": "ok",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "ml_primary_model": ml_svc.nhai_metadata["version"],
            "ml_auxiliary_model": ml_svc.stats19_metadata["version"] if ml_svc.stats19_metadata else None,
            "ml_safety_scoring_enabled": settings.ML_SAFETY_SCORING_ENABLED,
        }

    @app.get("/ready", tags=["Health"])
    async def readiness_check(request: Request):
        db_dep = app.dependency_overrides.get(get_database, get_database)
        try:
            db = db_dep()
            await db["road_segments"].count_documents({}, limit=1)
            db_ok = True
        except Exception:
            logger.exception("Database readiness check failed")
            db_ok = False
        snap = metrics_registry.snapshot()
        status_code = 200 if db_ok else 503
        return JSONResponse(
            status_code=status_code,
            content={
                "status": "ready" if db_ok else "degraded",
                "database_connected": db_ok,
                "third_party_providers": {
                    "routing": "openrouteservice_or_osrm",
                    "weather": "open_meteo",
                    "geocoding": "photon_and_nominatim",
                    "provider_failures_since_boot": snap["provider_failures"],
                },
                "metrics": snap,
            },
        )

    api_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(vehicles.router, prefix=api_prefix)
    app.include_router(weather.router, prefix=api_prefix)
    app.include_router(maps.router, prefix=api_prefix)
    app.include_router(roads.router, prefix=api_prefix)
    app.include_router(reports.router, prefix=api_prefix)
    app.include_router(navigation.router, prefix=api_prefix)
    app.include_router(admin.router, prefix=api_prefix)
    app.include_router(ml_router, prefix=api_prefix)

    return app


app = create_app()
