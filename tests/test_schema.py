"""Schema-level tests for the OptiCam relational model.

These pin plan section 3 acceptance criteria: the ``opticam_test``
schema is migrated to ``head`` by the session fixture, business
constraints reject invalid enum values, and valid rows are accepted.
"""

from sqlalchemy import text


def test_schema_is_migrated_to_head(test_engine):
    """The session fixture must have run ``alembic upgrade head``."""
    with test_engine.connect() as conn:
        version = conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    assert version == "0001_initial"


def test_all_business_tables_exist(test_engine):
    """Every table declared in ``app.models`` must exist in the test DB."""
    expected = {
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
    }
    with test_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            )
        ).scalars()
        actual = set(rows)
    assert expected <= actual


def test_constraints_reject_invalid_role(db_session):
    """Inserting ``role='HACKER'`` must raise an IntegrityError (plan 3)."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO users "
                "(username, password_hash, role, full_name, email) "
                "VALUES ('bad', 'h', 'HACKER', 'Bad', 'bad@example.com')"
            )
        )
        db_session.flush()


def test_valid_discount_row_is_accepted(db_session):
    """``discount_pct=25`` is within range and must be stored (plan 3)."""
    db_session.execute(
        text("INSERT INTO departments (name) VALUES ('Engineering')")
    )
    dept_id = db_session.execute(
        text("SELECT id FROM departments WHERE name = 'Engineering'")
    ).scalar_one()
    db_session.execute(
        text(
            "INSERT INTO users "
            "(username, password_hash, role, department_id, full_name, email) "
            "VALUES ('u1', 'h', 'WORKER', :d, 'U One', 'u1@example.com')"
        ),
        {"d": dept_id},
    )
    user_id = db_session.execute(
        text("SELECT id FROM users WHERE username = 'u1'")
    ).scalar_one()
    db_session.execute(
        text(
            "INSERT INTO customers (company_name, tax_id, address) "
            "VALUES ('Cust', 'TAX-1', 'Some Street 1')"
        )
    )
    cust_id = db_session.execute(
        text("SELECT id FROM customers WHERE tax_id = 'TAX-1'")
    ).scalar_one()
    db_session.execute(
        text(
            "INSERT INTO orders "
            "(order_no, customer_id, employee_id, order_date, "
            " total_amount, discount_pct) "
            "VALUES ('ORD-1', :c, :e, '2026-01-01', 100.00, 25.00)"
        ),
        {"c": cust_id, "e": user_id},
    )
    stored = db_session.execute(
        text("SELECT discount_pct FROM orders WHERE order_no = 'ORD-1'")
    ).scalar_one()
    assert str(stored) == "25.00"


def test_truncation_between_tests(db_session):
    """Rows from a previous test must not leak in (autouse truncation)."""
    count = db_session.execute(text("SELECT count(*) FROM departments")).scalar_one()
    assert count == 0
