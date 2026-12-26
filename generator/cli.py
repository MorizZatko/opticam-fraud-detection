"""Command-line interface for the OptiCam synthetic data generator.

Plan section 5.4 defines the CLI contract::

    generate [--seed 42] [--scale 1.0] [--out data/]
    export-csv                                         # KNIME input dir
    seed-sql [--replace]
    seed-graph
    seed [--seed 42] [--scale 1.0]

This module currently implements ``generate`` and ``export-csv`` (pure
file operations). The ``seed-*`` subcommands are added in a later step
because they require DB / Neo4j write logic.

Function names and docstrings are English; all user-facing output -
``--help`` text, the completion summary and error messages - is German
(plan section 5.4, "German output ... errors and --help in German").
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import create_engine

from app.config import settings
from generator.core import build_population, write_csvs
from generator.scenarios import build_scenarios
from generator.seed import seed_graph, seed_sql

#: Default output directories (plan section 5.4).
DEFAULT_OUT = Path("data")
DEFAULT_KNIME_OUT = Path("data/knime_input")

#: The number of planted scenarios (fixed by plan section 5.3).
SCENARIO_COUNT = 4


def _de_int(value: int) -> str:
    """Format an integer with German thousands separators (1.050)."""
    return f"{value:,}".replace(",", ".")


def _german_summary(population: dict, ground_truth: dict) -> str:
    """Return the German completion summary for a generated population.

    Uses the real row counts so the printed message cannot drift from
    the data (plan section 5.4 example output).
    """
    time_logs = len(population["time_logs"])
    scenarios = SCENARIO_COUNT
    return (
        f"Datengenerierung abgeschlossen: "
        f"{_de_int(time_logs)} Zeiteinträge, "
        f"{scenarios} Betrugsszenarien injiziert."
    )


def _german_seed_summary(counts: dict[str, int]) -> str:
    """Return the German completion summary for a full seed run (5.4)."""
    users = counts.get("users", 0)
    logs = counts.get("time_logs", 0)
    orders = counts.get("orders", 0)
    return (
        f"Seed abgeschlossen: "
        f"{_de_int(users)} Benutzer, "
        f"{_de_int(logs)} Zeiteinträge, "
        f"{_de_int(orders)} Aufträge geladen."
    )


def _build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser with its subcommands."""
    parser = argparse.ArgumentParser(
        prog="python -m generator.cli",
        description=(
            "OptiCam Datengenerator: erzeugt synthetische CSV-Daten für "
            "PostgreSQL und Neo4j."
        ),
    )
    sub = parser.add_subparsers(dest="command", metavar="BEFEHL")

    gen = sub.add_parser(
        "generate",
        help="CSV je Tabelle plus ground_truth.json erzeugen",
        description="Erzeugt die CSV-Dateien und die Ground-Truth-Datei.",
    )
    gen.add_argument("--seed", type=int, default=42, help="Zufallsseed (Standard: 42)")
    gen.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="Volumen-Skalierung (Standard: 1.0)",
    )
    gen.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Ausgabeverzeichnis (Standard: {DEFAULT_OUT})",
    )

    exp = sub.add_parser(
        "export-csv",
        help="CSV für den KNIME-Eingabeordner erzeugen",
        description=("Alias von generate; schreibt in den KNIME-Eingabeordner."),
    )
    exp.add_argument("--seed", type=int, default=42, help="Zufallsseed (Standard: 42)")
    exp.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="Volumen-Skalierung (Standard: 1.0)",
    )
    exp.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_KNIME_OUT,
        help=f"Ausgabeverzeichnis (Standard: {DEFAULT_KNIME_OUT})",
    )

    sseed = sub.add_parser(
        "seed-sql",
        help="CSV-Daten in PostgreSQL laden",
        description="Lädt die CSV-Dateien in die PostgreSQL-Datenbank.",
    )
    sseed.add_argument(
        "--replace",
        action="store_true",
        help="Tabellen vorher leeren (idempotenter Lauf)",
    )
    sseed.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"CSV-Eingabeverzeichnis (Standard: {DEFAULT_OUT})",
    )

    sgraph = sub.add_parser(
        "seed-graph",
        help="CSV-Daten in Neo4j laden",
        description="Lädt die CSV-Dateien in die Neo4j-Datenbank.",
    )
    sgraph.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"CSV-Eingabeverzeichnis (Standard: {DEFAULT_OUT})",
    )

    sall = sub.add_parser(
        "seed",
        help="generate + seed-sql + seed-graph in einem Lauf",
        description=("Erzeugt die Daten und lädt sie in PostgreSQL und Neo4j."),
    )
    sall.add_argument("--seed", type=int, default=42, help="Zufallsseed (Standard: 42)")
    sall.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="Volumen-Skalierung (Standard: 1.0)",
    )
    sall.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Ausgabeverzeichnis (Standard: {DEFAULT_OUT})",
    )

    return parser


def _run_generate(seed: int, scale: float, out_dir: Path) -> int:
    """Generate a population and write it to ``out_dir``."""
    population = build_population(seed=seed, scale=scale)
    ground_truth = build_scenarios(seed=seed, scale=scale)
    write_csvs(population, ground_truth, out_dir=out_dir)
    print(_german_summary(population, ground_truth))
    return 0


def _run_seed_sql(*, replace: bool, csv_dir: Path) -> int:
    """Load CSVs into PostgreSQL using the production database URL."""
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    try:
        counts = seed_sql(engine, replace=replace, csv_dir=csv_dir)
    finally:
        engine.dispose()
    print(_german_seed_summary(counts))
    return 0


def _run_seed_graph(*, csv_dir: Path) -> int:
    """Load CSVs into Neo4j using the configured driver."""
    from neo4j import GraphDatabase

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )
    try:
        seed_graph(driver, csv_dir=csv_dir)
    finally:
        driver.close()
    print("Graph-Laden abgeschlossen.")
    return 0


def _run_seed(seed: int, scale: float, out_dir: Path) -> int:
    """Run generate, seed-sql and seed-graph in one go (--replace on)."""
    _run_generate(seed, scale, out_dir)
    _run_seed_sql(replace=True, csv_dir=out_dir)
    _run_seed_graph(csv_dir=out_dir)
    print("Vollständiger Seed abgeschlossen.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point. Returns the process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command in (None,):
        parser.print_help()
        return 1

    if args.command in ("generate", "export-csv"):
        return _run_generate(args.seed, args.scale, args.out)

    if args.command == "seed-sql":
        return _run_seed_sql(replace=args.replace, csv_dir=args.out)

    if args.command == "seed-graph":
        return _run_seed_graph(csv_dir=args.out)

    if args.command == "seed":
        return _run_seed(args.seed, args.scale, args.out)

    parser.error(f"Unbekannter Befehl: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
