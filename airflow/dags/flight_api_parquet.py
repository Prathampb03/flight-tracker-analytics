
from datetime import datetime, timezone
from pathlib import Path
import json

import pandas as pd
import requests
from airflow.sdk import dag, task, Variable
from airflow.providers.postgres.hooks.postgres import PostgresHook


BASE_DIR = Path("/opt/airflow/output")
RAW_DIR = BASE_DIR / "raw"
CURATED_DIR = BASE_DIR / "curated"
STAGING_DIR = BASE_DIR / "staging"

API_URL = "https://api.aviationstack.com/v1/flights"


@dag(
    dag_id="flight_api_to_parquet",
    description="ELT pipeline: Aviationstack API to raw JSON and curated Parquet",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["api", "elt", "flight-data", "parquet"],
)
def flight_api_to_parquet():

    @task
    def extract_and_load_raw():
        """Extract flight data from the API and save the raw JSON."""

        RAW_DIR.mkdir(parents=True, exist_ok=True)

        api_key = Variable.get("AVIATIONSTACK_API_KEY")

        response = requests.get(
            API_URL,
            params={"access_key": api_key, "limit": 10},
            timeout=30,
        )
        response.raise_for_status()

        payload = response.json()

        if payload.get("error"):
            raise ValueError(f"Aviationstack API error: {payload['error']}")

        records = payload.get("data", [])

        if not records:
            raise ValueError("The API returned no flight records.")

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        raw_path = RAW_DIR / f"flights_{timestamp}.json"

        with open(raw_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2)

        print(f"Raw records saved: {len(records)}")
        print(f"Raw file: {raw_path}")

        return {
            "raw_path": str(raw_path),
            "record_count": len(records),
            "timestamp": timestamp,
        }

    @task
    def validate_raw_data(metadata):
        """Validate the raw API response."""

        with open(metadata["raw_path"], "r", encoding="utf-8") as file:
            payload = json.load(file)

        records = payload.get("data", [])

        if not isinstance(records, list):
            raise ValueError("API data must be a list.")

        if len(records) != metadata["record_count"]:
            raise ValueError("Raw record count validation failed.")

        required_fields = [
            "flight_date",
            "flight_status",
            "departure",
            "arrival",
            "airline",
            "flight",
        ]

        for index, record in enumerate(records):
            missing = [
                field for field in required_fields
                if not record.get(field)
            ]
            if missing:
                raise ValueError(
                    f"Record {index} is missing required fields: {missing}"
                )

        print(f"Validation successful: {len(records)} records")

        return metadata

    @task
    def transform_raw_data(metadata):
        """Flatten nested JSON fields and write staging Parquet."""

        STAGING_DIR.mkdir(parents=True, exist_ok=True)

        with open(metadata["raw_path"], "r", encoding="utf-8") as file:
            payload = json.load(file)

        df = pd.json_normalize(payload["data"])

        rename_columns = {
            "airline.name": "airline_name",
            "airline.iata": "airline_iata",
            "flight.number": "flight_number",
            "flight.iata": "flight_iata",
            "departure.airport": "departure_airport",
            "departure.iata": "departure_iata",
            "departure.icao": "departure_icao",
            "departure.scheduled": "departure_scheduled",
            "departure.estimated": "departure_estimated",
            "departure.actual": "departure_actual",
            "departure.delay": "departure_delay_minutes",
            "arrival.airport": "arrival_airport",
            "arrival.iata": "arrival_iata",
            "arrival.icao": "arrival_icao",
            "arrival.scheduled": "arrival_scheduled",
            "arrival.estimated": "arrival_estimated",
            "arrival.actual": "arrival_actual",
            "arrival.delay": "arrival_delay_minutes",
        }

        df = df.rename(columns=rename_columns)

        timestamp_columns = [
            column for column in df.columns
            if column in [
                "departure_scheduled",
                "departure_estimated",
                "departure_actual",
                "arrival_scheduled",
                "arrival_estimated",
                "arrival_actual",
            ]
        ]

        for column in timestamp_columns:
            df[column] = pd.to_datetime(
                df[column], errors="coerce", utc=True
            )

        for column in [
            "departure_delay_minutes",
            "arrival_delay_minutes",
        ]:
            if column in df.columns:
                df[column] = pd.to_numeric(
                    df[column], errors="coerce"
                )

        df["extracted_at_utc"] = datetime.now(
            timezone.utc
        ).isoformat()

        df = df.drop_duplicates()

        if df.empty:
            raise ValueError("Transformation produced no records.")

        staging_path = (
            STAGING_DIR / f"flights_{metadata['timestamp']}.parquet"
        )
        df.to_parquet(staging_path, index=False, engine="pyarrow")

        print(f"Transformed records: {len(df)}")
        print(f"Staging file: {staging_path}")

        return {
            "staging_path": str(staging_path),
            "timestamp": metadata["timestamp"],
            "row_count": len(df),
        }

    @task
    def load_curated_parquet(metadata):
        """Load the transformed data into the curated Parquet layer."""

        CURATED_DIR.mkdir(parents=True, exist_ok=True)

        df = pd.read_parquet(metadata["staging_path"])

        if len(df) != metadata["row_count"]:
            raise ValueError("Staging row count validation failed.")

        curated_path = (
            CURATED_DIR / f"flights_{metadata['timestamp']}.parquet"
        )
        df.to_parquet(curated_path, index=False, engine="pyarrow")

        print(f"Curated records saved: {len(df)}")
        print(f"Curated file: {curated_path}")

        return {
            "curated_path": str(curated_path),
            "row_count": len(df),
        }
    @task
    def load_to_postgres(metadata):
        """Load transformed flight records into PostgreSQL."""

        df = pd.read_parquet(metadata["staging_path"])

        columns = [
            "flight_date",
            "flight_status",
            "airline_name",
            "airline_iata",
            "flight_number",
            "flight_iata",
            "departure_airport",
            "departure_iata",
            "departure_icao",
            "departure_scheduled",
            "departure_estimated",
            "departure_actual",
            "departure_delay_minutes",
            "arrival_airport",
            "arrival_iata",
            "arrival_icao",
            "arrival_scheduled",
            "arrival_estimated",
            "arrival_actual",
            "arrival_delay_minutes",
            "extracted_at_utc",
        ]

        # Ensure all expected columns exist.
        for column in columns:
            if column not in df.columns:
                df[column] = None

        df = df[columns]

        # Create the PostgreSQL connection.
        hook = PostgresHook(
            postgres_conn_id="flight_postgres"
        )

        # Create the destination table if it does not exist.
        create_table_sql = """
        CREATE TABLE IF NOT EXISTS raw_flights (
            id BIGSERIAL PRIMARY KEY,
            flight_date DATE,
            flight_status TEXT,
            airline_name TEXT,
            airline_iata TEXT,
            flight_number TEXT,
            flight_iata TEXT,
            departure_airport TEXT,
            departure_iata TEXT,
            departure_icao TEXT,
            departure_scheduled TIMESTAMPTZ,
            departure_estimated TIMESTAMPTZ,
            departure_actual TIMESTAMPTZ,
            departure_delay_minutes DOUBLE PRECISION,
            arrival_airport TEXT,
            arrival_iata TEXT,
            arrival_icao TEXT,
            arrival_scheduled TIMESTAMPTZ,
            arrival_estimated TIMESTAMPTZ,
            arrival_actual TIMESTAMPTZ,
            arrival_delay_minutes DOUBLE PRECISION,
            extracted_at_utc TIMESTAMPTZ
        );
        """

        hook.run(create_table_sql)

        # Convert pandas values into PostgreSQL-compatible Python values.
        rows = []

        for row in df.itertuples(index=False, name=None):
            converted_row = []

            for value in row:
                if pd.isna(value):
                    converted_row.append(None)
                elif isinstance(value, pd.Timestamp):
                    converted_row.append(value.to_pydatetime())
                else:
                    converted_row.append(value)

            rows.append(tuple(converted_row))

        # Insert records into PostgreSQL.
        hook.insert_rows(
            table="raw_flights",
            rows=rows,
            target_fields=columns,
            commit_every=1000,
        )

        print(f"Successfully loaded {len(rows)} records into raw_flights")

        return {
            "row_count": len(rows),
            "timestamp": metadata["timestamp"],
        }
    @task
    def verify_postgres_load(metadata):
        """Verify that records were inserted into PostgreSQL."""

        hook = PostgresHook(
            postgres_conn_id="flight_postgres"
        )

        result = hook.get_first(
            "SELECT COUNT(*) FROM raw_flights;"
        )

        total_rows = result[0]

        if total_rows < metadata["row_count"]:
            raise ValueError("PostgreSQL row count verification failed.")

        print(f"PostgreSQL verification successful.")
        print(f"Total records in raw_flights: {total_rows}")

    @task
    def verify_curated_parquet(metadata):
        """Verify the final curated dataset."""

        df = pd.read_parquet(metadata["curated_path"])

        if df.empty:
            raise ValueError("Curated Parquet file is empty.")

        if len(df) != metadata["row_count"]:
            raise ValueError("Curated row count verification failed.")

        print(f"Verification successful: {len(df)} rows")
        print(f"Columns: {list(df.columns)}")
        print(df.head().to_string(index=False))
    
    @task
    def run_sql_transformations():
        """Refresh PostgreSQL analytics views."""

        hook = PostgresHook(
            postgres_conn_id="flight_postgres"
        )

        sql_path = Path(
            "/opt/airflow/dags/sql/flight_transformations.sql"
        )

        with open(sql_path, "r", encoding="utf-8") as file:
            sql = file.read()

        hook.run(sql)

        print("PostgreSQL SQL transformations completed.")
    
    
    @task
    def run_sql_transformations():
        """Execute PostgreSQL analytics transformations."""

        hook = PostgresHook(
            postgres_conn_id="flight_postgres"
        )

        sql_path = Path(
            "/opt/airflow/dags/sql/flight_transformations.sql"
        )

        with open(sql_path, "r", encoding="utf-8") as file:
            sql = file.read()

        hook.run(sql)

        print("All PostgreSQL analytics views refreshed successfully.")

    raw_metadata = extract_and_load_raw()
    validated_metadata = validate_raw_data(raw_metadata)
    staging_metadata = transform_raw_data(validated_metadata)

    curated_metadata = load_curated_parquet(staging_metadata)
    verify_curated_parquet(curated_metadata)

    postgres_metadata = load_to_postgres(staging_metadata)

    verify_task = verify_postgres_load(postgres_metadata)

    sql_task = run_sql_transformations()

    verify_task >> sql_task
flight_api_to_parquet()
