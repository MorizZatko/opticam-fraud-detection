"""Database wiring for the OptiCam backend (plan section 8.1).

Exposes the SQLAlchemy engine/session factory for PostgreSQL and a
dependency that yields a Neo4j driver. Endpoints depend on
``get_session`` / ``get_neo4j`` so tests can override them against the
dedicated test database without touching the dev data.

The engine is created lazily on first use; ``app.main``'s lifespan
closes it on shutdown.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

#: SQLAlchemy engine bound to the configured PostgreSQL database.
engine: Engine = create_engine(settings.database_url, pool_pre_ping=True)

#: Session factory used by :func:`get_session`.
SessionLocal = sessionmaker(bind=engine, future=True, autoflush=False)


def get_session() -> Iterator[Session]:
    """Yield a database session and close it afterwards (FastAPI dep)."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_neo4j() -> Iterator[object]:
    """Yield a Neo4j driver (FastAPI dep), closing it afterwards."""
    from neo4j import GraphDatabase

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )
    try:
        yield driver
    finally:
        driver.close()
