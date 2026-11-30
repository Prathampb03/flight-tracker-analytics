from pathlib import Path
import duckdb


DB_PATH = (
    Path(__file__).resolve().parents[1]
    / "flight_analytics.duckdb"
)


def test_database_exists():
    assert DB_PATH.exists()


def test_iot_sensor_table_exists():
    conn = duckdb.connect(str(DB_PATH))

    tables = conn.execute(
        "SHOW TABLES"
    ).fetchall()

    table_names = [row[0] for row in tables]

    conn.close()

    assert "iot_sensor_data" in table_names


def test_iot_sensor_table_has_rows():
    conn = duckdb.connect(str(DB_PATH))

    count = conn.execute(
        "SELECT COUNT(*) FROM iot_sensor_data"
    ).fetchone()[0]

    conn.close()

    assert count > 0
if __name__ == "__main__":
    test_database_exists()
    test_iot_sensor_table_exists()
    test_iot_sensor_table_has_rows()
    print("All tests passed.")    