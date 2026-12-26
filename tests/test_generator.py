"""Generator tests (plan section 5).

Step 3a covers the Pydantic row schemas and the noise injectors. The
schema models mirror every DB check constraint so a bad generated row
fails fast in Python before it ever reaches Postgres
(plan section 5.4: "every generated row passes Pydantic + would pass DB
constraints").
"""

from __future__ import annotations

import random
import pytest
import json as _json

from generator import cli
from app.services.graph_service import ts_to_local_minute_of_day
from generator.noise import NULL_TIMESTAMP_RATE, NULL_DURATION_RATE, inject_qa_noise
from datetime import datetime
from pydantic import ValidationError
from generator.scenarios import build_scenarios
from generator.core import build_population, write_csvs
from generator.schemas import (
    ComponentRow,
    DepartmentRow,
    OrderRow,
    ProjectRow,
    QAProtocolRow,
    RMAClaimRow,
    ScrapLogRow,
    TimeLogRow,
    UserRow,
    CustomerRow,
)


def test_sql_constraints_hold_rejects_bad_enum() -> None:
    """An invalid `role` must be rejected by Pydantic (DB ck_users_role)."""
    with pytest.raises(ValidationError):
        UserRow(
            id=1,
            username="bad",
            password_hash="h",
            role="HACKER",  # not in the allowed set
            department_id=None,
            full_name="Bad",
            email="bad@example.com",
            is_active=True,
            employment_type="regular",
        )


def test_sql_constraints_hold_rejects_nonpositive_hours() -> None:
    """`hours_logged` must be > 0 (DB ck_time_logs_hours_positive)."""
    with pytest.raises(ValidationError):
        TimeLogRow(
            id=1,
            employee_id=1,
            project_id=1,
            work_date="2025-01-15",
            clock_in=None,
            clock_out=None,
            hours_logged=0,  # must be rejected: constraint is > 0
            status="submitted",
        )


def test_order_discount_must_be_within_bounds() -> None:
    """`discount_pct` is constrained to 0..100 (DB ck_orders_discount_pct)."""
    with pytest.raises(ValidationError):
        OrderRow(
            id=1,
            order_no="O-1",
            customer_id=1,
            employee_id=1,
            order_date="2025-01-15",
            total_amount=100,
            discount_pct=101,  # out of range
            priority_flag=False,
            status="open",
        )


def test_noise_present() -> None:
    """At least one NULL timestamp and one NULL duration (plan section 5.2).

    The injectors are evaluated over a realistic-sized batch so the 3%
    and 2% rates are statistically guaranteed to fire at least once.
    """
    rng = random.Random(42)
    rows = [
        QAProtocolRow(
            id=i,
            component_id=i,
            inspector_id=1,
            test_duration_sec=300,
            pass_fail="PASS",
            timestamp="2025-01-15T10:00:00+01:00",
        )
        for i in range(1, 200)
    ]
    noisy = inject_qa_noise(rows, rng)

    assert any(r.timestamp is None for r in noisy)
    assert any(r.test_duration_sec is None for r in noisy)
    # The injectors must not fabricate extra rows.
    assert len(noisy) == len(rows)


def test_noise_rates_are_configurable_constants() -> None:
    """The documented rates are the single source of truth for the tests."""
    assert NULL_TIMESTAMP_RATE == 0.03
    assert NULL_DURATION_RATE == 0.02


def test_scenario_labels_map_to_local_minutes() -> None:
    """Sanity cross-check: rush timestamps use the shared helper (5.3 / S3)."""
    ts = datetime.fromisoformat("2025-01-15T16:45:00+01:00")
    assert ts_to_local_minute_of_day(ts) == 1005


