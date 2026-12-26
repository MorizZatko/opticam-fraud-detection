"""Tests for the shared normalization helpers (plan section 4).

These two pure functions are the *single source of truth* for the
"shared identifier" (address key) and the "rush window" (minute of
day). The SQL detector, the Neo4j loader and KNIME must all compute
the same value, so the exact semantics are pinned here (Review Focus
#6 - "cross-tool drift").
"""

import pytest
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.graph_service import (
    normalize_address_key,
    ts_to_local_minute_of_day,
    NODE_KEY_PROPERTIES,
    ensure_constraints,
)


def test_normalize_address_key_and_local_minute() -> None:
    # Whitespace, casing and "ß" vs "ss" must collapse to the same key.
    assert normalize_address_key("  Hauptstrasse 5 ") == "hauptstrasse 5"
    assert normalize_address_key("Hauptstraße 5") == "hauptstrasse 5"

    # A local 16:45 in Europe/Berlin -> 16 * 60 + 45.
    ts = datetime(2025, 1, 15, 16, 45, tzinfo=ZoneInfo("Europe/Berlin"))
    assert ts_to_local_minute_of_day(ts) == 1005


def test_ensure_constraints_is_idempotent(neo4j_driver) -> None:
    """Every node label must get a unique constraint; a second call is safe.

    Neo4j Community has no schema import, so the loader relies on this
    function to be called on every run without raising
    "ConstraintAlreadyExists" (plan section 4 contract).
    """
    ensure_constraints(neo4j_driver)
    ensure_constraints(neo4j_driver)  # idempotent: must not raise

    with neo4j_driver.session() as session:
        rows = session.run(
            "SHOW CONSTRAINTS YIELD name, labelsOrTypes, properties"
        ).data()

    actual = {(tuple(row["labelsOrTypes"]), tuple(row["properties"])) for row in rows}
    expected = {((label,), (prop,)) for label, prop in NODE_KEY_PROPERTIES.items()}
    assert expected <= actual
