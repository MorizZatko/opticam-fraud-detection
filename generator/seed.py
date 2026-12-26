"""CSV -> PostgreSQL / Neo4j loaders (plan section 5.4).

``seed_sql`` reads the CSVs produced by ``generator.core`` and inserts
them into PostgreSQL in foreign-key order. ``seed_graph`` (added in a
later step) does the equivalent for Neo4j.

Design notes:

* The insert order is derived from one central ``TABLE_ORDER`` list so
    parents always exist before their children.
* Column types are resolved from the SQLAlchemy models in
    ``app.models`` - the single source of truth - instead of being
    hard-coded here, so the loader cannot silently drift from the schema.
* A ``--replace`` run truncates every business table with
    ``RESTART IDENTITY CASCADE`` first, which is what makes re-seeding
    idempotent (Review Focus #3).
* Because the CSVs carry explicit primary keys, the sequences are
    advanced with ``setval`` after loading so later application inserts
    do not collide.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from app.services.graph_service import (
    ensure_constraints,
    normalize_address_key,
    ts_to_local_minute_of_day,
)

from app import models

#: Parents before children - the insert order for a fresh seed.
TABLE_ORDER: tuple[str, ...] = (
    "departments",
    "users",
    "projects",
    "customers",
    "orders",
    "components",
    "qa_protocols",
    "rma_claims",
    "scrap_logs",
    "time_logs",
)

#: ORM class per table name.
MODEL_BY_TABLE: dict[str, type] = {
    "departments": models.Department,
    "users": models.User,
    "projects": models.Project,
    "time_logs": models.TimeLog,
    "customers": models.Customer,
    "orders": models.Order,
    "components": models.Component,
    "qa_protocols": models.QAProtocol,
    "rma_claims": models.RMAClaim,
    "scrap_logs": models.ScrapLog,
}


def _truncate_all(engine: Engine) -> None:
    """Empty every business table, restarting identities (child-first)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE "
                + ", ".join(reversed(TABLE_ORDER))
                + " RESTART IDENTITY CASCADE"
            )
        )


def _advance_sequences(engine: Engine) -> None:
    """Move each table's identity sequence past the loaded max id.

    The CSVs carry explicit primary keys, so PostgreSQL's sequences are
    still at 1. Without this, the next application insert would reuse an
    id and hit a unique violation.
    """
    with engine.begin() as conn:
        for table in TABLE_ORDER:
            conn.execute(
                text(
                    f"SELECT setval("
                    f"pg_get_serial_sequence('{table}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table}), 1), true)"
                )
            )


def _coerce_value(raw: object, pytype: type) -> object:
    """Coerce a raw CSV string to the model column's Python type."""
    # pandas turns missing cells into NaN (a float); treat as NULL.
    # Also tolerate the literal strings "None"/"nan" so CSVs written by
    # older generator versions still load.
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None
    if isinstance(raw, str) and raw.strip() in ("", "None", "nan", "NaT"):
        return None

    if pytype is bool:
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("true", "1", "yes")
    if pytype is int:
        return int(float(raw))
    if pytype is Decimal:
        return Decimal(str(raw))
    if pytype is datetime:
        return pd.to_datetime(raw).to_pydatetime()
    if pytype is date:
        return pd.to_datetime(raw).date()
    return str(raw)


def _python_type_for(column) -> type:
    """Best-effort Python type of a SQLAlchemy ORM column."""
    try:
        return column.type.python_type
    except NotImplementedError:
        return str


def _read_table(csv_path: Path, model_cls: type) -> list[dict]:
    """Read one CSV into a list of row dicts with model-typed values."""
    frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    columns = {c.name: c for c in model_cls.__table__.columns}
    rows: list[dict] = []
    for record in frame.to_dict(orient="records"):
        row = {
            name: _coerce_value(record.get(name), _python_type_for(col))
            for name, col in columns.items()
        }
        rows.append(row)
    return rows


