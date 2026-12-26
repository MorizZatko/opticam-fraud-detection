"""Planted fraud scenarios and their ground truth (plan section 5.3).

Each builder returns the *ground-truth identifiers* for one scenario.
These identifiers are the contract the detection tests rely on
(``tests/test_fraud_engine.py``): a detector "recalls the plot" if and
only if it finds these ids.

This module deliberately plans the scenarios only - it does not create
the full table rows. Row construction (volumes, applying the plan to a
population) lives in ``generator.core`` so that scenario planning and
population sizing can be tested independently.

All builders are deterministic for a fixed ``seed``.
"""

from __future__ import annotations

import random

#: S1: employees that log a flat 8.00h per workday (variance 0).
S1_ZERO_VARIANCE_EMPLOYEES = 6
#: S1: employees with a >30% unlimited / 0 capped booking split.
S1_UNLIMITED_SHIFTERS = 4

#: S2: number of collusion rings and customers per ring.
S2_RINGS = 3
S2_CUSTOMERS_PER_RING = 4

#: S3: inspectors and rush QA protocols.
S3_RUSH_INSPECTORS = 2
S3_RUSH_QA_IDS = 40

#: S4: high-value sensors scrapped as "pending" without a passing QA.
S4_ORPHAN_SCRAPS = 22


def build_scenarios(seed: int, scale: float = 1.0) -> dict:
    """Return the four scenarios' ground-truth ids for a given seed.

    ``scale`` is accepted for interface parity with the other builders;
    the planted scenario counts are pinned by plan section 5.3 and are
    intentionally *not* scaled (a fraud demo with a fraction of a ring
    would be unusable). Only the surrounding volume scales.
    """
    rng = random.Random(seed)
    del scale  # pinned counts; kept for signature compatibility

    # --- S1: moral hazard time tracking -------------------------------
    # Employee ids are drawn from the WORKER population (ids 1..900 in
    # a fresh seed). Leave-overlap and unlimited-shifter sets are
    # typically subsets/neighbours of the zero-variance group.
    zero_variance = rng.sample(range(1, 901), S1_ZERO_VARIANCE_EMPLOYEES)
    leave_overlap = rng.sample(zero_variance, 3)
    leave_overlap_logs = [
        {"employee_id": emp_id, "work_dates": ["2025-02-03", "2025-02-04"]}
        for emp_id in leave_overlap
    ]
    unlimited_shifters = rng.sample(range(1, 901), S1_UNLIMITED_SHIFTERS)

    # --- S2: sales collusion ------------------------------------------
    # Each ring: one salesperson + 4 customers sharing one address key.
    sales_ids = rng.sample(range(901, 981), S2_RINGS)
    rings = []
    for ring_index, sales_id in enumerate(sales_ids):
        # A distinct shared key per ring, drawn from a small pool.
        shared_key = f"collusion-{ring_index + 1}-shared-strasse"
        customer_ids = rng.sample(range(1, 601), S2_CUSTOMERS_PER_RING)
        rings.append(
            {
                "employee_id": sales_id,
                "customer_ids": sorted(customer_ids),
                "shared_key": shared_key,
            }
        )

    # --- S3: QA calibration rush --------------------------------------
    rush_inspectors = rng.sample(range(981, 1021), S3_RUSH_INSPECTORS)
    rush_qa_ids = rng.sample(range(1, 561), S3_RUSH_QA_IDS)

    # --- S4: component scrap leakage ----------------------------------
    orphan_scrap_ids = rng.sample(range(1, 181), S4_ORPHAN_SCRAPS)
    # A subset that additionally has no QA protocol FK at all.
    without_fk = (
        sorted(orphan_scrap_ids[: S4_ORPHAN_SCRAPS // 2]) if orphan_scrap_ids else []
    )

    return {
        "s1_zero_variance_employees": sorted(zero_variance),
        "s1_leave_overlap_logs": leave_overlap_logs,
        "s1_unlimited_shifters": sorted(unlimited_shifters),
        "s2_rings": rings,
        "s3_rush_inspectors": sorted(rush_inspectors),
        "s3_rush_qa_ids": sorted(rush_qa_ids),
        "s4_orphan_scrap_ids": sorted(orphan_scrap_ids),
        "s4_orphan_scrap_ids_without_fk": without_fk,
    }
