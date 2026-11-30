import pytest

from src.chatbot.sql_validation import (
    SQLValidationError,
    validate_and_bound_sql,
)


def test_accepts_approved_view_and_caps_large_limit():
    sql = validate_and_bound_sql(
        "SELECT airline_name FROM airline_performance LIMIT 500"
    )

    assert "FROM airline_performance" in sql
    assert "LIMIT 51" in sql


def test_adds_limit_when_query_has_none():
    sql = validate_and_bound_sql(
        "SELECT COUNT(*) FROM flights_cleaned"
    )

    assert "LIMIT 51" in sql


def test_descending_order_places_null_metrics_last():
    sql = validate_and_bound_sql(
        "SELECT airline_name FROM airline_performance "
        "ORDER BY avg_departure_delay DESC LIMIT 5"
    )

    assert "ORDER BY avg_departure_delay DESC NULLS LAST" in sql


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM flights_cleaned",
        "SELECT 1; DELETE FROM flights_cleaned",
        "SELECT * FROM raw_flights",
        "SELECT missing_column FROM flights_cleaned",
        "SELECT pg_sleep(10) FROM flights_cleaned",
        "SELECT * FROM flights_cleaned OFFSET 10",
        "WITH recent AS (SELECT * FROM flights_cleaned) SELECT * FROM recent",
        "SELECT * FROM flights_cleaned FOR UPDATE",
    ],
)
def test_rejects_queries_outside_read_only_allowlist(query):
    with pytest.raises(SQLValidationError):
        validate_and_bound_sql(query)


def test_accepts_sql_code_fence():
    sql = validate_and_bound_sql(
        "```sql\nSELECT COUNT(*) FROM flights_cleaned\n```"
    )

    assert "SELECT COUNT(*)" in sql
    assert "LIMIT 51" in sql