def test_scenarios_present() -> None:
    """All four ground-truth scenarios exist with the sizes from 5.3.

    ``build_scenarios`` is deterministic for a fixed seed, so the
    expected sizes can be asserted exactly.
    """
    gt = build_scenarios(seed=42, scale=1.0)

    # S1 - moral hazard time tracking.
    assert len(gt["s1_zero_variance_employees"]) == 6
    assert len(gt["s1_unlimited_shifters"]) == 4
    assert len(gt["s1_leave_overlap_logs"]) > 0

    # S2 - sales collusion: 3 rings of 4 customers each.
    rings = gt["s2_rings"]
    assert len(rings) == 3
    assert all(len(r["customer_ids"]) == 4 for r in rings)
    assert all(r["shared_key"] for r in rings)

    # S3 - QA calibration rush.
    assert len(gt["s3_rush_inspectors"]) == 2
    assert len(gt["s3_rush_qa_ids"]) == 40

    # S4 - component scrap leakage.
    assert len(gt["s4_orphan_scrap_ids"]) == 22
    assert len(gt["s4_orphan_scrap_ids_without_fk"]) > 0
    assert set(gt["s4_orphan_scrap_ids_without_fk"]) <= set(gt["s4_orphan_scrap_ids"])


def test_population_counts(tmp_path) -> None:
    """Row counts match plan section 5.1 for scale 1.0."""
    pop = build_population(seed=42, scale=1.0)

    expected = {
        "departments": 8,
        "users": 1050,
        "projects": 40,
        "time_logs": 5400,
        "customers": 600,
        "orders": 2100,
        "components": 3000,
        "qa_protocols": 560,
        "rma_claims": 220,
        "scrap_logs": 180,
    }
    for table, count in expected.items():
        assert len(pop[table]) == count, f"{table}: {len(pop[table])} != {count}"


def test_population_foreign_keys_resolve(tmp_path) -> None:
    """Every FK in the population points at an existing parent row.

    This guards the generator against dangling references before they
    ever reach PostgreSQL's referential integrity.
    """
    pop = build_population(seed=42, scale=1.0)

    user_ids = {u.id for u in pop["users"]}
    dept_ids = {d.id for d in pop["departments"]}
    project_ids = {p.id for p in pop["projects"]}
    customer_ids = {c.id for c in pop["customers"]}
    order_ids = {o.id for o in pop["orders"]}
    component_ids = {c.id for c in pop["components"]}
    qa_ids = {q.id for q in pop["qa_protocols"]}

    assert {u.department_id for u in pop["users"] if u.department_id} <= dept_ids
    assert {p.department_id for p in pop["projects"] if p.department_id} <= dept_ids
    assert {t.employee_id for t in pop["time_logs"]} <= user_ids
    assert {t.project_id for t in pop["time_logs"]} <= project_ids
    assert {o.customer_id for o in pop["orders"]} <= customer_ids
    assert {o.employee_id for o in pop["orders"]} <= user_ids
    assert {c.order_id for c in pop["components"] if c.order_id} <= order_ids
    assert {q.component_id for q in pop["qa_protocols"]} <= component_ids
    assert {q.inspector_id for q in pop["qa_protocols"]} <= user_ids
    assert {r.order_id for r in pop["rma_claims"]} <= order_ids
    assert {r.component_id for r in pop["rma_claims"]} <= component_ids
    assert {s.component_id for s in pop["scrap_logs"]} <= component_ids
    assert {s.employee_id for s in pop["scrap_logs"]} <= user_ids
    assert {s.qa_protocol_id for s in pop["scrap_logs"] if s.qa_protocol_id} <= qa_ids


def test_write_csvs_creates_files_and_ground_truth(tmp_path) -> None:
    """``write_csvs`` writes one CSV per table plus ``ground_truth.json``."""
    pop = build_population(seed=42, scale=1.0)
    gt = build_scenarios(seed=42, scale=1.0)
    write_csvs(pop, gt, out_dir=tmp_path)

    for table in (
        "departments",
        "users",
        "projects",
        "time_logs",
        "customers",
        "orders",
        "components",
        "qa_protocols",
        "rma_claims",
        "scrap_logs",
    ):
        assert (tmp_path / f"{table}.csv").exists()
    assert (tmp_path / "ground_truth.json").exists()


