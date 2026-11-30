"""The PostgreSQL views and columns available to the flight assistant."""

APPROVED_VIEWS = {
    "flights_cleaned": frozenset(
        {
            "id",
            "flight_date",
            "flight_status",
            "airline_name",
            "airline_iata",
            "flight_number",
            "flight_iata",
            "departure_airport",
            "departure_iata",
            "departure_scheduled",
            "departure_actual",
            "departure_delay_minutes",
            "arrival_airport",
            "arrival_iata",
            "arrival_scheduled",
            "arrival_actual",
            "arrival_delay_minutes",
            "extracted_at_utc",
            "departure_delay_category",
        }
    ),
    "airline_performance": frozenset(
        {
            "airline_name",
            "airline_iata",
            "total_flights",
            "avg_departure_delay",
            "avg_arrival_delay",
            "delayed_flights",
            "on_time_flights",
            "on_time_percentage",
        }
    ),
    "airport_performance": frozenset(
        {
            "airport_iata",
            "airport_name",
            "total_departures",
            "avg_departure_delay",
            "delayed_departures",
        }
    ),
}

SCHEMA_DESCRIPTION = """
Approved PostgreSQL views (use only these relations):
- public.flights_cleaned:
  id bigint, flight_date date, flight_status text, airline_name text,
  airline_iata text, flight_number text, flight_iata text,
  departure_airport text, departure_iata text,
  departure_scheduled timestamptz, departure_actual timestamptz,
  departure_delay_minutes double precision, arrival_airport text,
  arrival_iata text, arrival_scheduled timestamptz,
  arrival_actual timestamptz, arrival_delay_minutes double precision,
  extracted_at_utc timestamptz, departure_delay_category text
- public.airline_performance:
  airline_name text, airline_iata text, total_flights bigint,
  avg_departure_delay numeric, avg_arrival_delay numeric,
  delayed_flights bigint, on_time_flights bigint,
  on_time_percentage numeric
- public.airport_performance:
  airport_iata text, airport_name text, total_departures bigint,
  avg_departure_delay numeric, delayed_departures bigint

The average-delay columns may be NULL. airport_performance describes
departures only. airline_performance.delayed_flights counts positive
departure delays; for delays over 15 minutes, query flights_cleaned.
"""
