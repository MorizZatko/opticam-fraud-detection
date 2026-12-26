# OptiCam Precision Management & Anomaly Suite — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an end-to-end management and fraud-analytics web application for the fictional OptiCam Precision manufacturer: synthetic noisy data generator, KNIME validation workflow, hybrid PostgreSQL + Neo4j storage, FastAPI backend with RBAC, Jinja2/Tailwind/Alpine frontend with Vis.js and ECharts, covering 4 embedded fraud scenarios.

**Architecture:** FastAPI serves both server-rendered Jinja2 pages and a JSON REST API. PostgreSQL (via SQLAlchemy 2.x + Alembic) holds business records; Neo4j holds the relationship graph loaded from the same generator output. A Python CLI generates deterministic synthetic data (with 4 injected fraud scenarios) and seeds both stores. A KNIME workflow validates the scoring rules on the exported CSVs. No frontend build pipeline: Tailwind (Play CDN), Alpine.js, Vis.js, ECharts via `<script>` tags.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.x, Alembic, psycopg (v3), Neo4j Python driver, Pydantic v2, python-jose or PyJWT, passlib[bcrypt], Jinja2, Faker, NumPy, Pandas, pytest, httpx; Docker Compose (PostgreSQL 16, Neo4j 5); KNIME Analytics Platform.

**Spec:** `docs/superpowers/specs/2026-12-15-opticam-management-design.md`

## Global Constraints

- **Language:** all identifiers, docstrings, comments, commit messages, and docs in English. User-facing UI text and CLI output in German.
- **Timeline:** 12 days maximum; scope cut-lines in §17 are binding when behind schedule.
- **Storage decision (resolves spec ambiguity):** standardize on **PostgreSQL + Neo4j** via `docker-compose.yml`. SQLite is not supported as a runtime database; generator CSVs remain the only file artifact. (Optional dev fallback is dropped — not trivial once Alembic + Postgres-specific types are used.)
- **Databases tolerate anomalies:** business tables enforce referential integrity and enum/value checks; anomaly fields (e.g. `qa_protocols.timestamp`, `orders.discount_pct > 25`, `hours_logged`) are nullable or unbounded so deliberate noise can be stored and detected. Detection works on data that *passes* constraints.
- **No frontend build step:** no npm, Webpack, React, Vite. Tailwind Play CDN, Alpine.js, Vis.js, ECharts loaded from pinned CDN URLs.
- **All charts and graph nodes query real endpoints** — no hardcoded mock data.
- **Auth:** JWT in an HttpOnly cookie (`opticam_token`), HS256, `JWT_SECRET` from env, 8h expiry. Roles: `WORKER`, `SALES`, `QA`, `MANAGER`, `AUDITOR`.
- **Seeded randomness:** generator uses `--seed` (default `42`) so all expected counts in tests are deterministic.
- **Commit discipline:** conventional commits, one commit per task minimum, tests green at every commit.

## Review Focus

Failure modes the spec implies but does not spell out; each must be pinned by a test in the owning task.

1. **Login/authorization bypass:** a `WORKER` calling `/api/orders` PATCH or `/api/fraud/*` must get `403`; an unauthenticated browser request to any page must redirect to `/login`, and an unauthenticated API request must get `401`.
2. **Anomaly data crashing normal pages:** NULL `qa_protocols.timestamp`, duplicate customer emails, discount > 100, and negative/zero hours must render in list views and not raise 500s.
3. **Idempotent re-seeding:** running `python -m generator.cli seed` twice must not duplicate rows or choke on unique constraints; it must truncate/replace cleanly.
4. **Graph sync drift:** a component scrapped or QA failed in Postgres must be reflected in Neo4j after graph reload; `graph_service` must return `[]` (HTTP 200) for an isolated node, not 404/500.
5. **Fraud rule false-positive floor / recall:** the detector must find *at least the known planted rings* (recall 4/4 on seeded data) while flagging fewer than 20% of benign employees; the KNIME prototype is a validation aid and only needs to confirm rule direction on the same CSV rows (overlapping flagged entities, recall of planted S1/S4 ground truth in its export) — not numeric score equality.
6. **Cross-tool drift on rule definitions:** rule thresholds and normalization must share one definition of "rush" and one definition of "shared identifier"; the graph loader and detectors derive them from the same helpers (`ts_to_local_minute_of_day`, `normalize_address_key`) so KNIME, SQL and Cypher cannot disagree on what counts as a match.

---

## 1. Repository Structure

```
.
├── docker-compose.yml
├── .env.example
├── pyproject.toml
├── alembic.ini
├── migrations/                 # Alembic versions
├── generator/
│   ├── __init__.py
│   ├── cli.py                  # `generate`, `export-csv`, `seed-sql`, `seed-graph`, `seed`
│   ├── schemas.py              # Pydantic row models
│   ├── noise.py                # Noise injectors
│   └── scenarios.py            # The 4 fraud scenarios (planted ground truth)
├── data/                       # Generated CSVs (gitignored)
├── knime/
│   ├── opticam_anomaly_validation.knwf
│   └── README.md
├── app/
│   ├── main.py                 # FastAPI app factory, routers, lifespan
│   ├── config.py               # pydantic-settings
│   ├── db.py                   # SQL engine/session, Neo4j driver
│   ├── models.py               # SQLAlchemy models
│   ├── auth.py                 # JWT, password hashing, RBAC deps
│   ├── deps.py                 # template env, current_user helpers
│   ├── routers/
│   │   ├── pages.py            # Jinja2 HTML routes
│   │   ├── api_auth.py
│   │   ├── api_time.py
│   │   ├── api_sales.py
│   │   ├── api_qa.py
│   │   ├── api_fraud.py
│   │   └── api_graph.py
│   ├── services/
│   │   ├── time_tracking.py
│   │   ├── sales.py
│   │   ├── qa.py
│   │   ├── fraud_engine.py
│   │   └── graph_service.py
│   ├── templates/
│   │   ├── base.html, login.html, dashboard.html, time_tracking.html,
│   │   │   sales_orders.html, qa_production.html, fraud_monitor.html
│   │   └── partials/_sidebar.html, _header.html, _alert_card.html
│   └── static/
│       ├── css/app.css
│       └── js/{app.js, dashboard.js, graph.js, tables.js}
└── tests/
    ├── conftest.py
    ├── test_generator.py, test_seed.py, test_auth.py, test_rbac.py,
    │   test_api_time.py, test_api_sales.py, test_api_qa.py,
    │   test_fraud_engine.py, test_graph_service.py, test_pages.py,
    │   test_e2e_scenarios.py
```

## 2. Environment & Infrastructure (Day 1)

### 2.1 `docker-compose.yml`

