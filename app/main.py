"""FastAPI application factory (plan section 8.1).

``create_app`` wires the routers and a ``/healthz`` endpoint that pings
PostgreSQL. Routers are registered here; the auth and pages routers are
added in later steps.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import engine, get_session
from app.routers import api_auth


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown hook (plan section 8.1: dispose the engine)."""
    yield
    engine.dispose()


def create_app() -> FastAPI:
    """Build and return a configured FastAPI application."""
    app = FastAPI(title="OptiCam", lifespan=lifespan)
    app.include_router(api_auth.router)

    @app.get("/healthz")
    def healthz(session: Session = Depends(get_session)) -> dict:
        """Ping the database and report status."""
        session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


#: Module-level ASGI app for ``uvicorn app.main:app``.
app = create_app()
