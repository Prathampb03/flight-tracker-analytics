from pathlib import Path
from google.cloud import storage
BUCKET_NAME = "iot-sensor-data-pratham-2026"
GCS_OBJECT_NAME="gs://iot-sensor-data-pratham-2026/flights_20261017T165206404232Z.parquet"


PROJECT_ROOT=Path(__file__).parent.parent
DATA_DIR=PROJECT_ROOT/"data"
LOCAL_FILE_PATH=DATA_DIR/"iot_sensor_data.parquet"

def extract_parquet():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    client = storage.Client()
    bucket = client.bucket(BUCKET_NAME)
    object_name = GCS_OBJECT_NAME.removeprefix(f"gs://{BUCKET_NAME}/")
    blob = bucket.blob(object_name)
    if not blob.exists():
        raise FileNotFoundError(
            f"Object not found: gs://{BUCKET_NAME}/{GCS_OBJECT_NAME}"
        )
    blob.download_to_filename(str(LOCAL_FILE_PATH))
    print("Extraction successful!")
    print(f"Source: gs://{BUCKET_NAME}/{GCS_OBJECT_NAME}")
    print(f"Downloaded to: {LOCAL_FILE_PATH}")
    print(f"File size: {LOCAL_FILE_PATH.stat().st_size:,} bytes")

    return LOCAL_FILE_PATH


if __name__ == "__main__":
    extract_parquet()

    