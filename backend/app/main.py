"""SafeRoute AI Shared FastAPI Backend Entrypoint."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import close_db, connect_db
from backend.app.db.sync_models import sync_ml_models_to_db
from backend.app.routers import admin, auth, maps, navigation, reports, roads, vehicles, weather
from ml.src.api import get_ml_service
from ml.src.api import router as ml_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("saferoute.backend")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_timing_middleware(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        logger.info("%s %s -> %s (%.2f ms)", request.method, request.url.path, response.status_code, elapsed_ms)
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error during %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error_type": type(exc).__name__},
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
        }

    # Shared API v1 routes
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
