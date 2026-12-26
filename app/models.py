"""SQLAlchemy 2.0 models for the OptiCam management suite.

The schema mirrors the implementation plan (§3). Business tables enforce
referential integrity and enum/value checks, while anomaly-bearing fields
stay nullable or unbounded so deliberately noisy generator output can be
stored and later detected:

* ``qa_protocols.timestamp`` / ``test_duration_sec`` are nullable (missing data).
* ``customers.contact_email`` is NOT unique (chance duplicates are an anomaly).
* ``time_logs.hours_logged`` only requires ``> 0`` so absurd values in
  ``0.25 .. 12`` are storable.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base shared by every ORM model."""


# Primary keys use BigInteger columns backed by the default implicit sequence.
# ``BigInteger`` on SQLite is not autoincrementing, so the PK is declared with
# an explicit sequence-friendly default through ``Identity``-like behaviour of
# PostgreSQL. SQLite is not a supported runtime database (see plan §Global).
_Id = BigInteger().with_variant(Integer, "sqlite")


class Department(Base):
    """Organisational unit; managers are ``users`` with a ``department_id``."""

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)


class User(Base):
    """Employee / portal account."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('WORKER', 'SALES', 'QA', 'MANAGER', 'AUDITOR')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "employment_type IN ('regular', 'holiday', 'leave')",
            name="ck_users_employment_type",
        ),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    employment_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="regular", server_default="regular"
    )


class Project(Base):
    """Project a time log can be booked on."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "budget_type IN ('capped', 'unlimited', 'internal')",
            name="ck_projects_budget_type",
        ),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    budget_type: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )


class TimeLog(Base):
    """Reported working time of one employee on one project and day."""

    __tablename__ = "time_logs"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "project_id", "work_date", name="uq_time_logs_emp_proj_date"
        ),
        CheckConstraint("hours_logged > 0", name="ck_time_logs_hours_positive"),
        CheckConstraint(
            "status IN ('submitted', 'flagged', 'approved', 'rejected')",
            name="ck_time_logs_status",
        ),
        Index("ix_time_logs_employee_work_date", "employee_id", "work_date"),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id"), nullable=False
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    clock_in: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    clock_out: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    hours_logged: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="submitted", server_default="submitted"
    )


class Customer(Base):
    """Business customer. ``contact_email`` is intentionally not unique."""

    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    company_name: Mapped[str] = mapped_column(Text, nullable=False)
    tax_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(Text, nullable=True)


class Order(Base):
    """Sales order placed by a customer and handled by a salesperson."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_orders_total_amount"),
        CheckConstraint(
            "discount_pct BETWEEN 0 AND 100", name="ck_orders_discount_pct"
        ),
        CheckConstraint(
            "status IN ('open', 'shipped', 'returned', 'cancelled')",
            name="ck_orders_status",
        ),
        Index("ix_orders_employee_order_date", "employee_id", "order_date"),
        Index("ix_orders_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    order_no: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=0, server_default="0"
    )
    priority_flag: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="open", server_default="open"
    )


class Component(Base):
    """Manufactured component that can be installed, scrapped or inspected."""

    __tablename__ = "components"
    __table_args__ = (
        CheckConstraint(
            "type IN ('body', 'lens', 'sensor')", name="ck_components_type"
        ),
        CheckConstraint("unit_cost >= 0", name="ck_components_unit_cost"),
        CheckConstraint(
            "status IN ('stock', 'installed', 'scrapped')",
            name="ck_components_status",
        ),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    serial_number: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="stock", server_default="stock"
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id"), nullable=True
    )


class QAProtocol(Base):
    """QA inspection result for one component."""

    __tablename__ = "qa_protocols"
    __table_args__ = (
        CheckConstraint(
            "pass_fail IN ('PASS', 'FAIL')", name="ck_qa_protocols_pass_fail"
        ),
        CheckConstraint(
            "test_duration_sec IS NULL OR test_duration_sec >= 0",
            name="ck_qa_protocols_duration_non_negative",
        ),
        Index("ix_qa_protocols_inspector_timestamp", "inspector_id", "timestamp"),
        Index("ix_qa_protocols_component_id", "component_id"),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id"), nullable=False
    )
    inspector_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )
    test_duration_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pass_fail: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RMAClaim(Base):
    """Customer return / warranty claim for a component."""

    __tablename__ = "rma_claims"
    __table_args__ = (
        Index("ix_rma_claims_component_id", "component_id"),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"), nullable=False
    )
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id"), nullable=False
    )
    claim_date: Mapped[date] = mapped_column(Date, nullable=False)
    defect_reason: Mapped[str] = mapped_column(Text, nullable=False)


class ScrapLog(Base):
    """Written-off component; ``qa_protocol_id`` may be NULL (Scenario 4)."""

    __tablename__ = "scrap_logs"
    __table_args__ = (
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_scrap_logs_approval_status",
        ),
        Index("ix_scrap_logs_component_id", "component_id"),
    )

    id: Mapped[int] = mapped_column(_Id, primary_key=True)
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )
    scrap_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    approval_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending", server_default="pending"
    )
    qa_protocol_id: Mapped[int | None] = mapped_column(
        ForeignKey("qa_protocols.id"), nullable=True
    )
