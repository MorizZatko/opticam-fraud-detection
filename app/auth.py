"""Authentication and authorization helpers (plan section 8.1).

Pure, framework-free functions for password hashing, JWT handling and
the RBAC permission matrix. Keeping these in one module means the API
routers, the page router and the tests all share exactly one notion of
"who is the current user" and "what may this role do" (Review Focus #1
and #6).

The permission matrix is a module constant so it can be asserted in
tests without spinning up the app.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from passlib.context import CryptContext

from app.config import settings

#: The five application roles (plan section 3 / 8.1).
Role = Literal["WORKER", "SALES", "QA", "MANAGER", "AUDITOR"]

#: bcrypt hashing context; the pinned scheme keeps hashes stable.
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


@dataclass(frozen=True)
class TokenClaims:
    """Decoded JWT claims for the current user."""

    user_id: int
    username: str
    role: Role


#: Capability -> roles allowed to perform it (plan section 8.1 matrix).
PERMISSIONS: dict[str, frozenset[str]] = {
    "read_own_time": frozenset({"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}),
    "review_time_flags": frozenset({"MANAGER", "AUDITOR"}),
    "read_orders": frozenset({"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}),
    "create_order": frozenset({"SALES", "MANAGER"}),
    "create_qa": frozenset({"QA", "MANAGER"}),
    "create_scrap": frozenset({"QA", "MANAGER"}),
    "read_fraud": frozenset({"MANAGER", "AUDITOR"}),
    "run_fraud_engine": frozenset({"MANAGER", "AUDITOR"}),
    "read_kpis": frozenset({"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}),
    "read_timeseries": frozenset({"MANAGER", "AUDITOR"}),
}


def hash_password(password: str) -> str:
    """Return a bcrypt hash of ``password``."""
    return _pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Return True if ``password`` matches ``password_hash``."""
    try:
        return _pwd_context.verify(password, password_hash)
    except ValueError:
        return False


def create_access_token(user) -> str:
    """Create a signed JWT for ``user`` (claims sub/username/role/exp)."""
    expire = datetime.now(timezone.utc) + timedelta(hours=settings.jwt_expire_hours)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> TokenClaims | None:
    """Decode and validate ``token``; return None when invalid/expired."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None

    try:
        return TokenClaims(
            user_id=int(payload["sub"]),
            username=payload["username"],
            role=payload["role"],
        )
    except (KeyError, TypeError, ValueError):
        return None


def has_permission(role: str, capability: str) -> bool:
    """Return True if ``role`` is allowed to perform ``capability``."""
    return role in PERMISSIONS.get(capability, frozenset())
