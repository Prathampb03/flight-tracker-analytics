from src.db.connection import get_connection


def create_airline_performance():
    conn = get_connection()

    try:
        conn.execute("""
            CREATE OR REPLACE TABLE airline_performance AS
            SELECT
                airline_name,
                airline_iata,

                COUNT(*) AS total_flights,

                COUNT(*) FILTER (
                    WHERE flight_status = 'SCHEDULED'
                ) AS scheduled_flights,

                COUNT(*) FILTER (
                    WHERE flight_status = 'ACTIVE'
                ) AS active_flights,

                COUNT(*) FILTER (
                    WHERE flight_status = 'LANDED'
                ) AS landed_flights,

                ROUND(
                    AVG(departure_delay_minutes),
                    2
                ) AS avg_departure_delay_minutes,

                COUNT(*) FILTER (
                    WHERE departure_delay_minutes > 0
                ) AS delayed_flights,

                COUNT(*) FILTER (
                    WHERE departure_delay_minutes > 15
                ) AS significantly_delayed_flights

            FROM flights_cleaned

            GROUP BY
                airline_name,
                airline_iata

            ORDER BY
                total_flights DESC
        """)

        print("Airline performance table created!")

        print(
            conn.execute("""
                SELECT *
                FROM airline_performance
            """).df().to_string(index=False)
        )

    finally:
        conn.close()


if __name__ == "__main__":
    create_airline_performance()