```yaml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: opticam
      POSTGRES_PASSWORD: opticam
      POSTGRES_DB: opticam
    ports: ["5432:5432"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U opticam"]
      interval: 5s
      retries: 10
  neo4j:
    image: neo4j:5-community
    environment:
      NEO4J_AUTH: neo4j/opticam123
      NEO4J_PLUGINS: '["apoc"]'
    ports: ["7474:7474", "7687:7687"]
    healthcheck:
      test: ["CMD-SHELL", "cypher-shell -u neo4j -p opticam123 'RETURN 1'"]
      interval: 10s
      retries: 10
```

### 2.2 `.env.example`

```
DATABASE_URL=postgresql+psycopg://opticam:opticam@localhost:5432/opticam
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=opticam123
JWT_SECRET=change-me
JWT_EXPIRE_HOURS=8
TEST_DATABASE_URL=postgresql+psycopg://opticam:opticam@localhost:5432/opticam_test
```

### 2.3 `pyproject.toml` (key deps)

`fastapi`, `uvicorn[standard]`, `sqlalchemy>=2`, `alembic`, `psycopg[binary]`, `neo4j`, `pydantic-settings`, `pyjwt`, `passlib[bcrypt]`, `jinja2`, `python-multipart`, `faker`, `numpy`, `pandas`; dev: `pytest`, `pytest-cov`, `httpx`, `ruff`.

- [ ] Create `docker-compose.yml`, `.env.example`, `.gitignore` (`data/`, `.env`, `__pycache__/`, `.pytest_cache/`), `pyproject.toml`.
- [ ] `cp .env.example .env && docker compose up -d && docker compose ps` → both services `healthy`.
- [ ] `pip install -e ".[dev]"` (or `uv sync`).
- [ ] Verify: `pytest --collect-only` exits 0 (empty suite OK).

## 3. Relational Schema (Day 1)

All tables use `BigInteger` PK `id` generated by sequence; timestamps `TIMESTAMPTZ`. Alembic migration `0001_initial`.

```
departments(id PK, name TEXT UNIQUE NOT NULL, manager_id BIGINT NULL REFERENCES employees(id))
users(id PK, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
      role TEXT NOT NULL CHECK (role IN ('WORKER','SALES','QA','MANAGER','AUDITOR')),
      department_id BIGINT NULL REFERENCES departments(id), full_name TEXT NOT NULL,
      email TEXT NOT NULL, is_active BOOL NOT NULL DEFAULT TRUE, employment_type TEXT NOT NULL DEFAULT 'regular')
  -- employment_type: 'regular' | 'holiday' | 'leave' (used by Scenario 1)
projects(id PK, name TEXT NOT NULL, budget_type TEXT NOT NULL CHECK (budget_type IN ('capped','unlimited','internal')),
         department_id BIGINT NULL REFERENCES departments(id))
time_logs(id PK, employee_id BIGINT NOT NULL REFERENCES users(id),
          project_id BIGINT NOT NULL REFERENCES projects(id),
          work_date DATE NOT NULL, clock_in TIMESTAMPTZ NULL, clock_out TIMESTAMPTZ NULL,
          hours_logged NUMERIC(5,2) NOT NULL CHECK (hours_logged > 0),
          status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','flagged','approved','rejected')),
          UNIQUE (employee_id, project_id, work_date))
customers(id PK, company_name TEXT NOT NULL, tax_id TEXT UNIQUE NOT NULL,
          address TEXT NOT NULL, phone TEXT NULL, contact_email TEXT NULL,         -- email NOT unique: duplicates are an anomaly
          domain TEXT NULL)
orders(id PK, order_no TEXT UNIQUE NOT NULL, customer_id BIGINT NOT NULL REFERENCES customers(id),
       employee_id BIGINT NOT NULL REFERENCES users(id),
       order_date DATE NOT NULL, total_amount NUMERIC(12,2) NOT NULL CHECK (total_amount >= 0),
       discount_pct NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (discount_pct BETWEEN 0 AND 100),
       priority_flag BOOL NOT NULL DEFAULT FALSE,
       status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','shipped','returned','cancelled')))
components(id PK, serial_number TEXT UNIQUE NOT NULL,
           type TEXT NOT NULL CHECK (type IN ('body','lens','sensor')),
           unit_cost NUMERIC(10,2) NOT NULL CHECK (unit_cost >= 0),
           status TEXT NOT NULL DEFAULT 'stock' CHECK (status IN ('stock','installed','scrapped')),
           order_id BIGINT NULL REFERENCES orders(id))
qa_protocols(id PK, component_id BIGINT NOT NULL REFERENCES components(id),
             inspector_id BIGINT NOT NULL REFERENCES users(id),
             test_duration_sec INT NULL CHECK (test_duration_sec >= 0),         -- NULL = missing timestamp/duration noise
             pass_fail TEXT NOT NULL CHECK (pass_fail IN ('PASS','FAIL')),
             timestamp TIMESTAMPTZ NULL)
rma_claims(id PK, order_id BIGINT NOT NULL REFERENCES orders(id),
           component_id BIGINT NOT NULL REFERENCES components(id),
           claim_date DATE NOT NULL, defect_reason TEXT NOT NULL)
scrap_logs(id PK, component_id BIGINT NOT NULL REFERENCES components(id),
           employee_id BIGINT NOT NULL REFERENCES users(id),
           scrap_date DATE NOT NULL, reason TEXT NOT NULL,
           approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (approval_status IN ('pending','approved','rejected')),
           qa_protocol_id BIGINT NULL REFERENCES qa_protocols(id))   -- NULL = no QA protocol attached (Scenario 4)
```

Indexes: `time_logs(employee_id, work_date)`, `orders(employee_id, order_date)`, `orders(customer_id)`, `qa_protocols(inspector_id, timestamp)`, `qa_protocols(component_id)`, `scrap_logs(component_id)`, `rma_claims(component_id)`.

Circular FK note: `departments.manager_id → employees(id)` is dropped from the schema — managers are `users` with `department_id`; `departments` has no `manager_id` column (YAGNI). `users.department_id` FK stays.

Free-text columns tolerate noise: `contact_email` nullable, `qa_protocols.timestamp` nullable, `domain` nullable.

- [ ] Alembic `0001_initial` creates the above in DB `opticam`; `alembic upgrade head` then `alembic downgrade base && alembic upgrade head` both succeed.
- [ ] `tests/test_schema.py::test_constraints_reject_invalid_role` — inserting `role='HACKER'` raises `IntegrityError`; inserting `discount_pct=25` succeeds.

## 4. Neo4j Graph Schema & Cypher Contracts (Days 1, 6)

