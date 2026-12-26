# Design Specification: OptiCam Precision - End-to-End Enterprise & Fraud Management System

**System Name:** OptiCam Precision Management & Anomaly Suite  
**Target Domain:** Fictional High-End Camera & Optics Manufacturer  
**Architectural Pattern:** Hybrid Web App (FastAPI + Jinja2 + Tailwind CSS + Alpine.js) with Dual Storage (SQLite/PostgreSQL + Neo4j)  
**Timeline:** 12-Day Implementation Plan  

---

## 1. Intent & Context
OptiCam Precision is a specialized manufacturer of high-end camera bodies, sensors, and optical lenses. The goal of this project is to build an end-to-end management application that combines standard ERP operations (employees, time tracking, sales orders, production/QA, component inventory) with advanced graph-based network analysis and statistical anomaly detection on deliberately noisy, realistic synthetic data.

The system showcases:
- **Data Engineering & Generation:** Generating complex, realistic, noisy synthetic relational and graph data containing embedded game-theoretic fraud scenarios.
- **KNIME Prototyping:** Prototyping ETL pipelines, data cleaning, and initial anomaly detection scoring rules in KNIME.
- **Hybrid Data Architecture:** SQL (relational business records) + Neo4j (graph relationships for entity resolution, collusion detection, and component lineage).
- **Modern Fullstack Web Application:** Responsive, polished enterprise UI serving real-time analytics, user authentication, interactive graph visualizations, and audit workflows.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- **Full Business Lifecycle:** Management modules for Employee Time Tracking, Sales Orders & Customers, Production Calibration/QA, and Component Scrap Management.
- **Role-Based Access Control (RBAC):** Distinct login views for regular employees (workers/sales), QA inspectors, managers, and fraud analysts.
- **Synthetic Data Generator:** Python CLI script (`Faker`, `NumPy`, `Pandas`) to seed SQLite/Postgres and Neo4j with noise (missing fields, timing anomalies, subtle fraud patterns).
- **KNIME Workflow:** A documented KNIME workflow (`.knwf`) demonstrating data ingestion, feature engineering, and outlier detection rule validation.
- **Embedded Fraud Scenarios:** Detect 4 distinct game-theoretic anomaly patterns across time tracking, sales discounts, QA calibration rush, and component scrap.
- **Interactive Graph UI:** Browser-based graph visualization using `Vis.js` to explore relationships (`Employee -> Order -> Customer -> Address` and `Sensor/Lens -> QA Protocol -> RMA Claim`).

### Non-Goals
- Full accounting/financial ledger integration (outside scope for 12 days).
- Production deployment on Kubernetes/AWS (local Docker Compose setup is sufficient).
- Real-time video/camera streaming integration.

### Anti-Goals
- Over-engineering frontend build tools (no Webpack/React/Vite dependencies; leverage CDN Tailwind + Alpine.js for maximum speed and simplicity).
- Purely synthetic mock displays without functional backend queries (all charts and graph nodes must query real database endpoints).

---

## 3. Constraints
- **Timeframe:** 12 calendar days maximum.
- **Stack Constraints:** Python 3.10+, FastAPI, SQLite/Postgres, Neo4j, Jinja2, Tailwind CSS (via CDN or CLI), Alpine.js, Vis.js, ECharts, KNIME Analytics Platform.
- **Data Integrity:** Database schemas must enforce relational constraints while remaining tolerant of synthetic anomalies.

---

## 4. Architectural Approaches & Decision Rationale

### Evaluated Alternatives
1. **Approach 1 (FastAPI + Streamlit):** Extremely fast for data science UI, but lacks authentic multi-role enterprise web application routing/forms.
2. **Approach 2 (FastAPI + React SPA):** Highly flexible frontend, but setup overhead (Vite, React Router, Redux/Zustand, Tailwind React components) risks exceeding the 12-day timeframe.
3. **Approach 3 (FastAPI + Jinja2 + Tailwind CSS + Alpine.js) [CHOSEN]:** Combines real server-side rendered Web App feel, clean REST APIs, lightweight reactivity, and zero frontend build complexity. Vis.js & ECharts integrate seamlessly into Jinja templates.

---

