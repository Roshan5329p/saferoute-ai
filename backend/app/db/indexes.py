"""MongoDB index creation (unique, compound, sparse-idempotency, TTL, and GeoJSON 2dsphere indexes)."""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, GEOSPHERE

from backend.app.db.mongo import is_mock_database


async def _create_index_safe(collection: Any, keys: Any, is_mock: bool, **kwargs: Any) -> None:
    try:
        await collection.create_index(keys, **kwargs)
    except Exception:
        if not is_mock:
            raise


async def ensure_indexes(db: Any) -> None:
    is_mock = is_mock_database(db)

    # Users & Vehicles
    await _create_index_safe(db["users"], [("user_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["users"], [("email", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["vehicles"], [("vehicle_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["vehicles"], [("user_id", ASCENDING), ("is_active", ASCENDING)], is_mock)

    # Road Segments (GeoJSON 2dsphere on LineString geometry & Point midpoint)
    await _create_index_safe(db["road_segments"], [("segment_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["road_segments"], [("geometry", GEOSPHERE)], is_mock)
    await _create_index_safe(db["road_segments"], [("midpoint", GEOSPHERE)], is_mock)
    await _create_index_safe(db["road_segments"], [("highway_class", ASCENDING), ("area_type", ASCENDING)], is_mock)

    # Risk Assessments
    await _create_index_safe(
        db["risk_assessments"],
        [("segment_id", ASCENDING), ("vehicle_category", ASCENDING), ("assessed_at", DESCENDING)],
        is_mock,
    )
    await _create_index_safe(db["risk_assessments"], [("expires_at", ASCENDING)], is_mock, expireAfterSeconds=0)

    # ML Model Versions
    await _create_index_safe(db["ml_model_versions"], [("version", ASCENDING)], is_mock, unique=True)

    # Community Hazard Reports (GeoJSON 2dsphere + user history + idempotency + expiry queries)
    await _create_index_safe(db["hazard_reports"], [("report_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["hazard_reports"], [("location", GEOSPHERE)], is_mock)
    await _create_index_safe(
        db["hazard_reports"],
        [("idem_compound_key", ASCENDING)],
        is_mock,
        unique=True,
        sparse=True,
    )
    await _create_index_safe(
        db["hazard_reports"],
        [("user_id", ASCENDING), ("reported_at", DESCENDING)],
        is_mock,
    )
    await _create_index_safe(
        db["hazard_reports"],
        [("status", ASCENDING), ("category", ASCENDING), ("reported_at", DESCENDING)],
        is_mock,
    )
    await _create_index_safe(db["hazard_reports"], [("expires_at", ASCENDING)], is_mock)

    # Verification Records
    await _create_index_safe(db["verification_records"], [("verification_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(
        db["verification_records"],
        [("idempotency_key", ASCENDING)],
        is_mock,
        unique=True,
        sparse=True,
    )
    await _create_index_safe(
        db["verification_records"],
        [("report_id", ASCENDING), ("created_at", DESCENDING)],
        is_mock,
    )

    # Routes & Journeys
    await _create_index_safe(db["routes"], [("route_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["routes"], [("user_id", ASCENDING), ("created_at", DESCENDING)], is_mock)
    await _create_index_safe(db["user_journeys"], [("journey_id", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["user_journeys"], [("user_id", ASCENDING), ("started_at", DESCENDING)], is_mock)

    # Weather Observations
    await _create_index_safe(db["weather_observations"], [("cell_key", ASCENDING)], is_mock, unique=True)
    await _create_index_safe(db["weather_observations"], [("location", GEOSPHERE)], is_mock)
    await _create_index_safe(db["weather_observations"], [("expires_at", ASCENDING)], is_mock, expireAfterSeconds=0)

    # Notification History & Audit Logs
    await _create_index_safe(
        db["notification_history"],
        [("user_id", ASCENDING), ("journey_id", ASCENDING), ("ref_id", ASCENDING), ("triggered_at", DESCENDING)],
        is_mock,
    )
    await _create_index_safe(db["audit_logs"], [("created_at", DESCENDING)], is_mock)
    await _create_index_safe(db["audit_logs"], [("entity_type", ASCENDING), ("entity_id", ASCENDING)], is_mock)