Nodes (one label each, keyed by `sql_id` = SQL PK):
- `(:Employee {sql_id, username, full_name, role, department})`
- `(:Customer {sql_id, company_name, tax_id, domain, phone, contact_email})`
- `(:Order {sql_id, order_no, total_amount, discount_pct, order_date, employee_id, customer_id})`
- `(:Component {sql_id, serial_number, type, unit_cost, status, order_id})`
- `(:QAProtocol {sql_id, component_id, inspector_id, duration_sec, pass_fail, ts})`
- `(:RMAClaim {sql_id, claim_date, defect_reason})`
- `(:Address {key})` where `key = normalize_address_key(address)` — shared key helper (see below)
- `(:Phone {key})`, `(:Domain {key})` — normalized identifiers for collusion clustering (spec §6.2 mentions phone/domain in addition to address)

Constraints: `CREATE CONSTRAINT IF NOT EXISTS FOR (n:Employee) REQUIRE n.sql_id IS UNIQUE` (and for every other node label, including `Address.key`, `Phone.key`, `Domain.key`).

Relationships:
```
(:Employee)-[:HANDLED]->(:Order)
(:Order)-[:PLACED_BY]->(:Customer)
(:Customer)-[:LOCATED_AT]->(:Address)
(:Customer)-[:HAS_PHONE]->(:Phone)
(:Customer)-[:USES_DOMAIN]->(:Domain)
(:Employee)-[:INSET {duration_sec, pass_fail, ts}]->(:Component)    # inspector -> component via QAProtocol
(:QAProtocol)-[:INSPECTED_AT {ts}]->(:Component)
(:Component)-[:PART_OF]->(:Order)
(:Component)-[:RETURNED_IN]->(:RMAClaim)
(:Order)-[:HAS_CLAIM]->(:RMAClaim)
(:Employee)-[:SCRAPPED {scrap_log_id, approval_status}]->(:Component)
```

Shared normalization helpers (defined once in `app/services/graph_service.py`, imported by the generator, detector, and router — single source of truth for §6 cross-tool rules):
- `normalize_address_key(address: str) -> str`: unicodedata NFKC, strip, collapse whitespace, lowercase; `Address.key` is this value, and KNIME's `String Manipulation` implements the same steps.
- `ts_to_local_minute_of_day(ts: datetime) -> int`: convert to `zoneinfo.ZoneInfo('Europe/Berlin')`, return `hour*60 + minute`; used for `QAProtocol.minute_of_day` and the rush window.

Graph loader: `graph_service.load_graph(session)` wipes the database (`MATCH (n) DETACH DELETE n`) and bulk-inserts via `UNWIND` batches of 500 in a single transaction; `QAProtocol` nodes are written with `minute_of_day = ts_to_local_minute_of_day(ts)`. `python -m generator.cli seed-graph`.

**Cypher query contracts** (implemented in `app/services/graph_service.py`; all return a list of plain dicts with keys stated):

```cypher
-- Q1 customer_network(depth, min_risk): full neighborhood around customers, for Vis.js
MATCH p = (c:Customer)-[:LOCATED_AT|HAS_PHONE|USES_DOMAIN]->(x)<-[:LOCATED_AT|HAS_PHONE|USES_DOMAIN]-(other:Customer)
WHERE c.sql_id <> other.sql_id
OPTIONAL MATCH (e:Employee)-[:HANDLED]->(:Order)-[:PLACED_BY]->(c)
RETURN DISTINCT c.sql_id AS customer_id, other.sql_id AS other_id, x.key AS shared_key,
       labels(x) AS kind, e.sql_id AS salesperson_id
```
Contract: `list[{customer_id, other_id, shared_key, kind, salesperson_id}]`.

```cypher
-- Q2 known_rings(): customers sharing >=1 identifier AND the same salesperson with max discount > 25
MATCH (e:Employee)-[:HANDLED]->(o:Order)-[:PLACED_BY]->(c:Customer)-[r:LOCATED_AT|HAS_PHONE|USES_DOMAIN]->(x)
WHERE o.discount_pct > 25
WITH e, c, x
MATCH (e)-[:HANDLED]->(:Order)-[:PLACED_BY]->(c2:Customer)-[:LOCATED_AT|HAS_PHONE|USES_DOMAIN]->(x)
WHERE c2.sql_id > c.sql_id
RETURN e.sql_id AS employee_id, e.full_name AS employee_name,
       collect(DISTINCT c.sql_id) AS customers, x.key AS shared_key
```
Contract: `list[{employee_id, employee_name, customers, shared_key}]`.

```cypher
-- Q3 rush_qa_to_rma(max_duration=60, shift_end_min=1020, rush_window_min=15):
-- QA protocols under max_duration_sec performed within the last rush_window_min minutes before local shift end (minutes since midnight, 1020 = 17:00 local), joined to RMA claims on the same component.
-- q.minute_of_day is a precomputed Europe/Berlin local minute (written by the graph loader via ts_to_local_minute_of_day); avoids timezone drift in Cypher.
MATCH (q:QAProtocol)-[:INSPECTED_AT]->(comp:Component)
WHERE q.duration_sec IS NOT NULL AND q.duration_sec < $max_duration
  AND q.minute_of_day IS NOT NULL
  AND q.minute_of_day >= $shift_end_min - $rush_window_min
  AND q.minute_of_day < $shift_end_min
OPTIONAL MATCH (comp)-[:RETURNED_IN]->(r:RMAClaim)
RETURN q.inspector_id AS inspector_id, q.sql_id AS qa_protocol_id, comp.sql_id AS component_id,
       q.duration_sec AS duration_sec, q.minute_of_day AS minute_of_day, r.sql_id IS NOT NULL AS has_rma
```
Contract: `list[{inspector_id, qa_protocol_id, component_id, duration_sec, minute_of_day, has_rma}]`. `QAProtocol` node props therefore include `minute_of_day` (INT, derived from `ts` in Europe/Berlin).

```cypher
-- Q4 order_chain(employee_id, depth=3): Employee->Order->Customer->Address (and Component) for drilldown
MATCH p = (e:Employee {sql_id: $employee_id})-[:HANDLED]->(:Order)-[:PLACED_BY]->(:Customer)-[:LOCATED_AT]->(:Address)
RETURN nodes(p) AS nodes, relationships(p) AS rels
```
Contract: `list[{nodes: [{id,labels,props}], rels: [{type,start,end,props}]}]`; serialized by `graph_service.to_vis_js`.

`app/services/graph_service.py` public API (plus the two normalization helpers above):
- `get_customer_network(driver, min_discount: float = 25.0, depth: int = 2) -> dict` → `{"nodes": [...vis node...], "edges": [...vis edge...]}`; Vis node shape `{id, label, group, title, risk}`; isolated node returns empty nodes list.
- `get_rush_qa_links(driver, max_duration: int = 60, rush_window_min: int = 15) -> list[dict]`
- `get_employee_chain(driver, employee_id: int) -> dict`
- `get_ring_alerts(driver) -> list[dict]`

