"""Auth unit tests for the pure helpers (plan section 8.1 / 8.2).

The HTTP endpoints are exercised in ``test_auth.py``'s app-level tests
added with the router; this module covers hashing, token round-trips
and the permission matrix.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from app.auth import (
    PERMISSIONS,
    Role,
    create_access_token,
    decode_token,
    has_permission,
    hash_password,
    verify_password,
)

from app.config import settings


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
