"""Synthetic population builder and CSV writer (plan section 5.1 / 5.4).

``build_population`` creates every SQL table as a list of validated
Pydantic rows in foreign-key order, then overlays the four planted
scenarios (``generator.scenarios``). ``write_csvs`` persists the
population as one CSV per table plus ``ground_truth.json``.

Determinism: a single ``random.Random(seed)`` instance drives all
random choices, and the table build order is fixed, so the same seed
always produces identical counts and identical CSV contents. Faker is
seeded from the same value.

Money and hours use ``Decimal`` (via the Pydantic schemas) to avoid
floating-point drift when round-tripping through CSV and PostgreSQL.
"""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from faker import Faker

from generator.noise import inject_qa_noise
from generator.scenarios import (
    S1_UNLIMITED_SHIFTERS,
    S1_ZERO_VARIANCE_EMPLOYEES,
    build_scenarios,
)
from generator.schemas import (
    ComponentRow,
    CustomerRow,
    DepartmentRow,
    OrderRow,
    ProjectRow,
    QAProtocolRow,
    RMAClaimRow,
    ScrapLogRow,
    TimeLogRow,
    UserRow,
)
from app.services.graph_service import normalize_address_key

# --- Volumes (plan section 5.1) -------------------------------------------
DEPARTMENTS = 8
USERS = 1050
PROJECTS = 40
TIME_LOGS = 5400
CUSTOMERS = 600
ORDERS = 2100
COMPONENTS = 3000
QA_PROTOCOLS = 560
RMA_CLAIMS = 220
SCRAP_LOGS = 180

# --- Role split (plan section 5.1) ----------------------------------------
WORKERS = 900
SALES = 80
QA_TEAM = 40
MANAGERS = 25
AUDITORS = 5

DEPARTMENT_NAMES = [
    "Engineering",
    "Sales",
    "QA",
    "Production",
    "Logistics",
    "Finance",
    "HR",
    "Executive",
]

#: The 60 workdays the time_logs are spread over (plan section 5.1).
_WORKDAY_START = date(2025, 1, 2)

COMPONENT_TYPES = ["body", "lens", "sensor"]
ORDER_STATUSES = ["open", "shipped", "returned", "cancelled"]
TIME_LOG_STATUSES = ["submitted", "flagged", "approved", "rejected"]


def _workdays(count: int) -> list[date]:
    """Return the first `count` weekdays starting at `_WORKDAY_START`."""
    days: list[date] = []
    cursor = _WORKDAY_START
    while len(days) < count:
        if cursor.weekday() < 5:  # Monday..Friday
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def next_time_log_id(rows: list[TimeLogRow]) -> int:
    """Return the next free synthetic id for a time_log row."""
    return max((r.id for r in rows), default=0) + 1