## 5. Synthetic Data Generator (Days 1–2)

### 5.1 Volumes (per `--scale 1.0`, seed 42)

| Entity | Count | Notes |
|---|---|---|
| users | 1,050 | 900 WORKER, 80 SALES, 40 QA, 25 MANAGER, 5 AUDITOR; ~15 with `employment_type in ('holiday','leave')` |
| departments | 8 | Engineering, Sales, QA, Production, Logistics, Finance, HR, Executive |
| projects | 40 | 10 `unlimited`, 25 `capped`, 5 `internal` |
| time_logs | 5,400 | ~5.1 logs/employee over 60 workdays |
| customers | 600 | 8 planted duplicate clusters |
| orders | 2,100 | 80% normal discount 0–15%, planted outliers |
| components | 3,000 | body/lens/sensor with unit_cost 50–2,500 (sensors highest) |
| qa_protocols | 560 | 1 FAIL per scrapped/RMA-related comp; 300s nominal, planted fast ones |
| rma_claims | 220 | tied to orders + components |
| scrap_logs | 180 | planted unapproved high-value ones |

### 5.2 Noise (always on, from `generator/noise.py`)

- 3% of `qa_protocols.timestamp` NULL; 2% `test_duration_sec` NULL.
- 5% of customers share `contact_email` with another purely by chance (benign duplicates).
- Hours occasionally 0.25–12 with a few clock-out before clock-in rejected at generation time (never generated; constraint `hours_logged > 0` holds).
- Discounts drawn from Beta(2,8) scaled to 0–15% normally.

### 5.3 Planted scenarios (`generator/scenarios.py`, deterministic via seed)

Each scenario returns the ground-truth identifiers and writes them to `data/ground_truth.json` (used by tests):

1. **S1 Moral hazard time tracking:** 6 employees log exactly `8.00` hours every workday for 30+ days with variance 0 (5 of them); 3 of those employees have `employment_type in ('holiday','leave')` overlapping ≥2 logged days; 4 employees log ≥30% of hours to `unlimited` projects while having 0 logs on their department's `capped` project in the same period. Ground truth: `s1_zero_variance_employees`, `s1_leave_overlap_logs`, `s1_unlimited_shifters`.
2. **S2 Sales collusion:** 3 salespersons each own 4 customers that share an identical normalized address (with small spelling variants: `Straße`/`Strasse`, case, trailing whitespace — normalized by `Address.key`) and receive discounts 26–45%. Two clusters also share phone and/or email domain. Ground truth: `s2_rings: [{employee_id, customer_ids, shared_key}]`.
3. **S3 QA calibration rush:** 2 inspectors, 40 QA protocols with `duration_sec` 20–55s, all timestamps 16:40–16:59 local (shift end 17:00), of which 65% of those components later appear in `rma_claims`, vs ~4% baseline RMA rate for normal inspections. Ground truth: `s3_rush_inspectors`, `s3_rush_qa_ids`.
4. **S4 Component scrap leakage:** 22 high-value sensors (`unit_cost >= 800`, `type='sensor'`) with `scrap_logs.approval_status='pending'` and `qa_protocol_id IS NULL` (or only PASS protocols). Ground truth: `s4_orphan_scrap_ids`, `s4_orphan_scrap_ids_without_fk`.

### 5.4 CLI contract (`python -m generator.cli`)

```
generate [--seed 42] [--scale 1.0] [--out data/]   # writes CSV per table + ground_truth.json, prints German summary
export-csv                                         # alias of generate for KNIME input directory data/knime_input/
seed-sql [--replace]                               # loads CSVs into Postgres in FK order
seed-graph                                         # loads CSVs into Neo4j per §4
seed [--seed 42] [--scale 1.0]                     # generate + seed-sql + seed-graph
```
German output example: `Datengenerierung abgeschlossen: 5.400 Zeiteinträge, 4 Betrugsszenarien injiziert.` Errors and `--help` in German; function names/docstrings in English.

- [ ] `tests/test_generator.py::test_deterministic_counts` — same seed twice → identical row counts and identical `ground_truth.json`.
- [ ] `::test_scenarios_present` — all four ground-truth keys non-empty and sizes match §5.3; `::test_sql_constraints_hold` — every generated row passes Pydantic + would pass DB constraints (no discount > 100, no hours ≤ 0).
- [ ] `::test_noise_present` — at least one NULL `qa_protocols.timestamp` and at least one NULL `test_duration_sec`.
- [ ] `python -m generator.cli seed` → prints German summary and exits 0; second run with `seed-sql --replace` and `seed-graph` leaves row counts identical (`SELECT count(*)` unchanged). **Pins Review Focus #3.**
- [ ] `pytest tests/test_seed.py -v` passes, including `test_graph_counts_match_sql` (node count per label == SQL table count) and `test_seed_idempotent`.

## 6. Fraud Detection Engine (Day 6)

All rules are pure SQL/Cypher functions querying DBs; each returns scored findings; thresholds are module constants so tests can pin them.

`app/services/fraud_engine.py`:
- `detect_time_anomalies(session, min_streak_days=30, max_variance=0.0001) -> list[dict]` — per employee, stddev of `hours_logged` over consecutive workdays; variation `0` flagged; plus leave/holiday overlap (`employment_type != 'regular'` and a `time_logs` row on that `work_date`); plus `unlimited` share > 30% with zero `capped` hours. Returns `[{employee_id, employee_name, kind: 'zero_variance'|'leave_overlap'|'unlimited_shift', metrics: {...}, risk: 0..1}]`.
- `detect_discount_collusion(session, graph, min_discount=25.0) -> list[dict]` — calls `graph_service.get_ring_alerts` and SQL check that the shared salesperson's mean discount on cluster customers > 25. Returns `[{employee_id, employee_name, kind: 'collusion_ring', customer_ids, shared_key, avg_discount, risk}]`.
- `detect_qa_rush(session, graph, max_duration=60, rush_window_min=15) -> list[dict]` — joins Q3 result with SQL `rma_claims` to compute `rma_rate_q` vs `rma_rate_baseline`; flags inspector when rush jobs ≥ 5 and `rma_rate_q > 2 * baseline` or rush count ≥ 10. Returns `[{inspector_id, inspector_name, kind: 'qa_rush', rush_jobs, rma_rate, baseline_rate, risk}]`.
- `detect_scrap_leakage(session, min_unit_cost=800) -> list[dict]` — `components c JOIN scrap_logs s ON s.component_id=c.id LEFT JOIN qa_protocols q ON q.id=s.qa_protocol_id WHERE c.type='sensor' AND c.unit_cost >= $1 AND s.approval_status='pending' AND (q.id IS NULL OR q.pass_fail='PASS')`. Returns `[{scrap_log_id, component_id, serial_number, unit_cost, approval_status, kind: 'scrap_leakage', risk}]`.
- `run_all(session, graph) -> dict` — `{"generated_at": iso, "scenarios": {"time": [...], "collusion": [...], "qa_rush": [...], "scrap": [...]}, "summary": {"count", "high_risk", "by_kind"}}`. Risk is 0–1: formula `min(1, raw_signal / saturation)` with the saturation constants documented in module docstring.
- `export_scores_csv(session, graph, path)` — writes `data/fraud_scores.csv` with column `entity_type,entity_id,kind,raw_metric,risk` for KNIME parity check.

