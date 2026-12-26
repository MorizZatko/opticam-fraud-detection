"""Pydantic row schemas for the synthetic data generator (plan section 5).

Every model mirrors one SQL table in ``app.models``, including its
``CHECK`` constraints (expressed as ``Literal`` enums and field
validators). Rows are validated here so a malformed generated row fails
fast in Python before it is ever written to PostgreSQL - this is the
"passes Pydantic + would pass DB constraints" contract from plan 5.4.

``extra="forbid"`` turns a typo in a column name (e.g. ``duration_sec``
instead of ``test_duration_sec``) into an immediate error, which keeps
the generator, the CSV export and the DB schema from drifting apart.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Row(BaseModel):
    """Base for all generated rows: strict, forbidding unknown fields."""

    model_config = ConfigDict(extra="forbid")

    id: int


class DepartmentRow(Row):
    name: str


class UserRow(Row):
    username: str
    password_hash: str
    role: Literal["WORKER", "SALES", "QA", "MANAGER", "AUDITOR"]
    department_id: int | None = None
    full_name: str
    email: str
    is_active: bool = True
    employment_type: Literal["regular", "holiday", "leave"] = "regular"


class ProjectRow(Row):
    name: str
    budget_type: Literal["capped", "unlimited", "internal"]
    department_id: int | None = None


class TimeLogRow(Row):
    employee_id: int
    project_id: int
    work_date: date
    clock_in: datetime | None = None
    clock_out: datetime | None = None
    hours_logged: Decimal = Field(gt=0)
    status: Literal["submitted", "flagged", "approved", "rejected"] = "submitted"


class CustomerRow(Row):
    company_name: str
    tax_id: str
    address: str
    phone: str | None = None
    contact_email: str | None = None
    domain: str | None = None


class OrderRow(Row):
    order_no: str
    customer_id: int
    employee_id: int
    order_date: date
    total_amount: Decimal = Field(ge=0)
    discount_pct: Decimal = Field(ge=0, le=100)
    priority_flag: bool = False
    status: Literal["open", "shipped", "returned", "cancelled"] = "open"


class ComponentRow(Row):
    serial_number: str
    type: Literal["body", "lens", "sensor"]
    unit_cost: Decimal = Field(ge=0)
    status: Literal["stock", "installed", "scrapped"] = "stock"
    order_id: int | None = None


class QAProtocolRow(Row):
    component_id: int
    inspector_id: int
    test_duration_sec: int | None = Field(default=None, ge=0)
    pass_fail: Literal["PASS", "FAIL"]
    timestamp: datetime | None = None


class RMAClaimRow(Row):
    order_id: int
    component_id: int
    claim_date: date
    defect_reason: str


class ScrapLogRow(Row):
    component_id: int
    employee_id: int
    scrap_date: date
    reason: str
    approval_status: Literal["pending", "approved", "rejected"] = "pending"
    qa_protocol_id: int | None = None
