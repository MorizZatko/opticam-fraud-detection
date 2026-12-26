"""Authentication and authorization helpers (plan section 8.1).

Pure, framework-free functions for password hashing, JWT handling and
the RBAC permission matrix, plus the FastAPI dependencies that resolve
the current user and enforce roles. Keeping these in one module means
the API routers, the page router and the tests all share exactly one
notion of "who is the current user" and "what may this role do"
(Review Focus #1 and #6).

The permission matrix is a module constant so it can be asserted in
tests without spinning up the app.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException, Request, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.models import User

#: The five application roles (plan section 3 / 8.1).
Role = Literal["WORKER", "SALES", "QA", "MANAGER", "AUDITOR"]

#: bcrypt hashing context; the pinned scheme keeps hashes stable.
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

#: Cookie name holding the JWT (plan section 8.1).
TOKEN_COOKIE = "opticam_token"


@dataclass(frozen=True)
class TokenClaims:
    """Decoded JWT claims for the current user."""

    user_id: int
    username: str
    role: Role


#: Capability -> roles allowed to perform it (plan section 8.1 matrix).
PERMISSIONS: dict[str, frozenset[str]] = {
    "read_own_time": frozenset(
        {"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}
    ),
    "review_time_flags": frozenset({"MANAGER", "AUDITOR"}),
    "read_orders": frozenset(
        {"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}
    ),
    "create_order": frozenset({"SALES", "MANAGER"}),
    "create_qa": frozenset({"QA", "MANAGER"}),
    "create_scrap": frozenset({"QA", "MANAGER"}),
    "read_fraud": frozenset({"MANAGER", "AUDITOR"}),
    "run_fraud_engine": frozenset({"MANAGER", "AUDITOR"}),
    "read_kpis": frozenset(
        {"WORKER", "SALES", "QA", "MANAGER", "AUDITOR"}
    ),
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
    expire = datetime.now(timezone.utc) + timedelta(
        hours=settings.jwt_expire_hours
    )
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
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"]
        )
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


def _extract_token(request: Request) -> str | None:
    """Read the JWT from the cookie or the Authorization header."""
    token = request.cookies.get(TOKEN_COOKIE)
    if token:
        return token
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def _load_user_from_token(
    request: Request, session: Session
) -> User | None:
    """Resolve the ORM user from the request token, or None."""
    token = _extract_token(request)
    if not token:
        return None
    claims = decode_token(token)
    if claims is None:
        return None
    user = session.get(User, claims.user_id)
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(
    request: Request,
    session: Session = Depends(get_session),
) -> User:
    """FastAPI dependency: the authenticated, active user or 401."""
    user = _load_user_from_token(request, session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nicht angemeldet",
        )
    return user


def get_current_user_optional(
    request: Request,
    session: Session = Depends(get_session),
) -> User | None:
    """FastAPI dependency: the user if authenticated, else None."""
    return _load_user_from_token(request, session)


def require_roles(*roles: str):
    """Dependency factory: allow only the given roles, else 403."""

    def _checker(user: User = Depends(get_current_user)) -> User:
        if getattr(user, "role", None) not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Zugriff verweigert",
            )
        return user

    return _checker
