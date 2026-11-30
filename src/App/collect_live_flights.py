from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from src.App.live_flights import (
    LIVE_REFRESH_SECONDS,
    OpenSkyClient,
    OpenSkyError,
    parse_live_states,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LIVE_POSITIONS_TABLE = "live_aircraft_positions"

CREATE_LIVE_POSITIONS_TABLE = f"""
    CREATE TABLE IF NOT EXISTS {LIVE_POSITIONS_TABLE} (
        icao24 TEXT PRIMARY KEY,
        callsign TEXT NOT NULL,
        origin_country TEXT,
        longitude DOUBLE PRECISION NOT NULL,
        latitude DOUBLE PRECISION NOT NULL,
        baro_altitude DOUBLE PRECISION,
        on_ground BOOLEAN,
        velocity DOUBLE PRECISION,
        true_track DOUBLE PRECISION,
        vertical_rate DOUBLE PRECISION,
        geo_altitude DOUBLE PRECISION,
        squawk TEXT,
        last_contact BIGINT,
        snapshot_at TIMESTAMPTZ NOT NULL
    )
"""

INSERT_LIVE_POSITIONS = f"""
    INSERT INTO {LIVE_POSITIONS_TABLE} (
        icao24,
        callsign,
        origin_country,
        longitude,
        latitude,
        baro_altitude,
        on_ground,
        velocity,
        true_track,
        vertical_rate,
        geo_altitude,
        squawk,
        last_contact,
        snapshot_at
    ) VALUES %s
"""


def get_postgres_connection():
    required_settings = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing_settings = [
        setting for setting in required_settings if not os.getenv(setting)
    ]
    if missing_settings:
        raise RuntimeError(
            "Missing PostgreSQL configuration: "
            + ", ".join(missing_settings)
            + ". Set these values in the project .env file."
        )

    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=10,
    )


def write_live_positions(
    aircraft,
    snapshot_time: int | None = None,
    connection_factory=get_postgres_connection,
) -> int:
    snapshot_at = (
        datetime.fromtimestamp(snapshot_time, timezone.utc)
        if snapshot_time
        else datetime.now(timezone.utc)
    )

    records = [
        (
            row.icao24,
            row.callsign,
            row.origin_country,
            row.longitude,
            row.latitude,
            row.baro_altitude,
            row.on_ground,
            row.velocity,
            row.true_track,
            row.vertical_rate,
            row.geo_altitude,
            row.squawk,
            row.last_contact,
            snapshot_at,
        )
        for row in aircraft.itertuples(index=False)
    ]

    conn = connection_factory()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(CREATE_LIVE_POSITIONS_TABLE)
                cursor.execute(f"TRUNCATE TABLE {LIVE_POSITIONS_TABLE}")
                if records:
                    execute_values(cursor, INSERT_LIVE_POSITIONS, records)
        return len(records)
    finally:
        conn.close()


def collect_once(client: OpenSkyClient) -> int:
    payload = client.fetch_states()
    aircraft = parse_live_states(payload)
    return write_live_positions(
        aircraft,
        snapshot_time=payload.get("time"),
    )


def run_collector() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    client_id = os.getenv("OPENSKY_CLIENT_ID", "").strip()
    client_secret = os.getenv("OPENSKY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "Set OPENSKY_CLIENT_ID and OPENSKY_CLIENT_SECRET in the project "
            ".env file before starting the live aircraft collector."
        )

    client = OpenSkyClient(client_id, client_secret)
    logging.info(
        "Starting OpenSky collector; PostgreSQL table: %s; interval: %s seconds",
        LIVE_POSITIONS_TABLE,
        LIVE_REFRESH_SECONDS,
    )

    while True:
        started_at = time.monotonic()
        try:
            count = collect_once(client)
            logging.info(
                "Updated PostgreSQL with %s live aircraft positions",
                count,
            )
        except (OpenSkyError, psycopg2.Error, RuntimeError):
            logging.exception(
                "Live aircraft collection failed; keeping the last committed "
                "PostgreSQL snapshot."
            )

        elapsed = time.monotonic() - started_at
        time.sleep(max(0, LIVE_REFRESH_SECONDS - elapsed))


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    run_collector()