def seed_sql(
    engine: Engine, *, replace: bool = False, csv_dir: Path | str
) -> dict[str, int]:
    """Load the CSVs in ``csv_dir`` into PostgreSQL.

    ``engine`` is passed in (dependency injection) so the caller - the
    CLI or a test - controls the connection. This also avoids the
    ``str(engine.url)`` password-masking pitfall.

    Returns a mapping ``table -> inserted row count``. With ``replace``
    the business tables are truncated first, making repeated seeding
    idempotent.
    """
    csv_dir = Path(csv_dir)
    counts: dict[str, int] = {}
    if replace:
        _truncate_all(engine)

    with engine.begin() as conn:
        for table in TABLE_ORDER:
            csv_path = csv_dir / f"{table}.csv"
            if not csv_path.exists():
                counts[table] = 0
                continue
            rows = _read_table(csv_path, MODEL_BY_TABLE[table])
            if rows:
                conn.execute(MODEL_BY_TABLE[table].__table__.insert(), rows)
            counts[table] = len(rows)

    _advance_sequences(engine)
    return counts


#: Batch size for UNWIND inserts (plan section 4).
GRAPH_BATCH = 500


def _read_csv_rows(csv_dir: Path, table: str) -> list[dict[str, str]]:
    """Read a CSV table as raw string rows (no typing)."""
    csv_path = csv_dir / f"{table}.csv"
    if not csv_path.exists():
        return []
    frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    return frame.to_dict(orient="records")


def _to_int(value: object) -> int | None:
    """Parse an integer property, tolerating empty/None."""
    if value is None or str(value).strip() == "":
        return None
    return int(float(value))


def _to_float_or_none(value: object) -> float | None:
    """Parse a float property, tolerating empty/None."""
    if value is None or str(value).strip() == "":
        return None
    return float(value)


def _to_str_or_none(value: object) -> str | None:
    """Return the string or None for empty cells."""
    if value is None or str(value).strip() == "":
        return None
    return str(value)


def _in_batches(rows: list, size: int = GRAPH_BATCH):
    """Yield the list in fixed-size chunks (plan section 4: batches of 500)."""
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


def _wipe_graph(driver) -> None:
    """Delete every node and relationship (plan section 4)."""
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")


