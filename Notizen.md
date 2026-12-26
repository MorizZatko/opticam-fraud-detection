Alle SQL Tabellen (Logik):

- departments
    - id -> PK
    - name -> String, Unique, not nullable

- users
    - id -> PK
    - department_id -> int/none, FK -> departments.id
    - role -> str, not nullable
    - employment_type -> str, not nullable, default="regular
    - Constraint -> Checkt Rollen (WORKER/SALES/QA/MANAGER/AUDITOR) name="ck_users_role"

- projects
    - id -> PK
    - project_name -> str, not nullable
    - budget_type -> str, not nullable, CheckConstraint (CAPPED, UNLIMITED, INTERNAL) name="ck_projects_budget_type"
    - budget_amount -> int, nullable
    - created_at -> DateTime, not nullable
    - start_date -> Date, nullable
    - end_date -> Date, nullable
    - paused -> Bool, default=0
    - primary_employee_id -> int/None FK -> users.id
    - customer_id -> int, nullable, FK -> customers.id, ondelete set null

- time_logs
    - id -> PK
    - employee_id -> int, not nullable, FK -> users.id, ondelete restrict, unique constraint employee_id und work_date
    - work_date -> Date, not nullable
    - start_time -> Time, nullable
    - end_time -> Time, nullable
    - reported_sick -> Bool, default=0 (1=sick), not nullable
    - on_vacation -> Bool, default=0 (1=on_vacation)

- customers
    - id -> PK
    - customer_name -> str, not nullable
    - customer_email -> str, not nullable, unique
    - customer_phone -> str, nullable       
    - sales_partner_id -> int, nullable, Fk -> users.id, ondelete=SET NULL
    - customer_since -> Date, not nullable
    - customer_infos -> text, nullable

- customer_addresses
    - id -> PK, FK -> customers.id ondelete=CASCADE
    - country -> str, not nullable
    - region -> str, not nullable
    - postal_code -> str, not nullable
    - street -> str, not nullable
    - building -> str, not nullable
    - additional -> str, nullable

- orders
    - id -> PK
    - customer_id -> int, not nullable, FK -> customers.id, ondelete=RESTRICT
    - employee_id -> int, nullable, FK -> users.id, ondelete=SET NULL
    - component_id -> int, not nullable, FK -> components.id, ondelete=RESTRICT
    - components_count -> int, not nullable, CheckConstraint >0
    - total_price -> Numeric(12, 2), not nullable
    - discount -> Numeric(5, 2), not nullable, default=0, CheckConstraint (0 <= discount <= 100)
    - ordered_at -> TIMESTAMPTZ, not nullable

- components
    - id -> PK
    - sku -> str, not nullable, unique
    - name -> str, not nullable
    - category -> str, not nullable
    - unit_cost -> Numeric(12, 2), not nullable
    - manufactured_at -> TIMESTAMPTZ, not nullable

- qa_protocols
    - id -> PK
    - components_id -> int, not nullable, FK -> components.id, ondelete=RESTRICT
    - inspector_id -> int, not nullable, FK -> users.id, ondelete=RESTRICT
    - timestamp -> TIMESTAMPTZ, not nullable
    - pass_fail -> str, not nullable, CheckConstraint (PASS, FAIL) name="ck_qa_pass_fail"
    - notes -> text, nullable

- rma_claims
    - id -> PK
    - component_id -> int, not nullable, FK -> components.id, ondelete=RESTRICT
    - customer_id -> int, nullable, FK -> customers.id, ondelete=SET NULL
    - order_id -> int, nullable, FK -> orders.id, ondelete=SET NULL
    - reported_at -> TIMESTAMPTZ, not nullable
    - reason -> Text, not nullable
    - status -> str, not nullable, default=OPEN, CheckConstraint (OPEN, IN REVIEW, RESOLVED, REJECTED) name="ck_rma_status" 

- scrap_logs
    - id -> PK
    - component_id -> int, not nullable, FK -> components.id, ondelete=RESTRICT
    - logged_by_id -> int, nullable, FK -> users.id, ondelete=SET NULL
    - quantity -> int, not nullable, CheckConstraint (>0)
    - reason -> text, not nullable
    - logged_at -> TIMESTAMPTZ, not nullable

Geplante Indizes:
- time_logs (employee_id, work_date)
- orders (employee_id, ordered_at)
- orders (customer_id)
- qa_protocols (inspector_id, timestamp)
- qa_protocols (component_id)
- scrap_logs (component_id)
- rma_claims (component_id)


