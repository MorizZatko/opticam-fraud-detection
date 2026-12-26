"""Shared pytest fixtures for the OptiCam test suite.

Test database strategy (plan section 12/13)
------------------------------------------
The suite runs against the dedicated ``opticam_test`` database, whose URL
comes from ``TEST_DATABASE_URL`` in ``.env`` (falling back to
``Settings.test_database_url``). This keeps the dev database ``opticam``
untouched and avoids the WSL/Windows env-var pitfall: the URL is read
from the ``.env`` file through ``app.config.Settings`` rather than relying
on a shell-exported ``DATABASE_URL`` that does not cross the
WSL-to-Windows boundary.

Lifecycle:

* ``_migrated_test_db`` (session scope) runs ``alembic upgrade head``
  against the test database exactly once per test session, so the schema
  always matches ``app/models.py``.
* ``test_engine`` (session scope) is a SQLAlchemy engine bound to the
  test database.
* ``db_session`` (function scope) yields a session inside a transaction
  and rolls the transaction back afterwards, so each test starts from a
  clean, empty schema without re-running migrations.

Neo4j-backed tests are expected to be marked ``@pytest.mark.integration``
and skipped when the containers are down.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import Settings, settings

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _test_database_url() -> str:
    """Resolve the test database URL from ``.env`` / settings."""
    return Settings().test_database_url


@pytest.fixture(scope="session")
def _migrated_test_db() -> None:
    """Bring the test database schema to ``head`` once per session."""
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", _test_database_url())
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def test_engine(_migrated_test_db: None) -> Engine:
    """Session-scoped engine bound to the migrated test database."""
    engine = create_engine(_test_database_url(), pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_engine: Engine) -> Session:
    """Function-scoped session rolled back after each test.

    All business tables are declared in FK-dependency order so TRUNCATE
    can cascade cleanly. Using ``RESTART IDENTITY CASCADE`` resets
    sequences, keeping IDs deterministic across tests.
    """
    session_factory = sessionmaker(bind=test_engine, future=True)
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        _truncate_all(session)
        session.close()


_TRUNCATE_TABLES = (
    "scrap_logs",
    "qa_protocols",
    "rma_claims",
    "time_logs",
    "components",
    "orders",
    "customers",
    "projects",
    "users",
    "departments",
)


def _truncate_all(session: Session) -> None:
    """Empty every business table so the next test starts clean."""
    session.rollback()
    session.execute(
        text(
            "TRUNCATE TABLE "
            + ", ".join(_TRUNCATE_TABLES)
            + " RESTART IDENTITY CASCADE"
        )
    )
    session.commit()


@pytest.fixture(scope="session")
def neo4j_driver():
    """Session-scoped Neo4j driver, skipped when the container is down.

    Integration tests need the ``neo4j`` service from docker-compose.
    If Bolt is unreachable the fixture skips the test with a clear
    reason instead of erroring, so the fast unit suite stays green on
    machines without Docker (plan section 12).
    """
    try:
        from neo4j import GraphDatabase
        from neo4j.exceptions import Neo4jError, ServiceUnavailable
    except ImportError as exc:  # pragma: no cover - dependency guard
        pytest.skip(f"neo4j driver not installed: {exc}")

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )
    try:
        driver.verify_connectivity()
    except (ServiceUnavailable, Neo4jError) as exc:
        driver.close()
        pytest.skip(f"Neo4j not reachable at {settings.neo4j_uri}: {exc}")
    yield driver
    driver.close()