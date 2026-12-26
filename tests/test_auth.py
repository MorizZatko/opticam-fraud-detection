"""Auth unit tests for the pure helpers (plan section 8.1 / 8.2).

The HTTP endpoints are exercised in ``test_auth.py``'s app-level tests
added with the router; this module covers hashing, token round-trips
and the permission matrix.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app.auth import (
    PERMISSIONS,
    Role,
    create_access_token,
    decode_token,
    get_current_user,
    get_current_user_optional,
    has_permission,
    hash_password,
    require_roles,
    verify_password,
)
from app.config import settings
from app.db import get_session
from app.models import User


class _FakeUser:
    """Minimal stand-in for the ORM user in unit tests."""

    id = 7
    username = "worker7"
    role = "WORKER"


def test_password_hash_round_trip() -> None:
    """A hashed password verifies, a wrong one does not."""
    h = hash_password("geheim123")
    assert h != "geheim123"
    assert verify_password("geheim123", h) is True
    assert verify_password("falsch", h) is False


def test_create_and_decode_token_round_trip() -> None:
    """A freshly created token decodes back to the same claims."""
    token = create_access_token(_FakeUser())
    claims = decode_token(token)
    assert claims is not None
    assert claims.user_id == 7
    assert claims.username == "worker7"
    assert claims.role == "WORKER"


def test_decode_invalid_token_returns_none() -> None:
    """Garbage input must return None, not raise (8.1)."""
    assert decode_token("not-a-token") is None


def test_decode_expired_token_returns_none() -> None:
    """An expired token decodes to None."""
    payload = {
        "sub": "7",
        "username": "worker7",
        "role": "WORKER",
        "exp": datetime.now(timezone.utc) - timedelta(hours=1),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    assert decode_token(token) is None


def test_permission_matrix_keys_present() -> None:
    """The documented capabilities exist and map to role sets."""
    assert "read_own_time" in PERMISSIONS
    assert "review_time_flags" in PERMISSIONS
    assert "read_fraud" in PERMISSIONS
    assert "run_fraud_engine" in PERMISSIONS
    assert PERMISSIONS["review_time_flags"] == frozenset({"MANAGER", "AUDITOR"})
    assert "WORKER" not in PERMISSIONS["review_time_flags"]


@pytest.mark.parametrize(
    ("role", "capability", "expected"),
    [
        ("WORKER", "read_own_time", True),
        ("WORKER", "review_time_flags", False),
        ("WORKER", "read_fraud", False),
        ("AUDITOR", "review_time_flags", True),
        ("AUDITOR", "create_scrap", False),
        ("SALES", "create_order", True),
        ("QA", "create_qa", True),
        ("MANAGER", "run_fraud_engine", True),
    ],
)
def test_has_permission(role: Role, capability: str, expected: bool) -> None:
    """has_permission reflects the matrix in plan section 8.1."""
    assert has_permission(role, capability) is expected


def _make_user_row(email: str, role: str = "WORKER") -> User:
    """Build an unsaved ORM user for dependency tests."""
    return User(
        username=f"u_{role.lower()}",
        password_hash=hash_password("secret"),
        role=role,
        full_name=f"{role} User",
        email=email,
        is_active=True,
        employment_type="regular",
    )


@pytest.fixture()
async def secured_client(test_engine):
    """Tiny async ASGI client exposing routes guarded by the auth deps.

    Uses ``httpx.ASGITransport`` (not starlette's ``TestClient``) to
    avoid the httpx/httpx2 deprecation, consistent with ``app_client``.
    """

    def _override_get_session():
        from sqlalchemy.orm import sessionmaker as _sm

        session = _sm(bind=test_engine, future=True)()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()

    @app.get("/me")
    def me(user: User = Depends(get_current_user)) -> dict:
        return {"id": user.id, "role": user.role}

    @app.get("/maybe")
    def maybe(user: User | None = Depends(get_current_user_optional)) -> dict:
        return {"id": user.id if user else None}

    @app.get("/manager-only")
    def manager_only(
        user: User = Depends(require_roles("MANAGER", "AUDITOR"))
    ) -> dict:
        return {"ok": True}

    app.dependency_overrides[get_session] = _override_get_session

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield client


@pytest.mark.anyio
async def test_get_current_user_requires_token(secured_client) -> None:
    """No cookie/Bearer -> 401 with the German detail (8.1)."""
    response = await secured_client.get("/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Nicht angemeldet"


@pytest.mark.anyio
async def test_get_current_user_optional_returns_none(secured_client) -> None:
    """The optional dependency yields None instead of raising."""
    response = await secured_client.get("/maybe")
    assert response.status_code == 200
    assert response.json() == {"id": None}


@pytest.mark.anyio
async def test_get_current_user_with_valid_cookie(
    secured_client, db_session: Session
) -> None:
    """A valid cookie resolves to the DB user."""
    user = _make_user_row("cookie@example.com")
    db_session.add(user)
    db_session.commit()

    token = create_access_token(user)
    secured_client.cookies.set("opticam_token", token)
    response = await secured_client.get("/me")
    assert response.status_code == 200
    assert response.json() == {"id": user.id, "role": "WORKER"}


@pytest.mark.anyio
async def test_require_roles_forbids_wrong_role(
    secured_client, db_session: Session
) -> None:
    """A WORKER hitting a MANAGER route gets 403 (Review Focus #1)."""
    user = _make_user_row("worker_rbac@example.com", role="WORKER")
    db_session.add(user)
    db_session.commit()

    token = create_access_token(user)
    secured_client.cookies.set("opticam_token", token)
    response = await secured_client.get("/manager-only")
    assert response.status_code == 403
    assert response.json()["detail"] == "Zugriff verweigert"


@pytest.mark.anyio
async def test_require_roles_allows_manager(
    secured_client, db_session: Session
) -> None:
    """A MANAGER passes the same route."""
    user = _make_user_row("manager_rbac@example.com", role="MANAGER")
    db_session.add(user)
    db_session.commit()

    token = create_access_token(user)
    secured_client.cookies.set("opticam_token", token)
    response = await secured_client.get("/manager-only")
    assert response.status_code == 200