- [ ] `tests/test_fraud_engine.py::test_s1_recalls_planted` — every `ground_truth.s1_*` id appears in `detect_time_anomalies` results.
- [ ] `::test_s2_rings_recalled` — each planted ring's `employee_id` in `detect_discount_collusion`.
- [ ] `::test_s3_rush_inspectors` — both planted inspectors found; `rma_rate > 2*baseline`.
- [ ] `::test_s4_orphans` — all 22 planted scrap IDs found; none of the QA=`FAIL`-approved scraps found.
- [ ] `::test_benign_false_positive_below_20pct` — flagged employees < 20% of users. **Pins Review Focus #5.**
- [ ] `::test_risk_bounds` — all `risk` in `[0, 1]`; `::test_null_tolerant` — NULL durations/timestamps don't raise.

## 7. KNIME Prototyping Workflow (Day 3)

Deliverable: `knime/opticam_anomaly_validation.knwf` (XML workflow archive, KNIME 5.x) + `knime/README.md` (English, with German UI labels noted where the KNIME UI is being described).

Pipeline inside the workflow:
1. `CSV Reader` nodes read `data/knime_input/*.csv` (users, time_logs, orders, components, qa_protocols, rma_claims, scrap_logs, projects).
2. Cleaning: `Missing Value` (flag only, not impute), `Row Filter` for null timestamps, `String Manipulation` normalizing addresses (lowercase, `strasse→straße`).
3. Feature engineering:
   - Time: `GroupBy employee_id` + `Aggregation (StdDev, Mean, Count of hours_logged)`.
   - Discounts: `Rule Engine` flag `discount_pct > 25`; `GroupBy` on normalized address + employee_id for cluster count.
   - QA: `Date&Time to String` hour/minute extraction; `Rule Engine` `duration_sec < 60 AND minuteOfDay >= 1000` (16:40) → `is_rush`.
   - Scrap: `Joiner` scrap_logs × components × qa_protocols (LEFT) → `Rule Engine` orphan rule.
4. Scoring: `Rule Engine` assigns 0/1/2 per rule; `Math Formula` sums to `risk_raw`; normalize to `risk_norm = risk_raw / 4`.
5. Export: `CSV Writer` to `data/knime_output/fraud_scores_knime.csv` with columns `entity_type,entity_id,kind,raw_metric,risk` matching `export_scores_csv`.
6. Validation branch: `Python Script` or `Math Formula` node compares KNIME risk vs `fraud_scores.csv` and outputs `max_abs_diff`.

- [ ] Workflow executes headless: `knime -nosplash -application org.knime.product.KNIME_BATCH_APPLICATION -workflowFile=knime/opticam_anomaly_validation.knwf` (if CLI not available, document manual `Execute all` in README and record screenshot). Expected: exit code 0 and `data/knime_output/fraud_scores_knime.csv` with row count ≥ 20.
- [ ] `tests/test_knime_parity.py::test_knime_flags_planted_entities` — the KNIME export (`fraud_scores_knime.csv`) flags at least 90% of planted S1 zero-variance employees and 100% of planted S4 orphan scrap IDs (matched by `entity_id`); skip with clear reason if KNIME output is absent. **Pins Review Focus #5 (dual-tool agreement).**

## 8. Backend Foundations & Auth/RBAC (Day 4)

### 8.1 Modules

- `app/config.py`: `Settings(BaseSettings)` — `database_url`, `neo4j_uri`, `neo4j_user`, `neo4j_password`, `jwt_secret`, `jwt_expire_hours`, `env`. `get_settings()` cached.
- `app/db.py`: `engine`, `SessionLocal`, `get_session()` dependency, `get_neo4j()` yielding driver from `GraphDatabase.driver(...)`; `lifespan` in `main.py` closes driver.
- `app/models.py`: SQLAlchemy 2.0 declarative models matching §3 exactly.
- `app/auth.py`:
  - `hash_password(p: str) -> str`, `verify_password(p, h) -> bool` (bcrypt).
  - `create_access_token(user: User) -> str` (claims `sub`=user id, `username`, `role`, `exp`).
  - `decode_token(token: str) -> TokenClaims | None`.
  - `Role = Literal['WORKER','SALES','QA','MANAGER','AUDITOR']`.
  - Permission matrix constant:
    | Capability | WORKER | SALES | QA | MANAGER | AUDITOR |
    |---|---|---|---|---|---|
    | read own time logs / create own logs | ✓ | ✓ | ✓ | ✓ | ✓ |
    | review time flags (`PATCH /api/time/{id}/review`) | | | | ✓ | ✓ |
    | read orders / customers | ✓ | ✓ | ✓ | ✓ | ✓ |
    | create/update orders | | ✓ | | ✓ | |
    | create QA protocols / scrap logs | | | ✓ | ✓ | |
    | read fraud alerts & graph | | | | ✓ | ✓ |
    | run fraud engine | | | | ✓ | ✓ |
    | read dashboard KPIs | ✓ | ✓ | ✓ | ✓ | ✓ |
    | read dashboard timeseries (`/api/dashboard/timeseries`) | | | | ✓ | ✓ |
  - FastAPI deps: `get_current_user(request) -> User` reads cookie `opticam_token` (or `Authorization: Bearer`); `require_roles(*roles)` factory returns a dependency raising `HTTPException(403, "Zugriff verweigert")`.
- `app/deps.py`: `templates = Jinja2Templates(...)` with `current_user`, `role`, `active_page` context; `get_current_user_optional`.
- `app/main.py`: `create_app()` registers routers; `/healthz` returns `{"status":"ok"}` DB ping.

### 8.2 Auth endpoints (`app/routers/api_auth.py`)

| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| POST | `/api/auth/login` | `{username, password}` | 200 `{user: {id, username, full_name, role}}`, sets HttpOnly `opticam_token` cookie | 401 `{"detail":"Falsche Anmeldedaten"}` |
| POST | `/api/auth/logout` | — | 204, clears cookie | |
| GET | `/api/auth/me` | — | 200 user object | 401 `{"detail":"Nicht angemeldet"}` |

