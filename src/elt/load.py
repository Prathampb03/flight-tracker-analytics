from pathlib import Path
from src.db.connection import get_connection
PROJECT_ROOT=Path(__file__).resolve().parents[2]
PARQUET_PATH=(
    PROJECT_ROOT / "src" / "data" / "iot_sensor_data.parquet"
)

def load_raw_data():
    if not PARQUET_PATH.exists():
        raise FileNotFoundError(f"Parquet file not found at {PARQUET_PATH}")
    conn = get_connection()
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS iot_sensor_data AS
        SELECT * FROM read_parquet('{PARQUET_PATH}')
    """)
    print(f"Data loaded into DuckDB from {PARQUET_PATH}")
    print("Number of rows loaded:", conn.execute("SELECT COUNT(*) FROM iot_sensor_data").fetchone()[0])
    print("\nColumn information:")
    print(conn.execute("DESCRIBE iot_sensor_data").fetchall())

    print("\nSample data:")
    print(conn.execute("""
    SELECT *
    FROM iot_sensor_data
    LIMIT 5
    """).df())
    print("\n--- TOTAL ROWS ---")
    print(conn.execute("""
    SELECT COUNT(*) AS total_rows
    FROM iot_sensor_data
""").df())

    print("\n--- DUPLICATE ROWS ---")
    print(conn.execute("""
    SELECT COUNT(*) AS duplicate_rows
    FROM (
        SELECT *
        FROM iot_sensor_data
        GROUP BY ALL
        HAVING COUNT(*) > 1
    )
""").df())

    print("\n--- NULL PERCENTAGE BY COLUMN ---")
    print(conn.execute("""
        SELECT
            column_name,
            null_percentage
        FROM (
            SUMMARIZE iot_sensor_data
        )
    """).df())
    conn.close()
if __name__ == "__main__":
    load_raw_data()
