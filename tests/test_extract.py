from pathlib import Path
import pyarrow.parquet as pq


PARQUET_FILE = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "data"
    / "iot_sensor_data.parquet"
)


def test_parquet_file_exists():
    assert PARQUET_FILE.exists()


def test_parquet_file_is_not_empty():
    assert PARQUET_FILE.stat().st_size > 0


def test_parquet_contains_rows():
    table = pq.read_table(PARQUET_FILE)

    assert table.num_rows > 0
if __name__ == "__main__":
    test_parquet_file_exists()
    test_parquet_file_is_not_empty()
    test_parquet_contains_rows()
    print("All tests passed.")    