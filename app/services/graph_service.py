"""Shared normalization helpers for the OptiCam graph layer.

Plan section 4 defines two pure functions that every consumer of the
graph data (the SQL detector, the Neo4j loader and KNIME) must use so
they all agree on the same values:

* :func:`normalize_address_key` - the canonical "shared identifier" for
 an address. Collapses unicode, whitespace, casing and the "ß"/"ss"
 distinction so that "Straße" and "Strasse" map to the same key.
* :func:`ts_to_local_minute_of_day` - the canonical "rush window" value,
 the minute of the local (Europe/Berlin) day for a timestamp.

Keeping these in one place is the explicit "single source of truth"
requirement of the plan (Review Focus #6 - "cross-tool drift").
"""

from __future__ import annotations

import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from neo4j import Driver

#: The authoritative timezone for all "local" calculations.
LOCAL_TZ = ZoneInfo("Europe/Berlin")

#: Unicode normalization form. NFKC folds compatibility characters
#: (full-width digits, ligatures, ...) into their canonical form.
_NFKC = "NFKC"


def normalize_address_key(address: str) -> str:
    """Return the shared, canonical key for an address string.

    Applies, in order:

    1. Unicode NFKC normalization (folds compatibility characters).
    2. An explicit `ß` -> `ss` substitution. NFKC does not map
       `ß` to `ss`; without this step "Straße" and "Strasse"
       would produce two different keys.
    3. `str.strip` and collapsing of all internal whitespace runs to
    a single space.
    4. `str.lower` for case-insensitive matching.

    The result is deterministic and must stay byte-for-byte identical
    to the equivalent expression in the SQL detector, the Cypher loader
    and KNIME.
    """
    normalized = unicodedata.normalize(_NFKC, address)
    normalized = normalized.replace("ß", "ss")
    normalized = " ".join(normalized.split())
    return normalized.lower()


def ts_to_local_minute_of_day(ts: datetime) -> int:
    """Return the minute of the local (Europe/Berlin) day for `ts`.

    The value is `hour * 60 + minute` of the timestamp in
    `Europe/Berlin`. Naive timestamps are interpreted as already
    being local wall-clock time; timezone-aware timestamps are
    converted to ``Europe/Berlin`` first. Missing tz information is
    therefore never silently shifted across the day boundary.
    """
    if ts.tzinfo is None:
        local = ts.replace(tzinfo=LOCAL_TZ)
    else:
        local = ts.astimezone(LOCAL_TZ)
    return local.hour * 60 + local.minute


#: Node labels and the property that uniquely identifies each node.
#: This is the graph-side contract from plan section 4: every node is
#: keyed either by its SQL primary key (``sql_id``) or, for the shared
#: identifier nodes, by a normalized ``key``. The loader and the tests
#: both read this mapping so they cannot drift apart.
NODE_KEY_PROPERTIES: dict[str, str] = {
    "Employee": "sql_id",
    "Customer": "sql_id",
    "Order": "sql_id",
    "Component": "sql_id",
    "QAProtocol": "sql_id",
    "RMAClaim": "sql_id",
    "Address": "key",
    "Phone": "key",
    "Domain": "key",
}


def ensure_constraints(driver: Driver) -> None:
    """Create a unique constraint for every node label (idempotent).

    Neo4j Community has no schema import, so without these constraints
    a repeated loader run would silently create duplicate nodes. The
    constraints encode the plan section 4 contract:

    * SQL-backed labels are unique on ``sql_id``.
    * Shared-identifier labels (``Address``, ``Phone``, ``Domain``) are
     unique on the normalized ``key``.

    `IF NOT EXISTS` makes the call safe on every seed run - a second
    invocation must not raise ``ConstraintAlreadyExists``.

    Labels cannot be bound as Cypher parameters, so they are injected
    into the statement from the fixed :data:`NODE_KEY_PROPERTIES`
    whitelist (no external input), while the property name is validated
    before use.
    """
    with driver.session() as session:
        for label, prop in NODE_KEY_PROPERTIES.items():
            if not prop.replace("_", "").isalnum():
                raise ValueError(f"unsafe key property: {prop!r}")
            session.run(
                f"CREATE CONSTRAINT {label}_key IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.{prop} IS UNIQUE"
            )
