"""Seed tests (plan section 5.4 / Review Focus #3).

These tests exercise the CSV -> PostgreSQL and CSV -> Neo4j loaders.
They need the migrated test database (and Neo4j for the graph tests)
and are marked ``integration`` where a live service is required.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from generator.core import build_population, write_csvs
from generator.scenarios import build_scenarios
from generator.seed import seed_sql, seed_graph


@pytest.fixture()
def seeded_csvs(tmp_path):
    """Write a small population (scale 0.1) to CSVs for loading."""
    population = build_population(seed=42, scale=0.1)
    ground_truth = build_scenarios(seed=42, scale=0.1)
    write_csvs(population, ground_truth, out_dir=tmp_path)
    return tmp_path


def test_seed_idempotent(seeded_csvs, test_engine):
    """Seeding twice with --replace leaves identical row counts (Review #3)."""
    # str(engine.url) hides the password as '***'; render it in full so
    # seed_sql can authenticate with the same credentials as the engine.
    url = test_engine.url.render_as_string(hide_password=False)

    seed_sql(test_engine, replace=True, csv_dir=seeded_csvs)
    with test_engine.connect() as conn:
        counts_first = {
            table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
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
            )
        }

    seed_sql(test_engine, replace=True, csv_dir=seeded_csvs)
    with test_engine.connect() as conn:
        counts_second = {
            table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in counts_first
        }

    assert counts_first == counts_second
    assert counts_first["users"] > 0  # sanity: we actually loaded rows


@pytest.mark.integration
def test_graph_counts_match_sql(seeded_csvs, test_engine, neo4j_driver):
    """Neo4j node count per label must equal the SQL table count (5.4).

    Address/Phone/Domain are keyed by the normalized identifier, so
    their counts equal the number of distinct keys, not the customer
    count (collusion rings deliberately share a key).
    """
    seed_sql(test_engine, replace=True, csv_dir=seeded_csvs)
    seed_graph(neo4j_driver, csv_dir=seeded_csvs)

    label_to_table = {
        "Employee": "users",
        "Customer": "customers",
        "Order": "orders",
        "Component": "components",
        "QAProtocol": "qa_protocols",
        "RMAClaim": "rma_claims",
    }
    with test_engine.connect() as conn:
        sql_counts = {
            table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in label_to_table.values()
        }

    with neo4j_driver.session() as session:
        for label, table in label_to_table.items():
            graph_count = session.run(
                f"MATCH (n:{label}) RETURN count(n) AS c"
            ).single()["c"]
            assert graph_count == sql_counts[table], (
                f"{label}: graph {graph_count} != sql {sql_counts[table]}"
            )

        # Address/Phone/Domain: distinct normalized keys.
        addr_count = session.run("MATCH (n:Address) RETURN count(n) AS c").single()["c"]
    with test_engine.connect() as conn:
        distinct_keys = conn.execute(
            text("SELECT count(DISTINCT address) FROM customers")
        ).scalar_one()
    assert addr_count == distinct_keys


@pytest.mark.integration
def test_seed_graph_idempotent(seeded_csvs, neo4j_driver):
    """Running ``seed_graph`` twice leaves identical node counts."""
    seed_graph(neo4j_driver, csv_dir=seeded_csvs)
    first = _graph_counts(neo4j_driver)
    seed_graph(neo4j_driver, csv_dir=seeded_csvs)
    second = _graph_counts(neo4j_driver)
    assert first == second


def _graph_counts(driver) -> dict:
    """Return node counts per label for the assertion helpers."""
    with driver.session() as session:
        rows = session.run(
            "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS c"
        ).data()
    return {row["label"]: row["c"] for row in rows}
