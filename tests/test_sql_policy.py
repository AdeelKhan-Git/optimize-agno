import pytest

from sql_policy import SQLPolicyError, enforce_read_only_query


ALLOWED_TABLES = {"analytics.orders", "analytics.customers"}


def test_allows_a_single_select_and_adds_default_limit():
    result = enforce_read_only_query(
        "SELECT customer_id, total FROM analytics.orders",
        allowed_tables=ALLOWED_TABLES,
        dialect="mysql",
        max_rows=1000,
    )

    assert result.sql == "SELECT customer_id, total FROM analytics.orders LIMIT 1000"
    assert result.limit_applied is True


def test_preserves_a_stricter_existing_limit():
    result = enforce_read_only_query(
        "SELECT id FROM analytics.orders LIMIT 25",
        allowed_tables=ALLOWED_TABLES,
        dialect="mysql",
        max_rows=1000,
    )

    assert result.sql == "SELECT id FROM analytics.orders LIMIT 25"
    assert result.limit_applied is False


def test_reduces_an_existing_limit_that_exceeds_the_budget():
    result = enforce_read_only_query(
        "SELECT id FROM analytics.orders LIMIT 5000",
        allowed_tables=ALLOWED_TABLES,
        dialect="mysql",
        max_rows=1000,
    )

    assert result.sql == "SELECT id FROM analytics.orders LIMIT 1000"
    assert result.limit_applied is True


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM analytics.orders",
        "SELECT * FROM analytics.orders; DROP TABLE analytics.orders",
        "SELECT SLEEP(10) FROM analytics.orders",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM analytics.orders INTO OUTFILE '/tmp/orders.csv'",
    ],
)
def test_rejects_unsafe_sql(sql):
    with pytest.raises(SQLPolicyError):
        enforce_read_only_query(
            sql,
            allowed_tables=ALLOWED_TABLES,
            dialect="mysql",
            max_rows=1000,
        )


def test_rejects_tables_outside_the_selected_schema():
    with pytest.raises(SQLPolicyError, match="not allowed"):
        enforce_read_only_query(
            "SELECT * FROM analytics.payments",
            allowed_tables=ALLOWED_TABLES,
            dialect="mysql",
            max_rows=1000,
        )


def test_rejects_select_for_update_locking_clause():
    with pytest.raises(SQLPolicyError, match="Locking"):
        enforce_read_only_query(
            "SELECT * FROM analytics.orders FOR UPDATE",
            allowed_tables=ALLOWED_TABLES,
            dialect="mysql",
            max_rows=1000,
        )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT customer_email FROM analytics.customers",
        "SELECT * FROM analytics.orders",
    ],
)
def test_rejects_sensitive_or_wildcard_result_columns(sql):
    with pytest.raises(SQLPolicyError):
        enforce_read_only_query(
            sql,
            allowed_tables=ALLOWED_TABLES,
            dialect="mysql",
            max_rows=1000,
        )


def test_allows_ctes_that_read_only_allowed_tables():
    result = enforce_read_only_query(
        "WITH recent AS (SELECT id FROM analytics.orders) SELECT id FROM recent",
        allowed_tables=ALLOWED_TABLES,
        dialect="mysql",
        max_rows=100,
    )

    assert result.sql.endswith("LIMIT 100")
