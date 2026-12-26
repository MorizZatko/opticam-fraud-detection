"""Authentication endpoints (plan section 8.2).

Login sets an HttpOnly cookie holding the JWT; logout clears it; ``/me``
returns the current user. All error details are German (plan 8.2). The
endpoints depend on the shared ``get_current_user`` so the notion of
"who is logged in" is defined once (Review Focus #6).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    TOKEN_COOKIE,
    User,
    create_access_token,
    get_current_user,
    verify_password,
)
from app.db import get_session

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Login payload."""

    username: str
    password: str


class UserOut(BaseModel):
    """Public user representation returned to the client."""

    id: int
    username: str
    full_name: str
    role: str


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    session: Session = Depends(get_session),
) -> dict:
    """Authenticate a user and set the HttpOnly JWT cookie."""
    user = session.execute(
        select(User).where(User.username == payload.username)
    ).scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Falsche Anmeldedaten",
        )

    token = create_access_token(user)
    response.set_cookie(
        key=TOKEN_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
    )
    return {
        "user": UserOut(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=user.role,
        ).model_dump()
    }


@router.post("/logout")
def logout() -> Response:
    """Clear the auth cookie (204 No Content)."""
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(TOKEN_COOKIE)
    return response


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> UserOut:
    """Return the currently authenticated user."""
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
    )