def _load_nodes(driver, csv_dir: Path) -> None:
    """Create every node label from the CSVs (MERGE = idempotent)."""

    def run_batched(query: str, rows: list[dict]) -> None:
        with driver.session() as session:
            for chunk in _in_batches(rows):
                session.run(query, rows=chunk)

    # Employee <- users
    employees = [
        {
            "sql_id": _to_int(r["id"]),
            "username": r["username"],
            "full_name": r["full_name"],
            "role": r["role"],
            "department": _to_str_or_none(r.get("department_id")),
        }
        for r in _read_csv_rows(csv_dir, "users")
    ]
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:Employee {sql_id: row.sql_id}) "
        "SET n.username = row.username, n.full_name = row.full_name, "
        "    n.role = row.role, n.department = row.department",
        employees,
    )

    # Customer <- customers
    customers = [
        {
            "sql_id": _to_int(r["id"]),
            "company_name": r["company_name"],
            "tax_id": r["tax_id"],
            "domain": _to_str_or_none(r.get("domain")),
            "phone": _to_str_or_none(r.get("phone")),
            "contact_email": _to_str_or_none(r.get("contact_email")),
            "address_key": normalize_address_key(r["address"]),
            "phone_key": _to_str_or_none(r.get("phone")),
            "domain_key": _to_str_or_none(r.get("domain")),
        }
        for r in _read_csv_rows(csv_dir, "customers")
    ]
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:Customer {sql_id: row.sql_id}) "
        "SET n.company_name = row.company_name, n.tax_id = row.tax_id, "
        "    n.domain = row.domain, n.phone = row.phone, "
        "    n.contact_email = row.contact_email",
        customers,
    )

    # Address / Phone / Domain (shared identifier nodes)
    addresses = [{"key": c["address_key"]} for c in customers if c["address_key"]]
    run_batched("UNWIND $rows AS row MERGE (n:Address {key: row.key})", addresses)
    phones = [{"key": c["phone_key"]} for c in customers if c["phone_key"]]
    run_batched("UNWIND $rows AS row MERGE (n:Phone {key: row.key})", phones)
    domains = [{"key": c["domain_key"]} for c in customers if c["domain_key"]]
    run_batched("UNWIND $rows AS row MERGE (n:Domain {key: row.key})", domains)

    # Order <- orders
    orders = [
        {
            "sql_id": _to_int(r["id"]),
            "order_no": r["order_no"],
            "total_amount": _to_float_or_none(r.get("total_amount")),
            "discount_pct": _to_float_or_none(r.get("discount_pct")),
            "order_date": r.get("order_date"),
            "employee_id": _to_int(r.get("employee_id")),
            "customer_id": _to_int(r.get("customer_id")),
        }
        for r in _read_csv_rows(csv_dir, "orders")
    ]
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:Order {sql_id: row.sql_id}) "
        "SET n.order_no = row.order_no, n.total_amount = row.total_amount, "
        "    n.discount_pct = row.discount_pct, n.order_date = row.order_date, "
        "    n.employee_id = row.employee_id, n.customer_id = row.customer_id",
        orders,
    )

    # Component <- components
    components = [
        {
            "sql_id": _to_int(r["id"]),
            "serial_number": r["serial_number"],
            "type": r["type"],
            "unit_cost": _to_float_or_none(r.get("unit_cost")),
            "status": r["status"],
            "order_id": _to_int(r.get("order_id")),
        }
        for r in _read_csv_rows(csv_dir, "components")
    ]
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:Component {sql_id: row.sql_id}) "
        "SET n.serial_number = row.serial_number, n.type = row.type, "
        "    n.unit_cost = row.unit_cost, n.status = row.status, "
        "    n.order_id = row.order_id",
        components,
    )

    # QAProtocol <- qa_protocols (with minute_of_day from the shared helper)
    qa_rows = []
    for r in _read_csv_rows(csv_dir, "qa_protocols"):
        ts_raw = _to_str_or_none(r.get("timestamp"))
        minute_of_day = None
        if ts_raw is not None:
            parsed = pd.to_datetime(ts_raw).to_pydatetime()
            minute_of_day = ts_to_local_minute_of_day(parsed)
        qa_rows.append(
            {
                "sql_id": _to_int(r["id"]),
                "component_id": _to_int(r.get("component_id")),
                "inspector_id": _to_int(r.get("inspector_id")),
                "duration_sec": _to_int(r.get("test_duration_sec")),
                "pass_fail": r["pass_fail"],
                "ts": ts_raw,
                "minute_of_day": minute_of_day,
            }
        )
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:QAProtocol {sql_id: row.sql_id}) "
        "SET n.component_id = row.component_id, "
        "    n.inspector_id = row.inspector_id, "
        "    n.duration_sec = row.duration_sec, n.pass_fail = row.pass_fail, "
        "    n.ts = row.ts, n.minute_of_day = row.minute_of_day",
        qa_rows,
    )

    # RMAClaim <- rma_claims
    claims = [
        {
            "sql_id": _to_int(r["id"]),
            "order_id": _to_int(r.get("order_id")),
            "component_id": _to_int(r.get("component_id")),
            "claim_date": r.get("claim_date"),
            "defect_reason": r.get("defect_reason"),
        }
        for r in _read_csv_rows(csv_dir, "rma_claims")
    ]
    run_batched(
        "UNWIND $rows AS row "
        "MERGE (n:RMAClaim {sql_id: row.sql_id}) "
        "SET n.order_id = row.order_id, n.component_id = row.component_id, "
        "    n.claim_date = row.claim_date, n.defect_reason = row.defect_reason",
        claims,
    )


