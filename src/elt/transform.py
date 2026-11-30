import sys
print("SCRIPT STARTED", flush=True)
from src.db.connection import get_connection

print("transform.py has started")
def transform_flight_data():
    """Clean and standardize raw flight data using DuckDB SQL."""

    conn = get_connection()

    try:
        conn.execute("""
            CREATE OR REPLACE TABLE flights_cleaned AS
            SELECT
                TRY_CAST(TRIM(flight_date) AS DATE) AS flight_date,

                UPPER(TRIM(flight_status)) AS flight_status,

                TRIM(airline_name) AS airline_name,
                UPPER(TRIM(airline_iata)) AS airline_iata,

                TRIM(flight_number) AS flight_number,
                UPPER(TRIM(flight_iata)) AS flight_iata,

                TRIM(departure_airport) AS departure_airport,
                UPPER(TRIM(departure_iata)) AS departure_iata,

                departure_scheduled,
                departure_estimated,
                departure_actual,
                departure_delay_minutes,

                TRIM(arrival_airport) AS arrival_airport,
                UPPER(TRIM(arrival_iata)) AS arrival_iata,

                arrival_scheduled,
                arrival_estimated,
                arrival_actual,
                arrival_delay_minutes,

                TRY_CAST(
                    extracted_at_utc AS TIMESTAMPTZ
                ) AS extracted_at_utc,

                CASE
                    WHEN departure_delay_minutes IS NULL
                        THEN 'Unknown'
                    WHEN departure_delay_minutes <= 0
                        THEN 'On time or early'
                    WHEN departure_delay_minutes <= 15
                        THEN 'Minor delay'
                    ELSE 'Delayed'
                END AS departure_delay_category

            FROM iot_sensor_data
        """)

        total_rows = conn.execute("""
            SELECT COUNT(*)
            FROM flights_cleaned
        """).fetchone()[0]

        print("Transformation successful!")
        print(f"Rows in cleaned table: {total_rows}")

        print("\nCleaned table preview:")
        print(conn.execute("""
            SELECT
                flight_date,
                flight_status,
                airline_name,
                flight_iata,
                departure_iata,
                arrival_iata,
                departure_delay_minutes,
                departure_delay_category
            FROM flights_cleaned
            LIMIT 5
        """).df().to_string(index=False))

    finally:
        conn.close()


if __name__ == "__main__":
    transform_flight_data()
