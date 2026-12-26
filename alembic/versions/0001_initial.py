"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-26

Single-source-of-truth initial migration, generated to match
``app/models.py`` (plan section 3). Replaces the earlier reconstructed
migrations, which followed the Notizen.md draft and diverged from the
models (plural ``qa_protocols``, flat customer address, etc.).

All PKs are BigInteger-backed sequences; timestamps are TIMESTAMPTZ.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "departments",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "employment_type",
            sa.Text(),
            nullable=False,
            server_default="regular",
        ),
        sa.CheckConstraint(
            "role IN ('WORKER', 'SALES', 'QA', 'MANAGER', 'AUDITOR')",
            name="ck_users_role",
        ),
        sa.CheckConstraint(
            "employment_type IN ('regular', 'holiday', 'leave')",
            name="ck_users_employment_type",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
    )

    op.create_table(
        "projects",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("budget_type", sa.Text(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "budget_type IN ('capped', 'unlimited', 'internal')",
            name="ck_projects_budget_type",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "time_logs",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("project_id", sa.BigInteger(), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("clock_in", sa.DateTime(timezone=True), nullable=True),
        sa.Column("clock_out", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hours_logged", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default="submitted"
        ),
        sa.CheckConstraint("hours_logged > 0", name="ck_time_logs_hours_positive"),
        sa.CheckConstraint(
            "status IN ('submitted', 'flagged', 'approved', 'rejected')",
            name="ck_time_logs_status",
        ),
        sa.ForeignKeyConstraint(["employee_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "employee_id", "project_id", "work_date", name="uq_time_logs_emp_proj_date"
        ),
    )
    op.create_index(
        "ix_time_logs_employee_work_date",
        "time_logs",
        ["employee_id", "work_date"],
        unique=False,
    )

    op.create_table(
        "customers",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("company_name", sa.Text(), nullable=False),
        sa.Column("tax_id", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=True),
        sa.Column("contact_email", sa.Text(), nullable=True),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tax_id"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("order_no", sa.Text(), nullable=False),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "discount_pct",
            sa.Numeric(precision=5, scale=2),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "priority_flag", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.CheckConstraint("total_amount >= 0", name="ck_orders_total_amount"),
        sa.CheckConstraint(
            "discount_pct BETWEEN 0 AND 100", name="ck_orders_discount_pct"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'shipped', 'returned', 'cancelled')",
            name="ck_orders_status",
        ),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_no"),
    )
    op.create_index(
        "ix_orders_employee_order_date",
        "orders",
        ["employee_id", "order_date"],
        unique=False,
    )
    op.create_index("ix_orders_customer_id", "orders", ["customer_id"], unique=False)

    op.create_table(
        "components",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("serial_number", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="stock"),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "type IN ('body', 'lens', 'sensor')", name="ck_components_type"
        ),
        sa.CheckConstraint("unit_cost >= 0", name="ck_components_unit_cost"),
        sa.CheckConstraint(
            "status IN ('stock', 'installed', 'scrapped')",
            name="ck_components_status",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("serial_number"),
    )

    op.create_table(
        "qa_protocols",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("component_id", sa.BigInteger(), nullable=False),
        sa.Column("inspector_id", sa.BigInteger(), nullable=False),
        sa.Column("test_duration_sec", sa.Integer(), nullable=True),
        sa.Column("pass_fail", sa.Text(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "pass_fail IN ('PASS', 'FAIL')", name="ck_qa_protocols_pass_fail"
        ),
        sa.CheckConstraint(
            "test_duration_sec IS NULL OR test_duration_sec >= 0",
            name="ck_qa_protocols_duration_non_negative",
        ),
        sa.ForeignKeyConstraint(["component_id"], ["components.id"]),
        sa.ForeignKeyConstraint(["inspector_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_protocols_inspector_timestamp",
        "qa_protocols",
        ["inspector_id", "timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_qa_protocols_component_id",
        "qa_protocols",
        ["component_id"],
        unique=False,
    )

    op.create_table(
        "rma_claims",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("component_id", sa.BigInteger(), nullable=False),
        sa.Column("claim_date", sa.Date(), nullable=False),
        sa.Column("defect_reason", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.ForeignKeyConstraint(["component_id"], ["components.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_rma_claims_component_id", "rma_claims", ["component_id"], unique=False
    )

    op.create_table(
        "scrap_logs",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("component_id", sa.BigInteger(), nullable=False),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("scrap_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "approval_status", sa.Text(), nullable=False, server_default="pending"
        ),
        sa.Column("qa_protocol_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_scrap_logs_approval_status",
        ),
        sa.ForeignKeyConstraint(["component_id"], ["components.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["qa_protocol_id"], ["qa_protocols.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_scrap_logs_component_id", "scrap_logs", ["component_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_scrap_logs_component_id", table_name="scrap_logs")
    op.drop_table("scrap_logs")
    op.drop_index("ix_rma_claims_component_id", table_name="rma_claims")
    op.drop_table("rma_claims")
    op.drop_index("ix_qa_protocols_component_id", table_name="qa_protocols")
    op.drop_index("ix_qa_protocols_inspector_timestamp", table_name="qa_protocols")
    op.drop_table("qa_protocols")
    op.drop_table("components")
    op.drop_index("ix_orders_customer_id", table_name="orders")
    op.drop_index("ix_orders_employee_order_date", table_name="orders")
    op.drop_table("orders")
    op.drop_table("customers")
    op.drop_index("ix_time_logs_employee_work_date", table_name="time_logs")
    op.drop_table("time_logs")
    op.drop_table("projects")
    op.drop_table("users")
    op.drop_table("departments")