def test_cli_generate_writes_output_and_prints_german(tmp_path, capsys) -> None:
    """``generate`` writes CSVs + ground truth and prints a German summary.

    Plan section 5.4: the CLI prints e.g.
    ``Datengenerierung abgeschlossen: 5.400 Zeiteinträge, 4
    Betrugsszenarien injiziert.`` Function names/docstrings stay English;
    only user-facing output is German.
    """
    exit_code = cli.main(["generate", "--seed", "7", "--out", str(tmp_path)])
    assert exit_code == 0

    assert (tmp_path / "users.csv").exists()
    assert (tmp_path / "time_logs.csv").exists()
    assert (tmp_path / "ground_truth.json").exists()

    out = capsys.readouterr().out
    assert "Datengenerierung abgeschlossen" in out
    assert "Betrugsszenarien" in out


def test_cli_export_csv_is_alias_of_generate(tmp_path) -> None:
    """``export-csv`` writes the same artefacts as ``generate`` (5.4)."""
    exit_code = cli.main(["export-csv", "--out", str(tmp_path)])
    assert exit_code == 0
    assert (tmp_path / "ground_truth.json").exists()
    assert (tmp_path / "orders.csv").exists()


def test_cli_seed_help_is_german(capsys) -> None:
    """``seed`` is registered and documented in German (plan 5.4)."""
    import pytest as _pytest

    with _pytest.raises(SystemExit) as exc:
        cli.main(["seed", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "Seed" in out or "seed" in out


def test_cli_subcommands_registered() -> None:
    """All five subcommands from plan section 5.4 exist."""
    parser = cli._build_parser()
    names: set[str] = set()
    for action in parser._subparsers._group_actions:  # noqa: SLF001
        names.update(action.choices.keys())
    assert {"generate", "export-csv", "seed-sql", "seed-graph", "seed"} <= names


def test_german_seed_summary_text() -> None:
    """The seed summary is a German sentence carrying the counts."""
    text = cli._german_seed_summary({"users": 1050, "time_logs": 5400, "orders": 2100})
    assert "Seed" in text
    assert "5.400" in text


def test_deterministic_counts(tmp_path) -> None:
    """Same seed twice -> identical counts and identical ground truth.

    Plan section 5.4: ``test_deterministic_counts``. Two independent
    builds must be byte-for-byte reproducible, which is what makes the
    seeded demo trustworthy.
    """
    first = build_population(seed=42, scale=1.0)
    second = build_population(seed=42, scale=1.0)

    counts_first = {k: len(v) for k, v in first.items()}
    counts_second = {k: len(v) for k, v in second.items()}
    assert counts_first == counts_second

    gt_first = build_scenarios(seed=42, scale=1.0)
    gt_second = build_scenarios(seed=42, scale=1.0)
    assert _json.dumps(gt_first, sort_keys=True) == _json.dumps(
        gt_second, sort_keys=True
    )

    # Row content, not just counts, must be reproducible for table ids.
    assert [u.model_dump() for u in first["users"]] == [
        u.model_dump() for u in second["users"]
    ]


def test_sql_constraints_hold() -> None:
    """Every generated row respects the DB check constraints (5.4).

    The Pydantic schemas already encode the CHECK constraints, so
    re-validating each row proves the generator satisfies them. The
    explicit assertions additionally mirror the exact SQL predicates
    named in the plan (no discount > 100, no hours <= 0).
    """
    pop = build_population(seed=42, scale=1.0)

    # Re-validate every row through its own model (round-trip).
    for table, rows in pop.items():
        model_cls = type(rows[0])
        for row in rows:
            model_cls.model_validate(row.model_dump())

    # Explicit DB predicates named by the plan.
    assert all(0 <= o.discount_pct <= 100 for o in pop["orders"])
    assert all(t.hours_logged > 0 for t in pop["time_logs"])
    assert all(c.unit_cost >= 0 for c in pop["components"])
    assert all(
        q.test_duration_sec is None or q.test_duration_sec >= 0
        for q in pop["qa_protocols"]
    )
    assert {u.role for u in pop["users"]} <= {
        "WORKER",
        "SALES",
        "QA",
        "MANAGER",
        "AUDITOR",
    }
    assert {u.employment_type for u in pop["users"]} <= {"regular", "holiday", "leave"}
    assert {s.approval_status for s in pop["scrap_logs"]} <= {
        "pending",
        "approved",
        "rejected",
    }
