"""Auth endpoint tests (plan section 8.2).

Exercised against the real app factory with a seeded test user in the
``opticam_test`` database.
"""

from __future__ import annotations

import httpx
import pytest


@pytest.mark.anyio
async def test_login_sets_cookie(
    app_client: httpx.AsyncClient, seeded_user
) -> None:
    """A correct login returns the user and sets the cookie (8.2)."""
    response = await app_client.post(
        "/api/auth/login",
        json={
            "username": seeded_user["username"],
            "password": seeded_user["password"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["username"] == "testworker"
    assert body["user"]["role"] == "WORKER"
    assert "opticam_token" in response.cookies


@pytest.mark.anyio
async def test_wrong_password_401(
    app_client: httpx.AsyncClient, seeded_user
) -> None:
    """A wrong password yields 401 with the German detail."""
    response = await app_client.post(
        "/api/auth/login",
        json={"username": seeded_user["username"], "password": "falsch"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Falsche Anmeldedaten"


@pytest.mark.anyio
async def test_me_requires_cookie_401(app_client: httpx.AsyncClient) -> None:
    """``/me`` without a cookie is 401."""
    response = await app_client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Nicht angemeldet"


@pytest.mark.anyio
async def test_me_returns_user_after_login(
    app_client: httpx.AsyncClient, seeded_user
) -> None:
    """After login the cookie authenticates ``/me``."""
    await app_client.post(
        "/api/auth/login",
        json={
            "username": seeded_user["username"],
            "password": seeded_user["password"],
        },
    )
    response = await app_client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["username"] == "testworker"


@pytest.mark.anyio
async def test_logout_clears_cookie(
    app_client: httpx.AsyncClient, seeded_user
) -> None:
    """Logout returns 204 and removes the cookie."""
    await app_client.post(
        "/api/auth/login",
        json={
            "username": seeded_user["username"],
            "password": seeded_user["password"],
        },
    )
    response = await app_client.post("/api/auth/logout")
    assert response.status_code == 204