## 5. System Architecture & Components

```
┌────────────────────────────────────────────────────────────────────────┐
│                        Synthetic Data Generator                        │
│                 (Python: Faker, Pandas, NumPy, Pydantic)              │
└───────────────────┬────────────────────────────────┬───────────────────┘
                    │                                │
                    ▼                                ▼
       ┌─────────────────────────┐      ┌──────────────────────────┐
       │   KNIME Analytics ETL   │      │  Hybrid Data Storage     │
       │  (Prototyping & Scoring)│      │  - SQLite / Postgres     │
       └─────────────────────────┘      │  - Neo4j Graph DB        │
                                        └────────────┬─────────────┘
                                                     │
                                                     ▼
                                        ┌──────────────────────────┐
                                        │      FastAPI Backend     │
                                        │ (Auth, RBAC, REST API,   │
                                        │  Cypher & SQL Services)  │
                                        └────────────┬─────────────┘
                                                     │
                                                     ▼
                                        ┌──────────────────────────┐
                                        │  Frontend (Jinja Templates│
                                        │   Tailwind + Alpine.js   │
                                        │   Vis.js + ECharts UI)   │
                                        └──────────────────────────┘
```

### Component Details

#### 1. Synthetic Data Generator (`generator/`)
Generates 1,000+ employees, 5,000+ time logs, 2,000+ sales orders, 3,000+ production components, 500+ QA records, and 200+ RMA claims. Inject deliberate noise (e.g., missing QA timestamps, duplicated customer emails, padded hours).

#### 2. KNIME Prototyping Workflow (`knime/`)
- Ingests raw CSV exports from the data generator.
- Performs data cleaning (imputing/flagging missing values).
- Builds anomaly detection logic (e.g., standard deviation of QA duration per shift, discount rate outlier scoring).
- Exports scored CSV / SQL tables for verification against FastAPI algorithms.

#### 3. Database Layer
- **Relational DB (SQLite/PostgreSQL):**
  - `users` (id, username, password_hash, role, department_id)
  - `departments` (id, name, manager_id)
  - `time_logs` (id, employee_id, project_id, clock_in, clock_out, hours_logged, status)
  - `customers` (id, company_name, tax_id, address, contact_email)
  - `orders` (id, customer_id, employee_id, total_amount, discount_pct, priority_flag, status)
  - `components` (id, serial_number, type [body/lens/sensor], status [stock/installed/scrapped])
  - `qa_protocols` (id, component_id, inspector_id, test_duration_sec, pass_fail, timestamp)
  - `rma_claims` (id, order_id, component_id, claim_date, defect_reason)
  - `scrap_logs` (id, component_id, employee_id, reason, approval_status)

- **Neo4j Graph Schema:**
  - Nodes: `(:Employee)`, `(:Customer)`, `(:Order)`, `(:Component)`, `(:QAProtocol)`, `(:Address)`
  - Relationships:
    - `(:Employee)-[:HANDLED]->(:Order)-[:PLACED_BY]->(:Customer)`
    - `(:Customer)-[:SHARES_ADDRESS]->(:Address)`
    - `(:Employee)-[:INSPECTED {duration_sec}]->(:Component)`
    - `(:Component)-[:PART_OF]->(:Order)`
    - `(:Component)-[:RETURNED_IN]->(:RMAClaim)`

#### 4. FastAPI Backend Services (`app/`)
- `auth.py`: JWT-based login, role permissions (`WORKER`, `SALES`, `QA`, `MANAGER`, `AUDITOR`).
- `services/time_tracking.py`: CRUD & anomaly checks for time logs.
- `services/sales.py`: Order creation, discount limits, customer collusion checks.
- `services/qa.py`: Inspection logging, rush-job detection.
- `services/fraud_engine.py`: SQL + Cypher queries for scoring anomalies.
- `services/graph_service.py`: Neo4j driver queries returning JSON for Vis.js rendering.

