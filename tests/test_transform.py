
from pathlib import Path
import duckdb


DB_PATH = (
    Path(__file__).resolve().parents[1]
    / "flight_analytics.duckdb"
)


def get_connection():
    return duckdb.connect(str(DB_PATH), read_only=True)


def test_cleaned_table_exists():
    conn = get_connection()

    try:
        tables = conn.execute("SHOW TABLES").fetchall()
        table_names = {row[0] for row in tables}

        assert "flights_cleaned" in table_names

    finally:
        conn.close()


def test_raw_and_cleaned_row_counts_match():
    """
    Current transformation should preserve every raw record.
    """
    conn = get_connection()

    try:
        raw_count = conn.execute("""
            SELECT COUNT(*)
            FROM iot_sensor_data
        """).fetchone()[0]

        cleaned_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
        """).fetchone()[0]

        assert cleaned_count == raw_count

    finally:
        conn.close()


def test_cleaned_table_has_expected_columns():
    """
    Protects the structure of the transformed dataset.
    """
    conn = get_connection()

    try:
        columns = conn.execute("""
            DESCRIBE flights_cleaned
        """).fetchall()

        column_names = {row[0] for row in columns}

        expected_columns = {
            "flight_date",
            "flight_status",
            "airline_name",
            "airline_iata",
            "flight_number",
            "flight_iata",
            "departure_airport",
            "departure_iata",
            "departure_scheduled",
            "departure_estimated",
            "departure_actual",
            "departure_delay_minutes",
            "arrival_airport",
            "arrival_iata",
            "arrival_scheduled",
            "arrival_estimated",
            "arrival_actual",
            "arrival_delay_minutes",
            "extracted_at_utc",
            "departure_delay_category",
        }

        assert expected_columns.issubset(column_names)

    finally:
        conn.close()


def test_flight_date_is_valid():
    """
    Every flight must have a valid flight date.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE flight_date IS NULL
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_required_fields_are_not_null():
    """
    Core flight-identification fields must exist.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE
                flight_date IS NULL
                OR flight_status IS NULL
                OR airline_name IS NULL
                OR airline_iata IS NULL
                OR flight_number IS NULL
                OR flight_iata IS NULL
                OR departure_airport IS NULL
                OR departure_iata IS NULL
                OR arrival_airport IS NULL
                OR arrival_iata IS NULL
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_airport_iata_codes_are_valid():
    """
    IATA airport codes should contain exactly three characters.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE
                LENGTH(departure_iata) != 3
                OR LENGTH(arrival_iata) != 3
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_airport_iata_codes_are_uppercase():
    """
    Transformation should standardize airport codes to uppercase.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE
                departure_iata != UPPER(departure_iata)
                OR arrival_iata != UPPER(arrival_iata)
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_airline_iata_codes_are_uppercase():
    """
    Airline IATA codes should be uppercase.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE airline_iata != UPPER(airline_iata)
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_flight_iata_codes_are_uppercase():
    """
    Flight IATA identifiers should be uppercase.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE flight_iata != UPPER(flight_iata)
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_extracted_at_is_valid_timestamp():
    """
    Every extraction timestamp should successfully convert
    to TIMESTAMPTZ.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE extracted_at_utc IS NULL
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_delay_categories_are_valid():
    """
    Only approved delay categories should exist.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE departure_delay_category NOT IN (
                'Unknown',
                'On time or early',
                'Minor delay',
                'Delayed'
            )
            OR departure_delay_category IS NULL
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_delay_category_business_logic():
    """
    Verify that the CASE expression in transform.py
    actually produces the correct category.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE
                (
                    departure_delay_minutes IS NULL
                    AND departure_delay_category != 'Unknown'
                )

                OR

                (
                    departure_delay_minutes <= 0
                    AND departure_delay_category != 'On time or early'
                )

                OR

                (
                    departure_delay_minutes > 0
                    AND departure_delay_minutes <= 15
                    AND departure_delay_category != 'Minor delay'
                )

                OR

                (
                    departure_delay_minutes > 15
                    AND departure_delay_category != 'Delayed'
                )
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_departure_delay_is_not_negative_beyond_business_rule():
    """
    Negative delay values are allowed because they represent
    flights departing early. This test only checks that values
    are numeric and not absurdly negative.
    """
    conn = get_connection()

    try:
        invalid_count = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
            WHERE departure_delay_minutes < -1440
        """).fetchone()[0]

        assert invalid_count == 0

    finally:
        conn.close()


def test_no_duplicate_flights():
    """
    A flight should be unique by its flight identifier and
    scheduled departure time.
    """
    conn = get_connection()

    try:
        duplicate_count = conn.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT
                    flight_iata,
                    departure_scheduled,
                    COUNT(*) AS record_count
                FROM flights_cleaned
                GROUP BY
                    flight_iata,
                    departure_scheduled
                HAVING COUNT(*) > 1
            )
        """).fetchone()[0]

        assert duplicate_count == 0

    finally:
        conn.close()