def build_population(seed: int, scale: float = 1.0) -> dict[str, list]:
    """Build the full synthetic dataset in foreign-key order.

    ``scale`` multiplies the base volumes; the planted scenario counts
    stay fixed (plan section 5.3) because a half ring would be useless.
    Returns a mapping ``table_name -> list[Row]``.
    """
    rng = random.Random(seed)
    faker = Faker("de_DE")
    faker.seed_instance(seed)

    def n(base: int) -> int:
        return max(1, int(base * scale))

    # --- departments ---------------------------------------------------
    departments = [
        DepartmentRow(id=i + 1, name=DEPARTMENT_NAMES[i]) for i in range(DEPARTMENTS)
    ]
    dept_ids = [d.id for d in departments]

    # --- users (fixed role layout so scenario id ranges hold) ----------
    users: list[UserRow] = []
    uid = 0
    split = [
        ("WORKER", WORKERS),
        ("SALES", SALES),
        ("QA", QA_TEAM),
        ("MANAGER", MANAGERS),
        ("AUDITOR", AUDITORS),
    ]
    for role, amount in split:
        for _ in range(n(amount)):
            uid += 1
            users.append(
                UserRow(
                    id=uid,
                    username=f"{role.lower()}{uid}",
                    password_hash="$2b$12$" + "0" * 53,
                    role=role,
                    department_id=rng.choice(dept_ids),
                    full_name=faker.name(),
                    email=f"{role.lower()}{uid}@opticam.example",
                    is_active=True,
                    employment_type="regular",
                )
            )
    user_ids = [u.id for u in users]
    worker_ids = [u.id for u in users if u.role == "WORKER"]
    sales_ids = [u.id for u in users if u.role == "SALES"]
    qa_ids = [u.id for u in users if u.role == "QA"]

    # --- projects ------------------------------------------------------
    budget_types = ["unlimited"] * 10 + ["capped"] * 25 + ["internal"] * 5
    projects = [
        ProjectRow(
            id=i + 1,
            name=f"Project {i + 1}",
            budget_type=budget_types[i],
            department_id=rng.choice(dept_ids),
        )
        for i in range(PROJECTS)
    ]
    project_ids = [p.id for p in projects]
    unlimited_ids = [p.id for p in projects if p.budget_type == "unlimited"]
    capped_by_dept: dict[int, list[int]] = {}
    for p in projects:
        if p.budget_type == "capped" and p.department_id is not None:
            capped_by_dept.setdefault(p.department_id, []).append(p.id)

    # --- time_logs -----------------------------------------------------
    # The S1 scenario overlay appends flat 8.00h logs for its employees,
    # so the random base is sized down by exactly that reserve. Total
    # time_logs then matches the plan volume (section 5.1: 5,400).
    workdays = _workdays(60)
    scenario_log_reserve = (S1_ZERO_VARIANCE_EMPLOYEES + S1_UNLIMITED_SHIFTERS) * 30
    base_time_logs = max(0, n(TIME_LOGS) - scenario_log_reserve)
    time_logs: list[TimeLogRow] = []
    tid = 0
    seen_log_keys: set[tuple[int, int, date]] = set()
    while len(time_logs) < base_time_logs:
        emp = rng.choice(worker_ids)
        proj = rng.choice(project_ids)
        day = rng.choice(workdays)
        # Respect uq_time_logs_emp_proj_date: never generate a duplicate
        # (employee, project, work_date) combination.
        if (emp, proj, day) in seen_log_keys:
            continue
        seen_log_keys.add((emp, proj, day))
        tid += 1
        hours = Decimal(str(round(rng.uniform(0.25, 12.0), 2)))
        time_logs.append(
            TimeLogRow(
                id=tid,
                employee_id=emp,
                project_id=proj,
                work_date=day,
                clock_in=None,
                clock_out=None,
                hours_logged=hours,
                status=rng.choice(TIME_LOG_STATUSES),
            )
        )

    # --- customers -----------------------------------------------------
    customers: list[CustomerRow] = []
    for i in range(n(CUSTOMERS)):
        cid = i + 1
        customers.append(
            CustomerRow(
                id=cid,
                company_name=faker.company(),
                tax_id=f"DE{cid:09d}",
                address=faker.street_address(),
                phone=None,
                contact_email=None,
                domain=None,
            )
        )

    customer_ids = [c.id for c in customers]

    # --- orders --------------------------------------------------------
    orders: list[OrderRow] = []
    for i in range(n(ORDERS)):
        oid = i + 1
        if rng.random() < 0.8:
            discount = Decimal(str(round(rng.uniform(0.0, 15.0), 2)))
        else:
            discount = Decimal(str(round(rng.uniform(15.0, 60.0), 2)))
        orders.append(
            OrderRow(
                id=oid,
                order_no=f"ORD-{oid:06d}",
                customer_id=rng.choice(customer_ids),
                employee_id=rng.choice(sales_ids),
                order_date=rng.choice(workdays),
                total_amount=Decimal(str(round(rng.uniform(50.0, 20000.0), 2))),
                discount_pct=discount,
                priority_flag=False,
                status=rng.choice(ORDER_STATUSES),
            )
        )
    order_ids = [o.id for o in orders]

    # --- components ----------------------------------------------------
    components: list[ComponentRow] = []
    for i in range(n(COMPONENTS)):
        comp_id = i + 1
        ctype = rng.choice(COMPONENT_TYPES)
        if ctype == "sensor":
            unit_cost = Decimal(str(round(rng.uniform(50.0, 2500.0), 2)))
        else:
            unit_cost = Decimal(str(round(rng.uniform(50.0, 800.0), 2)))
        components.append(
            ComponentRow(
                id=comp_id,
                serial_number=f"SN-{comp_id:07d}",
                type=ctype,
                unit_cost=unit_cost,
                status=rng.choice(["stock", "installed", "scrapped"]),
                order_id=rng.choice(order_ids),
            )
        )
    component_ids = [c.id for c in components]
    component_by_id = {c.id: c for c in components}

    # --- qa_protocols --------------------------------------------------
    qa_protocols: list[QAProtocolRow] = []
    for i in range(n(QA_PROTOCOLS)):
        qid = i + 1
        qa_protocols.append(
            QAProtocolRow(
                id=qid,
                component_id=rng.choice(component_ids),
                inspector_id=rng.choice(qa_ids),
                test_duration_sec=300,
                pass_fail=rng.choice(["PASS", "PASS", "PASS", "FAIL"]),
                timestamp=datetime(
                    2025,
                    2,
                    rng.randint(1, 28),
                    rng.randint(8, 16),
                    rng.randint(0, 59),
                    tzinfo=timezone(timedelta(hours=1)),
                ),
            )
        )
    qa_protocols = inject_qa_noise(qa_protocols, rng)
    qa_ids_all = [q.id for q in qa_protocols]

    # --- rma_claims ----------------------------------------------------
    rma_claims: list[RMAClaimRow] = []
    for i in range(n(RMA_CLAIMS)):
        rid = i + 1
        comp = component_by_id[rng.choice(component_ids)]
        rma_claims.append(
            RMAClaimRow(
                id=rid,
                order_id=comp.order_id or rng.choice(order_ids),
                component_id=comp.id,
                claim_date=rng.choice(workdays),
                defect_reason=rng.choice(
                    ["defect", "warranty", "wrong part", "dead on arrival"]
                ),
            )
        )

    # --- scrap_logs ----------------------------------------------------
    scrap_logs: list[ScrapLogRow] = []
    for i in range(n(SCRAP_LOGS)):
        sid = i + 1
        scrap_logs.append(
            ScrapLogRow(
                id=sid,
                component_id=rng.choice(component_ids),
                employee_id=rng.choice(qa_ids),
                scrap_date=rng.choice(workdays),
                reason=rng.choice(["cracked", "scratched", "misfit", "qa fail"]),
                approval_status="approved",
                qa_protocol_id=rng.choice(qa_ids_all),
            )
        )

    population: dict[str, list] = {
        "departments": departments,
        "users": users,
        "projects": projects,
        "time_logs": time_logs,
        "customers": customers,
        "orders": orders,
        "components": components,
        "qa_protocols": qa_protocols,
        "rma_claims": rma_claims,
        "scrap_logs": scrap_logs,
    }

    # Overlay the planted scenarios onto the base population.
    _apply_scenarios(
        population,
        seed=seed,
        workdays=workdays,
        unlimited_ids=unlimited_ids,
        capped_by_dept=capped_by_dept,
    )

    # Guarantee the exact plan volume (section 5.1: 5,400). A rare
    # (employee, project, date) collision in the scenario overlay could
    # leave us one short, so top up with fresh, unique combinations.
    used = {(t.employee_id, t.project_id, t.work_date) for t in population["time_logs"]}
    while len(population["time_logs"]) < n(TIME_LOGS):
        emp = rng.choice(worker_ids)
        proj = rng.choice(project_ids)
        day = rng.choice(workdays)
        if (emp, proj, day) in used:
            continue  # draw again rather than risk a unique violation
        used.add((emp, proj, day))
        population["time_logs"].append(
            TimeLogRow(
                id=next_time_log_id(population["time_logs"]),
                employee_id=emp,
                project_id=proj,
                work_date=day,
                clock_in=None,
                clock_out=None,
                hours_logged=Decimal(str(round(rng.uniform(0.25, 12.0), 2))),
                status=rng.choice(TIME_LOG_STATUSES),
            )
        )

    return population