def _load_relationships(driver, csv_dir: Path) -> None:
    """Create the relationships named in plan section 4."""

    def run(query: str, rows: list[dict]) -> None:
        with driver.session() as session:
            for chunk in _in_batches(rows):
                session.run(query, rows=chunk)

    # Employee -[:HANDLED]-> Order
    orders = _read_csv_rows(csv_dir, "orders")
    handled = [
        {"emp": _to_int(o["employee_id"]), "order": _to_int(o["id"])}
        for o in orders
        if _to_int(o.get("employee_id")) is not None
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (e:Employee {sql_id: row.emp}) "
        "MATCH (o:Order {sql_id: row.order}) "
        "MERGE (e)-[:HANDLED]->(o)",
        handled,
    )

    # Order -[:PLACED_BY]-> Customer
    placed = [
        {"order": _to_int(o["id"]), "cust": _to_int(o["customer_id"])}
        for o in orders
        if _to_int(o.get("customer_id")) is not None
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (o:Order {sql_id: row.order}) "
        "MATCH (c:Customer {sql_id: row.cust}) "
        "MERGE (o)-[:PLACED_BY]->(c)",
        placed,
    )

    # Customer -[:LOCATED_AT]-> Address / HAS_PHONE / USES_DOMAIN
    customers = _read_csv_rows(csv_dir, "customers")
    located = [
        {
            "cust": _to_int(c["id"]),
            "addr": normalize_address_key(c["address"]),
        }
        for c in customers
        if normalize_address_key(c["address"])
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (c:Customer {sql_id: row.cust}) "
        "MATCH (a:Address {key: row.addr}) "
        "MERGE (c)-[:LOCATED_AT]->(a)",
        located,
    )
    has_phone = [
        {"cust": _to_int(c["id"]), "phone": _to_str_or_none(c.get("phone"))}
        for c in customers
        if _to_str_or_none(c.get("phone"))
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (c:Customer {sql_id: row.cust}) "
        "MATCH (p:Phone {key: row.phone}) "
        "MERGE (c)-[:HAS_PHONE]->(p)",
        has_phone,
    )
    uses_domain = [
        {"cust": _to_int(c["id"]), "domain": _to_str_or_none(c.get("domain"))}
        for c in customers
        if _to_str_or_none(c.get("domain"))
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (c:Customer {sql_id: row.cust}) "
        "MATCH (d:Domain {key: row.domain}) "
        "MERGE (c)-[:USES_DOMAIN]->(d)",
        uses_domain,
    )

    # Component -[:PART_OF]-> Order
    components = _read_csv_rows(csv_dir, "components")
    part_of = [
        {"comp": _to_int(c["id"]), "order": _to_int(c.get("order_id"))}
        for c in components
        if _to_int(c.get("order_id")) is not None
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (c:Component {sql_id: row.comp}) "
        "MATCH (o:Order {sql_id: row.order}) "
        "MERGE (c)-[:PART_OF]->(o)",
        part_of,
    )

    # QAProtocol -[:INSPECTED_AT]-> Component
    qa_protocols = _read_csv_rows(csv_dir, "qa_protocols")
    inspected = [
        {"qa": _to_int(q["id"]), "comp": _to_int(q.get("component_id"))}
        for q in qa_protocols
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (q:QAProtocol {sql_id: row.qa}) "
        "MATCH (c:Component {sql_id: row.comp}) "
        "MERGE (q)-[:INSPECTED_AT]->(c)",
        inspected,
    )

    # Component -[:RETURNED_IN]-> RMAClaim and Order -[:HAS_CLAIM]-> RMAClaim
    claims = _read_csv_rows(csv_dir, "rma_claims")
    returned = [
        {"comp": _to_int(r["component_id"]), "claim": _to_int(r["id"])} for r in claims
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (c:Component {sql_id: row.comp}) "
        "MATCH (r:RMAClaim {sql_id: row.claim}) "
        "MERGE (c)-[:RETURNED_IN]->(r)",
        returned,
    )
    has_claim = [
        {"order": _to_int(r["order_id"]), "claim": _to_int(r["id"])}
        for r in claims
        if _to_int(r.get("order_id")) is not None
    ]
    run(
        "UNWIND $rows AS row "
        "MATCH (o:Order {sql_id: row.order}) "
        "MATCH (r:RMAClaim {sql_id: row.claim}) "
        "MERGE (o)-[:HAS_CLAIM]->(r)",
        has_claim,
    )


def seed_graph(driver, *, csv_dir: Path | str) -> dict[str, int]:
    """Load the CSVs in ``csv_dir`` into Neo4j (plan section 4).

    Wipes the graph, ensures the unique constraints, then bulk-inserts
    nodes and relationships via ``UNWIND`` batches of 500. Returns a
    mapping ``label -> node count`` for convenience.
    """
    csv_dir = Path(csv_dir)
    _wipe_graph(driver)
    ensure_constraints(driver)
    _load_nodes(driver, csv_dir)
    _load_relationships(driver, csv_dir)

    labels = (
        "Employee",
        "Customer",
        "Order",
        "Component",
        "QAProtocol",
        "RMAClaim",
        "Address",
        "Phone",
        "Domain",
    )
    counts: dict[str, int] = {}
    with driver.session() as session:
        for label in labels:
            counts[label] = session.run(
                f"MATCH (n:{label}) RETURN count(n) AS c"
            ).single()["c"]
    return counts
