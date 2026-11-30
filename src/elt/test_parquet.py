import pandas as pd

file_path = "gs://iot-sensor-data-pratham-2026/flights_20261017T165206404232Z.parquet"

df = pd.read_parquet(file_path)

print(df.head())
print("Shape:", df.shape)
print(df.dtypes)