def _apply_scenarios(
    population: dict[str, list],
    *,
    seed: int,
    workdays: list[date],
    unlimited_ids: list[int],
    capped_by_dept: dict[int, list[int]],
) -> None:
    """Mutate ``population`` in place to plant the four scenarios (5.3)."""
    gt = build_scenarios(seed=seed, scale=1.0)
    rng = random.Random(seed ^ 0x5CE7A12)

    users_by_id = {u.id: u for u in population["users"]}
    projects_by_id = {p.id: p for p in population["projects"]}
    time_logs = population["time_logs"]
    existing_log_keys = {(t.employee_id, t.project_id, t.work_date) for t in time_logs}
    next_log_id = max((t.id for t in time_logs), default=0) + 1

    # The scenario ids are pinned for scale 1.0 (plan section 5.3). When
    # the population is scaled down those ids may not exist; keep only
    # the ones present so we never write a dangling foreign key.
    valid_worker_ids = {u.id for u in population["users"] if u.role == "WORKER"}
    valid_qa_ids = {u.id for u in population["users"] if u.role == "QA"}

    # --- S1: moral hazard time tracking --------------------------------
    depth = min(30, len(workdays))
    for emp_id in gt["s1_zero_variance_employees"]:
        if emp_id not in valid_worker_ids:
            continue
        for day in workdays[:depth]:
            key = (emp_id, unlimited_ids[0], day)
            if key in existing_log_keys:
                continue
            existing_log_keys.add(key)
            time_logs.append(
                TimeLogRow(
                    id=next_log_id,
                    employee_id=emp_id,
                    project_id=unlimited_ids[0],
                    work_date=day,
                    clock_in=None,
                    clock_out=None,
                    hours_logged=Decimal("8.00"),
                    status="submitted",
                )
            )
            next_log_id += 1

    leave_ids = {entry["employee_id"] for entry in gt["s1_leave_overlap_logs"]}
    for emp_id in leave_ids:
        if emp_id in users_by_id:
            users_by_id[emp_id].employment_type = "holiday"

    for emp_id in gt["s1_unlimited_shifters"]:
        user = users_by_id.get(emp_id)
        if user is None or emp_id not in valid_worker_ids:
            continue
        # Book onto unlimited projects; never onto a capped project.
        for day in workdays[:depth]:
            key = (emp_id, unlimited_ids[1], day)
            if key in existing_log_keys:
                continue
            existing_log_keys.add(key)
            time_logs.append(
                TimeLogRow(
                    id=next_log_id,
                    employee_id=emp_id,
                    project_id=unlimited_ids[1],
                    work_date=day,
                    clock_in=None,
                    clock_out=None,
                    hours_logged=Decimal("8.00"),
                    status="submitted",
                )
            )
            next_log_id += 1

    # --- S2: sales collusion -------------------------------------------
    customers_by_id = {c.id: c for c in population["customers"]}
    orders = population["orders"]
    for ring in gt["s2_rings"]:
        shared = ring["shared_key"]
        for cid in ring["customer_ids"]:
            cust = customers_by_id.get(cid)
            if cust is None:
                continue
            cust.address = f"Hauptstraße {cid} "  # normalizes to shared key
            cust.phone = f"+49-30-{cid:07d}"
            cust.domain = shared
        ring_customers = set(ring["customer_ids"])
        for order in orders:
            if (
                order.customer_id in ring_customers
                and order.employee_id == ring["employee_id"]
            ):
                order.discount_pct = Decimal(str(round(rng.uniform(26.0, 45.0), 2)))

    # --- S3: QA calibration rush ---------------------------------------
    qa_by_id = {q.id: q for q in population["qa_protocols"]}
    rush_minutes = [rng.randint(0, 19) for _ in gt["s3_rush_qa_ids"]]
    rush_inspectors = [
        i for i in gt["s3_rush_inspectors"] if i in valid_qa_ids
    ] or list(valid_qa_ids)
    for qid, minute in zip(gt["s3_rush_qa_ids"], rush_minutes):
        qa = qa_by_id.get(qid)
        if qa is None:
            continue
        qa.inspector_id = rush_inspectors[qid % len(rush_inspectors)]
        qa.test_duration_sec = rng.randint(20, 55)
        qa.timestamp = datetime(
            2025, 2, 10, 16, 40 + minute, 0, tzinfo=timezone(timedelta(hours=1))
        )

    # --- S4: component scrap leakage -----------------------------------
    components_by_id = {c.id: c for c in population["components"]}
    scrap_by_id = {s.id: s for s in population["scrap_logs"]}
    without_fk = set(gt["s4_orphan_scrap_ids_without_fk"])
    for scrap_id in gt["s4_orphan_scrap_ids"]:
        scrap = scrap_by_id.get(scrap_id)
        if scrap is None:
            continue
        comp = components_by_id.get(scrap.component_id)
        if comp is None:
            continue
        comp.type = "sensor"
        comp.unit_cost = Decimal(str(round(rng.uniform(800.0, 2500.0), 2)))
        scrap.approval_status = "pending"
        scrap.qa_protocol_id = None if scrap_id in without_fk else scrap.qa_protocol_id


def write_csvs(
    population: dict[str, list], ground_truth: dict, *, out_dir: Path | str
) -> None:
    """Write one CSV per table plus ``ground_truth.json`` into ``out_dir``.

    The directory is created if missing. CSV column order follows the
    Pydantic schema field order so downstream parsers (KNIME) see a
    stable layout.
    """
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    for table, rows in population.items():
        csv_path = out_path / f"{table}.csv"
        if not rows:
            csv_path.write_text("", encoding="utf-8")
            continue
        header = list(rows[0].model_dump().keys())
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            fh.write(",".join(header) + "\n")
            for row in rows:
                # NULL values become empty cells, not the literal "None",
                # so downstream CSV readers (pandas, KNIME) see a proper
                # missing value.
                values = [
                    "" if row.model_dump()[col] is None else str(row.model_dump()[col])
                    for col in header
                ]
                fh.write(",".join(values) + "\n")

    gt_path = out_path / "ground_truth.json"
    gt_path.write_text(
        json.dumps(ground_truth, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