--- Tag 1 offen:
Agent:
 Rückabwicklung abgeschlossen ✅

 Alles ist wieder auf dem Stand vom Session-Beginn.

 Wiederhergestellt / entfernt

 ┌────┬──────────────────────────────────────────────────────────────────────────────┬──────────────────────────────────────────────────────────┐
 │ #  │ Aktion                                                                       │ Ergebnis                                                 │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 1  │ app/services/, generator/, tests/, data/, .env, .ruff_cache/, .pytest_cache/ │ entfernt (gab's vorher nicht)                            │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 2  │ docker-compose.yml                                                           │ wieder ports: ["5432:5432"]                              │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 3  │ .gitignore                                                                   │ wieder exakt 4 Zeilen                                    │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 4  │ .env.example                                                                 │ POSTGRES_HOST_PORT-Block entfernt                        │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 5  │ alembic/env.py                                                               │ Original-Importe + try/except Exception                  │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 6  │ alembic/versions/0001_initial.py                                             │ gelöscht                                                 │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 7  │ 8ec7cd505069_initial.py + a01d4dcc4163_add_name_fields_to_users.py           │ wiederhergestellt                                        │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 8  │ app/models.py                                                                │ Original-Notizen-Schema (11 Tabellen)                    │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 9  │ migrations/                                                                  │ leerer Ordner wieder da                                  │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 10 │ Postgres-DB opticam                                                          │ leer (DROP SCHEMA public CASCADE), opticam_test gelöscht │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 11 │ Neo4j                                                                        │ 0 Nodes, 0 Constraints                                   │
 ├────┼──────────────────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
 │ 12 │ Container                                                                    │ neu erstellt, 5432/tcp unveröffentlicht (wie vorher)     │
 └────┴──────────────────────────────────────────────────────────────────────────────┴──────────────────────────────────────────────────────────┘

 Verifikation

 - import app.models → ['components', 'customer_address', 'customers', 'departments', 'orders', 'projects', 'qa_protocol', 'rma_claims', 'scrap_logs', 'time_logs', 'users'] ✅
 - alembic heads → a01d4dcc4163 (head) ✅
 - import generator → ModuleNotFoundError ✅
 - pytest → no tests collected ✅
 - docker compose ps → beide healthy ✅

 Zwei ehrliche Einschränkungen

 1. models.py und die Migrationen sind aus dem Session-Verlauf rekonstruiert, nicht aus einer Sicherung (es gibt kein Git). Ich habe sie wortgetreu aus meinen Reads oben zurückgeschrieben — aber inhaltlich rekonstruiert. Ein Vergleich mit einem Backup deinerseits wäre
    sinnvoll, falls du eins hast.
 2. Der Postgres-Container wurde neu erstellt (Volume neu, war aber leer). Der Port 5432 bleibt von deinem nativen PostgreSQL 19 belegt, deshalb ist der Container von Windows aus nicht erreichbar — genau wie am Anfang. Wenn du später wieder mit Docker arbeiten willst,
    ist das der Knackpunkt, den wir gemeinsam lösen sollten.

 ────────────────────────────────────────────────────────────────────────────────

 Bereit für den geführten Neuaufbau

 Du möchtest Tag 1 selbst mitgehen. Vorschlag für die Reihenfolge — wir nehmen uns einen Schritt nach dem anderen, ich erkläre jeweils warum und du entscheidest:

 1. Port/Env-Problem lösen (Voraussetzung, sonst kein alembic upgrade) — hier gibt's echte Optionen: natives PG 19 nutzen, Port ändern, oder Container auf anderen Port.
 2. §3 Schema-Entscheidung: Notizen.md-Schema behalten oder auf plan.md §3 wechseln? (Das ist die Weiche, die vorher alles ausgelöst hat — bitte bewusst entscheiden.)
 3. 0001_initial Migration
 4. tests/test_schema.py
 5. §4 graph_service + Normalisierungs-Helper
 6. §5 Generator-Skeleton + CLI

 Womit willst du anfangen — und soll ich bei jedem Schritt erst erklären und auf dein OK warten, bevor ich Dateien schreibe?

---
Befehl zum Migrieren:
 ```bat
   C:\Users\moriz\AppData\Local\pypoetry\Cache\virtualenvs\opticam-1TJDgBS0-py3.11\Scripts\activate
   alembic upgrade head
 ```

In deiner Poetry/VENV-Shell, aus dem Projektordner:

 ```bat
   pytest              # läuft gegen opticam_test, migriert automatisch beim Start
   pytest -v
 ```
---

## Nach §8 einplanen: Generator-Realism-Fix (aus pgAdmin-Review)

Beobachtet am 8d-Stand in pgAdmin (echte Lücken in generator/core.py):

1. **customers.phone / contact_email / domain**: aktuell fast alle NULL. Soll: realistisch
   füllen; §5.2 verlangt 5% benigne contact_email-Duplikate (rein zufällig).
2. **time_logs.clock_in / clock_out**: aktuell alle NULL trotz hours_logged. Soll: Zeiten
   erzeugen, hours_logged daraus konsistent ableiten, "clock-out before clock-in" nie.
3. **orders.priority_flag**: aktuell alle False. Soll: optional Mix (~10-15% True), nicht kritisch.
4. **components.order_id**: aktuell zufaellig, auch fuer status='stock'. Soll: stock -> NULL,
   installed/scrapped -> order_id gesetzt (Semantik: Bauteil in Auftrag verbaut).

Vorgehen: eigener TDD-Block ("Generator-Realism"), Tests zuerst:
- test_time_logs_have_times
- test_customers_have_contact_info
- test_stock_components_have_no_order
- (optional) test_priority_flag_mix
Erst NACH Abschluss von §8 (Auth/RBAC).
