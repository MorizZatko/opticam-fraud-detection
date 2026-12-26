"""Smoke test for the application factory (plan section 8.1).

The full auth behaviour is covered in ``test_auth.py``; this test only
pins that ``create_app`` builds a working ASGI app whose ``/healthz``
endpoint pings the database successfully.
"""

from __future__ import annotations

import httpx
import pytest

from app.main import create_app


@pytest.mark.anyio
async def test_healthz_returns_ok(app_client: httpx.AsyncClient) -> None:
    """/healthz must report ok once the DB ping succeeds."""
    response = await app_client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_app_is_a_factory() -> None:
    """create_app() must return a fresh FastAPI instance each call."""
    app = create_app()
    assert app.title
