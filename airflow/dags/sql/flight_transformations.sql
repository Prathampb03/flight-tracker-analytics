
CREATE OR REPLACE VIEW flights_cleaned AS
WITH ranked_flights AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY flight_date, flight_iata, departure_scheduled
            ORDER BY extracted_at_utc DESC
        ) AS row_num
    FROM raw_flights
)
SELECT
    id,
    flight_date,
    flight_status,
    airline_name,
    airline_iata,
    flight_number,
    flight_iata,
    departure_airport,
    departure_iata,
    departure_scheduled,
    departure_actual,
    departure_delay_minutes,
    arrival_airport,
    arrival_iata,
    arrival_scheduled,
    arrival_actual,
    arrival_delay_minutes,
    extracted_at_utc,
    CASE
        WHEN departure_delay_minutes IS NULL THEN 'Unknown'
        WHEN departure_delay_minutes <= 0 THEN 'On Time'
        WHEN departure_delay_minutes <= 30 THEN 'Minor Delay'
        ELSE 'Major Delay'
    END AS departure_delay_category
FROM ranked_flights
WHERE row_num = 1;

CREATE OR REPLACE VIEW airline_performance AS
SELECT
    airline_name,
    airline_iata,
    COUNT(*) AS total_flights,
    ROUND(AVG(departure_delay_minutes)::numeric, 2) AS avg_departure_delay,
    ROUND(AVG(arrival_delay_minutes)::numeric, 2) AS avg_arrival_delay,
    COUNT(*) FILTER (
        WHERE departure_delay_minutes > 0
    ) AS delayed_flights,
    COUNT(*) FILTER (
        WHERE departure_delay_minutes <= 0
    ) AS on_time_flights,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE departure_delay_minutes <= 0
        ) / NULLIF(COUNT(*), 0), 2
    ) AS on_time_percentage
FROM flights_cleaned
GROUP BY airline_name, airline_iata;

CREATE OR REPLACE VIEW airport_performance AS
SELECT
    departure_iata AS airport_iata,
    departure_airport AS airport_name,
    COUNT(*) AS total_departures,
    ROUND(
        AVG(departure_delay_minutes)::numeric, 2
    ) AS avg_departure_delay,
    COUNT(*) FILTER (
        WHERE departure_delay_minutes > 0
    ) AS delayed_departures
FROM flights_cleaned
WHERE departure_iata IS NOT NULL
GROUP BY departure_iata, departure_airport;