- [ ] `tests/test_auth.py::test_login_sets_cookie` (httpx AsyncClient against app with test DB, seeded test user), `::test_wrong_password_401`, `::test_me_requires_cookie_401`.
- [ ] `tests/test_rbac.py::test_worker_forbidden_orders_patch` → 403; `::test_worker_forbidden_fraud` → 403; `::test_auditor_forbidden_scrap_create` → 403; `::test_unauthenticated_page_redirects_login` → 303 `/login`.
- [ ] `pytest tests/test_auth.py tests/test_rbac.py -v` passes. **Pins Review Focus #1 (and #6 via one shared `get_current_user` dependency).**

## 9. Core Business APIs (Day 5)

All list endpoints paginate with `?page=1&page_size=50` and return `{items: [...], total, page, page_size}`. All models Pydantic v2 in `app/routers/*.py`. Errors in German `detail`.

### 9.1 Time (`app/routers/api_time.py`, service `services/time_tracking.py`)

| Method | Path | Roles | Body / Query | Notes |
|---|---|---|---|---|
| GET | `/api/time` | all | `employee_id?`, `status?`, `from?`, `to?`, `page` | WORKER sees only own logs (enforced in service) |
| POST | `/api/time` | all | `{project_id, work_date, clock_in?, clock_out?, hours_logged}` | employee forced to current user unless MANAGER; 422 `"Ungültige Stundenangabe"` if `hours_logged <= 0` |
| PATCH | `/api/time/{id}/review` | MANAGER, AUDITOR | `{status: 'approved'|'rejected', note?}` | 404 `"Eintrag nicht gefunden"` |
| GET | `/api/time/summary` | MANAGER, AUDITOR | — | `[{employee_id, name, total_hours, avg_hours, stddev, flags}]` |

### 9.2 Sales (`app/routers/api_sales.py`, `services/sales.py`)

| Method | Path | Roles | Body / Query |
|---|---|---|---|
| GET | `/api/orders` | all | `customer_id?`, `employee_id?`, `min_discount?`, `page` → items include `customer_name`, `seller_name` |
| POST | `/api/orders` | SALES, MANAGER | `{customer_id, total_amount, discount_pct, priority_flag?, status?}`; `discount_pct > 25` still allowed (stored) but response includes `flag: "discount_exceeds_limit"` |
| PATCH | `/api/orders/{id}` | SALES, MANAGER | partial; 404 `"Bestellung nicht gefunden"` |
| GET | `/api/customers` | all | `search?` (company_name, tax_id) |
| POST | `/api/customers` | SALES, MANAGER | `{company_name, tax_id, address, contact_email?, phone?, domain?}`; 409 `"Steuernummer existiert bereits"` on duplicate `tax_id` |

### 9.3 QA & Production (`app/routers/api_qa.py`, `services/qa.py`)

| Method | Path | Roles | Body |
|---|---|---|---|
| GET | `/api/qa/protocols` | all | `inspector_id?`, `component_id?`, `pass_fail?`, `page` |
| POST | `/api/qa/protocols` | QA, MANAGER | `{component_id, test_duration_sec, pass_fail, timestamp?}`; inspector = current user; `test_duration_sec` required ≥ 0 |
| GET | `/api/components` | all | `type?`, `status?`, `search?` |
| PATCH | `/api/components/{id}` | QA, MANAGER | `{status}` only |
| POST | `/api/scrap` | QA, MANAGER | `{component_id, reason, qa_protocol_id?}` → creates scrap log, sets `components.status='scrapped'`; when `qa_protocol_id` omitted or pointing to a PASS protocol and the component type is `sensor` with `unit_cost >= 800`, response includes `warning: "Genehmigung erforderlich"` |
| GET | `/api/scrap` | all | `approval_status?` |
| GET | `/api/rma` | all | `component_id?` |

- [ ] `tests/test_api_time.py`: `::test_create_time_log_worker_own` (201), `::test_worker_cannot_create_for_other` (403), `::test_zero_hours_rejected_422`, `::test_review_requires_manager`, `::test_worker_list_scoped_to_self`.
- [ ] `tests/test_api_sales.py`: `::test_create_order_high_discount_flagged_not_rejected` (201 with `flag`), `::test_duplicate_tax_id_409`, `::test_order_list_sorting_and_filter`, `::test_null_contact_email_ok`. **Pins Review Focus #2.**
- [ ] `tests/test_api_qa.py`: `::test_qa_create_sets_inspector`, `::test_scrap_without_qa_warns_for_high_value_sensor`, `::test_component_status_transition_to_scrapped`, `::test_protocol_null_timestamp_accepted_and_listed`.
- [ ] `pytest tests/test_api_*.py -v` passes.

## 10. Fraud & Graph API (Day 6)

### 10.1 `app/routers/api_fraud.py`

| Method | Path | Roles | Response |
|---|---|---|---|
| GET | `/api/fraud/alerts` | MANAGER, AUDITOR | `run_all` output; `?render=summary` returns only `summary` |
| GET | `/api/fraud/alerts/{kind}` | MANAGER, AUDITOR | `kind in {time, collusion, qa_rush, scrap}`; 400 `"Unbekanntes Szenario"` |
| POST | `/api/fraud/run` | MANAGER, AUDITOR | recompute and return `run_all`; 60s cache keyed by `(kind)` with `X-Fraud-Cached: true` header when cached |
| GET | `/api/fraud/export.csv` | AUDITOR, MANAGER | `text/csv` of `fraud_scores.csv` |

### 10.2 `app/routers/api_graph.py`

| Method | Path | Roles | Query | Response |
|---|---|---|---|---|
| GET | `/api/graph/customer-network` | MANAGER, AUDITOR | `min_discount=25`, `depth=2` | `{nodes: [{id,label,group,title,risk}], edges: [{from,to,label,arrows}]}` — **also 200 with `nodes: []` when no clusters** |
| GET | `/api/graph/rush-qa` | MANAGER, AUDITOR | `max_duration=60`, `rush_window_min=15` | `[{inspector_id, ..., has_rma}]` |
| GET | `/api/graph/employee-chain/{employee_id}` | MANAGER, AUDITOR | — | Vis.js graph for one seller |
| GET | `/api/graph/node/{label}/{sql_id}` | MANAGER, AUDITOR | — | `{label, sql_id, props, neighbors: [...]}` ; 404 `"Knoten nicht gefunden"` |