#### 5. Frontend & Visual UI (`app/templates/` & `app/static/`)
- Dashboard Layout (Sidebar navigation, header with user avatar & role badge).
- Pages:
  1. `login.html`: Authenticated portal.
  2. `dashboard.html`: Key business KPIs + Anomaly alert summary cards (ECharts).
  3. `time_tracking.html`: Employee time booking & Manager flag review.
  4. `sales_orders.html`: Sales management & customer network investigation.
  5. `qa_production.html`: Inspection logs, component status, and RMA drilldown.
  6. `fraud_monitor.html`: Interactive Neo4j graph explorer (Vis.js) with risk filter controls (Slider for risk score, graph depth).

---

## 6. Embedded Fraud & Anomaly Scenarios

1. **Moral Hazard in Time Tracking:**
   - *Pattern:* Employees logging exactly 8.00 hours every day without variance, or shifting hours to "unlimited budget" projects while absent.
   - *Detection:* Statistical variance check ($\sigma^2 \approx 0$) + cross-referencing holiday/leave logs.

2. **Sales Collusion & Hidden Customer Clusters:**
   - *Pattern:* A sales representative granting unusually high discounts (>25%) to distinct customer entities that share identical physical addresses, phone numbers, or domain names in Neo4j.
   - *Detection:* Cypher graph query finding `(:Customer)-[:LOCATED_AT]->(:Address)<-[:LOCATED_AT]-(:Customer)` connected to the same employee.

3. **QA Calibration Rush vs. Subsequent RMA Defects:**
   - *Pattern:* QA inspectors shortening inspection times (e.g. 45s instead of standard 300s) right before shift ends (e.g., 16:45 - 17:00), leading to higher downstream RMA failure rates.
   - *Detection:* Time-of-day correlation analysis + Neo4j path from `(:QAProtocol {duration < 60s})` to `(:RMAClaim)`.

4. **Component Scrap / Inventory Leakage:**
   - *Pattern:* High-value optical sensors marked as "Scrapped" without an accompanying failed QA protocol or manager approval.
   - *Detection:* SQL orphan check (`scrap_logs` lacking valid `qa_protocol` ID where `pass_fail == 'FAIL'`).

---

## 7. 12-Day Implementation Roadmap

| Day | Focus Area | Deliverables |
|:---|:---|:---|
| **Day 1** | Setup & Generator | Repository structure, DB schemas (SQL + Neo4j Docker), Python Data Generator CLI. |
| **Day 2** | Synthetic Data & Scenarios | Inject the 4 game-theoretic fraud scenarios into the data generator. Seed databases. |
| **Day 3** | KNIME Prototyping | Build KNIME workflow (`.knwf`), run data cleanup & rule-based outlier scoring. Document flow. |
| **Day 4** | Backend Foundations | FastAPI app structure, SQLAlchemy models, database connections, Auth & JWT RBAC middleware. |
| **Day 5** | Core Business APIs | CRUD endpoints for Time Logs, Orders, QA Protocols, and Scrap Logs. |
| **Day 6** | Fraud & Graph Engine | FastAPI Cypher integration (Neo4j driver) + SQL risk scoring endpoints. |
| **Day 7** | Frontend Layout & Base UI | Jinja2 base templates, Tailwind CSS integration, Alpine.js store/components, Login screen. |
| **Day 8** | Core Module Screens | Time Tracking UI, Sales Order UI, Production/QA UI. |
| **Day 9** | Fraud Monitor UI | `fraud_monitor.html` with Vis.js graph network explorer & risk sliders. |
| **Day 10** | Analytics & ECharts | `dashboard.html` with ECharts anomaly metrics, risk score distributions, and department alerts. |
| **Day 11** | End-to-End Integration | Testing scenarios, fixing UI edge cases, polishing CSS styling, KNIME workflow documentation. |
| **Day 12** | Review & Portfolio Polish | Finalizing README.md, capturing screenshots/GIFs, writing setup instructions, code cleanup. |

---

## 8. Builder Checklist & Verification Calls
- [x] All 4 fraud scenarios clearly defined and queryable via SQL / Cypher.
- [x] KNIME workflow scope bounded to prototyping & validation without blocking FastAPI runtime.
- [x] Frontend stack requires no npm/build pipelines (pure Tailwind CDN / CLI + Alpine.js + Vis.js + ECharts).
- [x] Dual-database setup containerized via `docker-compose.yml` for 1-command startup.
