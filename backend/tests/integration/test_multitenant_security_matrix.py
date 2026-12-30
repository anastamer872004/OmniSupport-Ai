"""Multi-tenant isolation, JWT authentication, RBAC boundary, and security header tests."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.constants import UserRole
from app.core.security import AuthenticatedPrincipal, JWTTokenService
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.services.clinic_seed_service import ClinicSeedService


@pytest.fixture
async def strict_auth_client(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    """Boot app with ENFORCE_AUTH=True and two completely separate clinic tenants."""
    monkeypatch.setenv("SEED_OWNER_PASSWORD", "OwnerStrictPass99!")
    monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "ReceptStrictPass99!")
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "DoctorStrictPass99!")

    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with db_manager.create_session() as session:
        seeder = ClinicSeedService(session)
        await seeder.seed_dental_clinic("nile-dental")
        await seeder.seed_dental_clinic("rival-dental")

    settings = Settings(
        app_env="test",
        enforce_auth=True,
        jwt_secret="strict_test_jwt_secret_key_with_more_than_32_bytes!",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="",
        llm_provider="mock",
        max_upload_bytes=1024,
    )
    app = create_app(settings=settings, db_manager=db_manager, seed_on_startup=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await db_manager.close()


async def _login_token(client: AsyncClient, tenant_slug: str, email: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"tenant_slug": tenant_slug, "email": email, "password": password},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


@pytest.mark.security
@pytest.mark.asyncio
async def test_unauthenticated_requests_rejected_under_strict_auth(
    strict_auth_client: AsyncClient,
) -> None:
    """Every protected clinic, CRM, appointment, workflow, and audit endpoint requires JWT."""
    protected_gets = [
        "/api/v1/clinic/profile?tenant_slug=nile-dental",
        "/api/v1/clinic/services?tenant_slug=nile-dental",
        "/api/v1/customers?tenant_slug=nile-dental",
        "/api/v1/appointments?tenant_slug=nile-dental",
        "/api/v1/conversations?tenant_slug=nile-dental",
        "/api/v1/workflows?tenant_slug=nile-dental",
        "/api/v1/knowledge/documents?tenant_slug=nile-dental",
        "/api/v1/analytics/clinic-overview?tenant_slug=nile-dental",
        "/api/v1/auth/users?tenant_slug=nile-dental",
        "/api/v1/auth/audit-logs?tenant_slug=nile-dental",
    ]
    for path in protected_gets:
        resp = await strict_auth_client.get(path)
        assert resp.status_code == 401, f"Expected 401 for {path}, got {resp.status_code}"

    # Public liveness/availability probes remain accessible
    health = await strict_auth_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in health.headers
    assert "X-Correlation-ID" in health.headers


@pytest.mark.security
@pytest.mark.asyncio
async def test_cross_tenant_token_access_blocked_across_all_routers(
    strict_auth_client: AsyncClient,
) -> None:
    """A valid Owner JWT for nile-dental must receive 403 on every rival-dental route."""
    nile_token = await _login_token(
        strict_auth_client, "nile-dental", "owner@nilesmile.clinic", "OwnerStrictPass99!"
    )
    headers = {"Authorization": f"Bearer {nile_token}"}

    # Own tenant succeeds
    own = await strict_auth_client.get(
        "/api/v1/clinic/profile?tenant_slug=nile-dental", headers=headers
    )
    assert own.status_code == 200

    # Cross-tenant attempts across every sensitive API router are strictly rejected with 403
    rival_paths = [
        "/api/v1/clinic/profile?tenant_slug=rival-dental",
        "/api/v1/customers?tenant_slug=rival-dental",
        "/api/v1/appointments?tenant_slug=rival-dental",
        "/api/v1/conversations?tenant_slug=rival-dental",
        "/api/v1/workflows?tenant_slug=rival-dental",
        "/api/v1/knowledge/documents?tenant_slug=rival-dental",
        "/api/v1/analytics/clinic-overview?tenant_slug=rival-dental",
        "/api/v1/auth/users?tenant_slug=rival-dental",
        "/api/v1/auth/audit-logs?tenant_slug=rival-dental",
    ]
    for path in rival_paths:
        resp = await strict_auth_client.get(path, headers=headers)
        assert resp.status_code == 403, f"Cross-tenant leak on {path}: {resp.status_code}"
        assert resp.json()["error"] == "tenant_isolation_violation"

    # Cross-tenant write mutation also blocked
    write_resp = await strict_auth_client.post(
        "/api/v1/customers",
        headers=headers,
        json={"tenant_slug": "rival-dental", "display_name": "Injected Patient"},
    )
    assert write_resp.status_code == 403


@pytest.mark.security
@pytest.mark.asyncio
async def test_rbac_boundaries_for_receptionist_and_viewer_and_upload_cap(
    strict_auth_client: AsyncClient,
) -> None:
    """Verify RBAC blocks privilege escalation and upload endpoint rejects oversized payloads."""
    owner_token = await _login_token(
        strict_auth_client, "nile-dental", "owner@nilesmile.clinic", "OwnerStrictPass99!"
    )
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # Owner registers a viewer account
    reg = await strict_auth_client.post(
        "/api/v1/auth/register",
        headers=owner_headers,
        json={
            "tenant_slug": "nile-dental",
            "email": "auditor@nilesmile.clinic",
            "full_name": "Read Only Auditor",
            "password": "ViewerPass123!",
            "role": "viewer",
        },
    )
    assert reg.status_code == 201

    viewer_token = await _login_token(
        strict_auth_client, "nile-dental", "auditor@nilesmile.clinic", "ViewerPass123!"
    )
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

    # Viewer can read clinic, customers, analytics
    assert (
        await strict_auth_client.get(
            "/api/v1/clinic/profile?tenant_slug=nile-dental", headers=viewer_headers
        )
    ).status_code == 200
    cust_resp = await strict_auth_client.get(
        "/api/v1/customers?tenant_slug=nile-dental", headers=viewer_headers
    )
    assert cust_resp.status_code == 200
    assert cust_resp.headers.get("Cache-Control") == "no-store"

    # Viewer cannot mutate clinic profile, create customers, or read audit logs
    assert (
        await strict_auth_client.put(
            "/api/v1/clinic/profile?tenant_slug=nile-dental",
            headers=viewer_headers,
            json={"tagline": "Unauthorized edit"},
        )
    ).status_code == 403
    assert (
        await strict_auth_client.post(
            "/api/v1/customers",
            headers=viewer_headers,
            json={"tenant_slug": "nile-dental", "display_name": "Blocked"},
        )
    ).status_code == 403
    assert (
        await strict_auth_client.get(
            "/api/v1/auth/audit-logs?tenant_slug=nile-dental", headers=viewer_headers
        )
    ).status_code == 403

    # Receptionist can create customers, cannot edit clinic config or view audit logs
    rec_token = await _login_token(
        strict_auth_client, "nile-dental", "reception@nilesmile.clinic", "ReceptStrictPass99!"
    )
    rec_headers = {"Authorization": f"Bearer {rec_token}"}
    assert (
        await strict_auth_client.post(
            "/api/v1/customers",
            headers=rec_headers,
            json={"tenant_slug": "nile-dental", "display_name": "Valid Reception Patient"},
        )
    ).status_code == 201
    assert (
        await strict_auth_client.put(
            "/api/v1/clinic/profile?tenant_slug=nile-dental",
            headers=rec_headers,
            json={"tagline": "Blocked"},
        )
    ).status_code == 403

    # Oversized upload rejected with 413
    oversized = await strict_auth_client.post(
        "/api/v1/knowledge/upload-text?title=HugeDoc&tenant_slug=nile-dental",
        headers=owner_headers,
        content=b"A" * 2048,
    )
    assert oversized.status_code == 413

    # Tampered / wrong-secret JWT rejected with 401
    bad_jwt = JWTTokenService("wrong_secret_" + "x" * 32).create_token(
        AuthenticatedPrincipal(
            user_id=uuid4(),
            tenant_id=uuid4(),
            tenant_slug="nile-dental",
            email="attacker@evil.io",
            full_name="Attacker",
            role=UserRole.OWNER,
        )
    )
    tampered = await strict_auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_jwt}"}
    )
    assert tampered.status_code == 401

    # Missing tenant returns 404 when unauthenticated check isn't blocking availability
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    missing = await strict_auth_client.get(
        f"/api/v1/appointments/availability?date={tomorrow}&tenant_slug=nonexistent-clinic"
    )
    assert missing.status_code == 404