- [ ] `tests/test_graph_service.py::test_normalize_address_key_and_local_minute` — `"  Hauptstrasse 5 "` and `"Hauptstrasse 5"` → same key; `ts_to_local_minute_of_day(16:45 Europe/Berlin)` → `1005`. **Pins Review Focus #6.**
- [ ] `tests/test_graph_service.py::test_customer_network_shape` — every node has `id,label,group`, every edge `from,to`; `::test_isolated_node_returns_empty`; `::test_rush_links_match_ground_truth`; `::test_ring_alerts_match_ground_truth`.
- [ ] `tests/test_api_fraud.py::test_alerts_requires_role` (403 for WORKER), `::test_alerts_contains_all_four_kinds`, `::test_unknown_kind_400`, `::test_export_csv_content_type`.
- [ ] `pytest tests/test_graph_service.py tests/test_api_fraud*.py -v` passes. **Pins Review Focus #4.**

## 11. Frontend (Days 7–10)

No build step. `base.html` loads in `<head>`: Tailwind Play CDN (`https://cdn.tailwindcss.com`), Alpine.js 3 (`https://unpkg.com/alpinejs@3.14.x/dist/cdn.min.js` deferred). Page-specific scripts: Vis.js (`https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js`), ECharts (`https://cdn.jsdelivr.net/npm/echarts@5.5.x/dist/echarts.min.js`).

Shared UI language: German. Example strings: `Anmelden`, `Zeiterfassung`, `Bestellungen`, `Produktion & QA`, `Betrugsmonitor`, `Übersicht`, `Abmelden`, `Risiko-Score`, `Verdächtige Cluster`, `Keine Daten gefunden`.

Design tokens: sidebar slate-900/white text, accent `indigo-600`, anomaly badges `red-600` (high), `amber-500` (medium), `slate-500` (info); card `rounded-xl shadow-sm border border-slate-200`; responsive: sidebar hidden under `md:` with Alpine `x-data="{open:false}"` toggle.

### Day 7 — Base layout, login
- `templates/base.html` (sidebar + header with `user.full_name`, role badge, logout form POST `/api/auth/logout`), `partials/_sidebar.html` (links filtered by role matrix), `partials/_header.html`, `app/static/css/app.css` (minimal: scrollbar, flash), `app/static/js/app.js` (`window.opticam = {fetchJSON(url, opts)}` helper adding same-origin credentials + JSON parsing + German error toast via Alpine store `toast`).
- `templates/login.html`: Alpine form posting to `/api/auth/login`, on 200 `window.location='/dashboard'`, error text shown under form.
- `app/routers/pages.py`: `GET /` → redirect `/dashboard`; `GET /login`; `GET /dashboard`, `/time-tracking`, `/sales-orders`, `/qa-production`, `/fraud-monitor` all require cookie else 303 to `/login` with `?next=`; `GET /logout` → clear cookie redirect `/login`.

### Day 8 — Core module screens
- `templates/time_tracking.html`: table of logs (Alpine `x-data="timeTable()"` in `js/tables.js`), filters `status`, create form for own log, manager-only review buttons `PATCH /api/time/{id}/review`.
- `templates/sales_orders.html`: order list with `min_discount` filter + create modal (customer select loaded from `/api/customers`), badge `Rabatt > 25%`; "Kundennetzwerk" button links to `/fraud-monitor?tab=customers`.
- `templates/qa_production.html`: QA protocol list + create form, component table with status filter, scrap form with warning display on `warning` in response, RMA section joined by component.

### Day 9 — Fraud monitor
- `templates/fraud_monitor.html` + `js/graph.js`: tabs (Alpine `x-data="{tab:'network'}"`): `Netzwerk` (Vis.js network from `/api/graph/customer-network?min_discount=..&depth=..`, slider for `min_discount` 0–50, select depth 1–3, click node → side panel from `/api/graph/node/{label}/{id}`), `QA-Rush` (table + graph from `/api/graph/rush-qa`), `Mitarbeiter-Kette` (seller select + `/api/graph/employee-chain/{id}`), alert cards from `/api/fraud/alerts` grouped by scenario with risk colour badges.
- Vis.js options pinned: `physics: {stabilization: true}`, node groups by label (`Customer` blue, `Employee` orange, `Order` green, `Component` purple, `QAProtocol` red, `RMAClaim` dark red, `Address`/`Phone`/`Domain` grey), `edges: {font: {align:'middle'}}`.

### Day 10 — Dashboard & ECharts
- `templates/dashboard.html` + `js/dashboard.js`: four KPI cards (Mitarbeiter, Offene Bestellungen, QA-Quote, RMA-Anzahl) from `GET /api/dashboard/kpis`; ECharts bar chart "Anomalien je Szenario" from `/api/fraud/alerts?render=summary`; ECharts doughnut "Risikoverteilung" (high/medium/low); ECharts line "Zeiteinträge pro Tag (letzte 30 Tage)" from `/api/dashboard/timeseries`.
- `GET /api/dashboard/kpis` (all roles): `{employees, open_orders, qa_pass_rate, rma_count}`.
- `GET /api/dashboard/timeseries?days=30` (MANAGER, AUDITOR): `[{date, logs, flagged}]`.

- [ ] `tests/test_pages.py`: `::test_login_page_renders_german`, `::test_dashboard_requires_login`, `::test_dashboard_renders_for_logged_in_worker`, `::test_sidebar_hides_fraud_link_for_worker`, `::test_all_pages_200_for_manager` (iterates the five pages).
- [ ] `tests/test_dashboard_api.py::test_kpis_shape`, `::test_timeseries_length_30`.
- [ ] Manual: `uvicorn app.main:app --reload`; log in as each of 5 seeded roles, confirm visible menu matches permission matrix. Screenshot each page into `docs/screenshots/`.

## 12. Days 11–12 — Integration, Hardening, Polish

### Day 11
- `tests/test_e2e_scenarios.py` (full stack, seeded DB + Neo4j): for each scenario, call the corresponding API and assert the planted ground truth IDs are present and benign false-positive rate is bounded. **Pins Review Focus #5 end-to-end.**
- Manual UI edge cases: empty tables show `Keine Daten gefunden`; long company names truncate; graph with 0 clusters shows an empty-state message; 401 from expired cookie on `fetchJSON` redirects to `/login`.
- `pytest -q --cov=app --cov=generator --cov-fail-under=70` passes.
- KNIME README finalized (import steps, input/output file contract, parity result, screenshot `docs/screenshots/knime_workflow.png`).

### Day 12
- `README.md`: overview, architecture diagram (ASCII from spec), quick start (`docker compose up -d`, `cp .env.example .env`, `alembic upgrade head`, `python -m generator.cli seed`, `uvicorn app.main:app`), demo credentials table, KNIME section, test commands, screenshots/GIFs.
- Code cleanup pass: `ruff check .`, remove dead code, confirm English identifiers/docstrings and German UI strings.
- Tag `v0.1.0`; final `docker compose down -v && docker compose up -d && alembic upgrade head && python -m generator.cli seed && pytest -q` green from scratch.

