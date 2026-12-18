"""Phase 4 API Abuse Controls, Error Sanitization & Multi-Write Consistency Tests (P1.4, P1.5, P2.7)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import Settings, get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import get_database
from backend.app.main import create_app
from backend.app.middleware import rate_limiter
from backend.app.routers import maps as maps_router


@pytest.fixture()
def sec_client(monkeypatch):
    monkeypatch.setenv("ADMIN_BOOTSTRAP_SECRET", "SEC_ADMIN_99")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "8192")
    get_settings.cache_clear()
    rate_limiter.reset()

    mock_db = AsyncMongoMockClient()["p1_sec_test"]
    asyncio.run(ensure_indexes(mock_db))

    @asynccontextmanager
    async def _noop(_app):
        yield

    app = create_app()
    app.router.lifespan_context = _noop
    app.dependency_overrides[get_database] = lambda: mock_db

    with TestClient(app) as client:
        yield client, mock_db

    rate_limiter.reset()
    get_settings.cache_clear()


def test_p14_security_rate_limit_payload_size_image_url_and_error_sanitization(sec_client, monkeypatch):
    client, _ = sec_client

    # Register rider & verify X-Request-ID header is always present
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "secrider@example.com", "password": "StrongPassword123!", "full_name": "Sec Rider"},
    )
    assert reg.status_code == 201
    assert "x-request-id" in reg.headers
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 1. Invalid / SSRF image_url rejected (422)
    for bad_url in (
        "javascript:alert(1)",
        "http://insecure.example.com/a.jpg",
        "https://127.0.0.1/secret.png",
        "https://169.254.169.254/latest/meta-data",
    ):
        r = client.post(
            "/api/v1/reports",
            headers=hdr,
            json={
                "category": "pothole",
                "lat": 12.95,
                "lon": 80.24,
                "description": "Valid description here",
                "image_url": bad_url,
            },
        )
        assert r.status_code == 422, f"Expected 422 for {bad_url}, got {r.status_code}"

    # 2. Oversized request payload (> 8192 bytes configured) rejected with 413
    oversized = client.post(
        "/api/v1/reports",
        headers=hdr,
        json={"category": "pothole", "lat": 12.95, "lon": 80.24, "description": "A" * 10000},
    )
    assert oversized.status_code == 413

    # 3. Provider failure returns generic error without secret/internal exception details
    async def _boom(*args, **kwargs):
        raise RuntimeError("SECRET_INTERNAL_TOKEN=xyz123 connection refused to upstream-host")

    monkeypatch.setattr(maps_router._geocoder, "search", _boom)
    geo_err = client.get("/api/v1/maps/search?q=Tambaram")
    assert geo_err.status_code == 502
    assert "SECRET_INTERNAL_TOKEN" not in geo_err.text
    assert "upstream-host" not in geo_err.text

    # 4. Report rate limit triggers 429 + Retry-After after 15 POST /reports
    rate_limiter.reset()
    statuses = []
    for i in range(17):
        resp = client.post(
            "/api/v1/reports",
            headers=hdr,
            json={"category": "other", "lat": 12.1 + i * 0.01, "lon": 80.1, "description": f"Hazard check #{i}"},
        )
        statuses.append(resp.status_code)
    assert 429 in statuses

    # 5. Readiness check reports DB status
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database_connected"] is True


def test_p15_failure_injection_rollback_and_idempotency(sec_client, monkeypatch):
    client, mock_db = sec_client

    # 1. Inject DB failure on vehicles.insert_one during /auth/register -> users doc MUST roll back!
    coll_cls = type(mock_db["vehicles"])
    orig_insert_one = coll_cls.insert_one

    async def _fail_on_target(self, *args, **kwargs):
        if getattr(self, "name", "") == "vehicles":
            raise RuntimeError("Simulated write failure mid-registration")
        return await orig_insert_one(self, *args, **kwargs)

    monkeypatch.setattr(coll_cls, "insert_one", _fail_on_target)
    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/auth/register",
            json={"email": "rollback_user@example.com", "password": "StrongPassword123!", "full_name": "Rollback User"},
        )
    monkeypatch.setattr(coll_cls, "insert_one", orig_insert_one)
    orphaned = asyncio.run(mock_db["users"].find_one({"email": "rollback_user@example.com"}))
    assert orphaned is None

    # 2. Register rider & admin properly
    r_tok = client.post(
        "/api/v1/auth/register",
        json={"email": "idem_rider@example.com", "password": "StrongPassword123!", "full_name": "Idem Rider"},
    ).json()["access_token"]
    a_tok = client.post(
        "/api/v1/auth/register",
        json={
            "email": "idem_adm@saferoute.ai",
            "password": "StrongPassword123!",
            "full_name": "Idem Admin",
            "admin_secret": "SEC_ADMIN_99",
        },
    ).json()["access_token"]
    r_hdr = {"Authorization": f"Bearer {r_tok}"}
    a_hdr = {"Authorization": f"Bearer {a_tok}"}

    # Idempotent report submission (same client_report_id replayed twice creates only 1 doc)
    cr_1 = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={
            "category": "pothole",
            "lat": 12.91,
            "lon": 80.22,
            "description": "Offline queue retry test",
            "client_report_id": "offline-key-abc-1",
        },
    )
    cr_2 = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={
            "category": "pothole",
            "lat": 12.91,
            "lon": 80.22,
            "description": "Offline queue retry test",
            "client_report_id": "offline-key-abc-1",
        },
    )
    assert cr_1.status_code == 201 and cr_2.status_code == 201
    assert cr_2.json()["idempotent_replay"] is True
    assert cr_1.json()["report"]["report_id"] == cr_2.json()["report"]["report_id"]
    rid = cr_1.json()["report"]["report_id"]

    # 3. Failure injection during admin review (audit_logs.insert_one fails) -> report status & verification_records roll back!
    async def _fail_audit(self, *args, **kwargs):
        if getattr(self, "name", "") == "audit_logs":
            raise RuntimeError("Simulated audit write error")
        return await orig_insert_one(self, *args, **kwargs)

    monkeypatch.setattr(coll_cls, "insert_one", _fail_audit)
    with pytest.raises(RuntimeError):
        client.patch(
            f"/api/v1/admin/reports/{rid}/review",
            headers=a_hdr,
            json={"action": "verify", "notes": "Should roll back"},
        )
    monkeypatch.setattr(coll_cls, "insert_one", orig_insert_one)

    after_fail_doc = asyncio.run(mock_db["hazard_reports"].find_one({"report_id": rid}))
    ver_count = asyncio.run(mock_db["verification_records"].count_documents({"report_id": rid}))
    assert after_fail_doc["status"] == "pending"
    assert ver_count == 0


def test_production_security_guardrails_cors_and_headers(sec_client):
    client, _ = sec_client

    # 1. Production security guardrails reject dev defaults, empty MongoDB URI, and wildcard CORS
    bad_jwt = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="CHANGE_ME_DEV_ONLY_REPLACE_IN_ENV",
        MONGODB_URI="mongodb+srv://user:pass@cluster.example.net/db",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        bad_jwt.validate_production_security()

    short_jwt = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="too-short-secret",
        MONGODB_URI="mongodb+srv://user:pass@cluster.example.net/db",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        short_jwt.validate_production_security()

    no_mongo = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="S" * 40,
        MONGODB_URI="",
    )
    with pytest.raises(RuntimeError, match="MONGODB_URI"):
        no_mongo.validate_production_security()

    wildcard_cors = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="S" * 40,
        MONGODB_URI="mongodb+srv://user:pass@cluster.example.net/db",
        ALLOWED_ORIGINS="*",
    )
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"):
        wildcard_cors.validate_production_security()

    valid_prod = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="S" * 40,
        MONGODB_URI="mongodb+srv://user:pass@cluster.example.net/db",
        ALLOWED_ORIGINS="https://saferoute-ai-cum.pages.dev",
    )
    valid_prod.validate_production_security()

    # 2. Security headers present on public & private endpoints; no-store on private routes
    health_res = client.get("/health", headers={"Origin": "https://saferoute-ai-cum.pages.dev"})
    assert health_res.status_code == 200
    assert health_res.headers.get("x-content-type-options") == "nosniff"
    assert health_res.headers.get("x-frame-options") == "DENY"
    assert health_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "geolocation=(self)" in health_res.headers.get("permissions-policy", "")
    assert health_res.headers.get("access-control-allow-origin") == "https://saferoute-ai-cum.pages.dev"

    # 3. Preview subdomain regex allowed; arbitrary third-party origin rejected by CORS
    preview_res = client.get("/health", headers={"Origin": "https://5e25e9ee.saferoute-ai-cum.pages.dev"})
    assert preview_res.headers.get("access-control-allow-origin") == "https://5e25e9ee.saferoute-ai-cum.pages.dev"

    bad_origin = client.get("/health", headers={"Origin": "https://untrusted.example.com"})
    assert bad_origin.headers.get("access-control-allow-origin") is None

    auth_me = client.get("/api/v1/auth/me")
    assert auth_me.status_code == 401
    assert auth_me.headers.get("cache-control") == "no-store"