## 13. Verification & Test Commands Cheat-Sheet

```bash
docker compose up -d && docker compose ps                     # infra healthy
alembic upgrade head                                          # schema
python -m generator.cli seed --seed 42                        # data + graph
pytest -q                                                     # unit/integration
pytest tests/test_rbac.py -v                                  # permissions
pytest tests/test_fraud_engine.py tests/test_graph_service.py # detectors
pytest tests/test_e2e_scenarios.py -v                         # 4 scenarios
ruff check .                                                  # lint
alembic downgrade base && alembic upgrade head                # migration reversibility
```

Test DB: `conftest.py` creates `opticam_test` schema via `alembic upgrade head` per session and truncates tables per test; Neo4j tests use label/write to a `test`-prefixed property or wipe after session (documented in `conftest.py` docstring). Tests that need Docker are skipped with `pytest.mark.integration` when `docker compose ps` shows services down.

## 14. Day-by-Day Task → Deliverable Map

| Day | Tasks in this plan | Done when |
|---|---|---|
| 1 | §2 infra, §3 schema, §4 graph schema, §5.1–5.4 generator skeleton | `docker compose up` healthy; `alembic upgrade head` OK; `python -m generator.cli generate` writes CSVs |
| 2 | §5.2 noise, §5.3 scenarios, §5.4 seed | `python -m generator.cli seed` idempotent; `test_generator.py` + `test_seed.py` green |
| 3 | §7 KNIME | `.knwf` runs; `data/knime_output/fraud_scores_knime.csv` produced; README drafted |
| 4 | §8 config/db/auth/RBAC | `test_auth.py`, `test_rbac.py` green |
| 5 | §9 time/sales/qa APIs | `test_api_time.py`, `test_api_sales.py`, `test_api_qa.py` green |
| 6 | §6 fraud engine, §4 graph service, §10 fraud/graph APIs | `test_fraud_engine.py`, `test_graph_service.py`, `test_api_fraud*.py` green; `test_knime_parity.py` green or skipped with documented reason |
| 7 | §11 base layout, login | `test_pages.py` base cases green; login works in browser |
| 8 | §11 time/sales/qa screens | each page loads real data, create/review actions work |
| 9 | §11 fraud monitor | Vis.js network with sliders renders planted ring; tabs work |
| 10 | §11 dashboard ECharts | KPI + 3 charts render from endpoints |
| 11 | §12 integration + polish | `test_e2e_scenarios.py` green; KNIME README; coverage ≥ 70% |
| 12 | §12 README, cleanup, tag | from-scratch command sequence green; `v0.1.0` tagged |

## 15. Scope Cut-Lines (binding)

Apply in this order if behind schedule; **do not slip Day 12**. Each cut is designed to leave a coherent demo working.

**Trigger: end of Day 7 behind** (skip immediately, no discussion):
1. Drop `POST /api/fraud/run` and caching (`X-Fraud-Cached`); `GET /api/fraud/alerts` computes live.
2. Drop the `Mitarbeiter-Kette` tab and `/api/graph/employee-chain/{id}`.
3. Drop `/api/dashboard/timeseries` and the line chart; dashboard keeps KPI cards + 2 ECharts charts fed by `/api/fraud/alerts?render=summary`.

**Trigger: end of Day 8 behind**:
4. Reduce `tests/test_e2e_scenarios.py` to a single test covering all four ground truths via one `GET /api/fraud/alerts` call.
5. Replace the KNIME headless batch step with a documented manual run; keep `test_knime_parity.py` (it is skipped when output is absent) and the README screenshot requirement.
6. Drop the `Netzwerk` depth slider (fix `depth=2`); keep the `min_discount` slider (the spec explicitly requires a risk slider).

**Trigger: end of Day 9 behind**:
7. Drop the QA-Rush tab; render rush-QA results as a plain table inside the `Netzwerk` tab instead of a graph.
8. Drop the `Chip`-level noise variants (address spelling variants) from Scenario 2; keep exact-match clusters.
9. Drop the "risk distribution doughnut" chart; keep the scenario bar chart.

**Never cut (minimum viable deliverable):** PostgreSQL + Neo4j via Compose, Alembic schema, seeded 4 scenarios with `ground_truth.json`, login + RBAC 403 tests, all four business API groups + one list/create view each, `GET /api/fraud/alerts` returning all four kinds, Vis.js customer network on `fraud_monitor.html`, `dashboard.html` KPI cards + one ECharts chart, README quick start.

## 16. Open Risks & Assumptions

1. **PostgreSQL-only decision** resolves the spec's "SQLite/PostgreSQL" wording; any existing expectation of a zero-docker, SQLite-only demo run is now unsupported (mitigation: `docker compose up` is one command and required by spec §8).
2. **KNIME headless execution availability** on the developer machine is unverified; the plan assumes `knime` CLI is optional and the parity test degrades to skip when the output CSV is missing. If no KNIME installation exists, Day 3 produces the `.knwf` file and a documented manual run, and the parity assertion is only exercised when the file is present.
3. **Neo4j community + APOC** plugin availability through `NEO4J_PLUGINS` requires network at first container start; fallback is to remove the APOC plugin and rely on pure Cypher (all queries here are pure Cypher).
4. **Scale/performance** is assumed adequate at the spec volumes (≈13k relational rows, ≈9k graph nodes); Neo4j queries Q1/Q2 are unindexed beyond the unique constraints — acceptable at this size. If demo machines are slow, lower `--scale 0.5` (counts in expected tests must use `ground_truth.json` sizes, not hardcoded numbers).
5. **JWT cookie + server-rendered pages** has no CSRF token on state-changing forms; acceptable for a local demo but any public exposure requires CSRF protection (explicitly out of scope for the 12 days).
6. **`passlib[bcrypt]`** has a known incompatibility with `bcrypt>=4.1` noise; pin `bcrypt<4.1` or use `pwdlib[argon2]` if install warnings block setup.
7. **Tailwind Play CDN** is not intended for production; accepted per spec anti-goal (no build tooling).
8. **Fraud risk-score formulas are illustrative**: `risk = min(1, raw_signal / saturation)` with constants chosen in Task §6; the detailed specification of the formulas is the threshold constants and ground-truth recall tests, not the exact numeric risk value.
9. **Timezone assumption:** QA rush detection uses local Europe/Berlin wall-clock time. The graph loader derives `QAProtocol.minute_of_day` with a single helper `ts_to_local_minute_of_day(ts)` (zoneinfo `Europe/Berlin`); the SQL detector and the KNIME workflow use the same conversion. If the demo runs outside Europe/Berlin, only that helper changes.
