import pandas as pd
from pathlib import Path

path = Path(
    "data/processed/flood_evidence/"
    "product_specification_comparison.csv"
)

df = pd.read_csv(path)

# CHIRPS: update evidence for monthly raster derivation.
mask = df["source_name"] == "CHIRPS_September_2018"

if mask.sum() != 1:
    raise ValueError("Expected exactly one CHIRPS record.")

df.loc[mask, "local_observed_specification"] = (
    "8 x 8 pixels; approximately 0.05 degree; one band; "
    "monthly_precipitation_mm; monthly raster exactly matches "
    "pixel-by-pixel sum of 30 daily accumulation rasters "
    "for September 2018"
)

df.loc[mask, "comparison_status"] = "Broadly consistent"

df.loc[mask, "discrepancies_and_follow_up"] = (
    "Monthly raster derivation verified by exact pixel-wise "
    "comparison with the sum of 30 daily rasters. Original daily "
    "product variant and source-level unit metadata remain unverified."
)

# GloFAS: document the actual September archive dates and comparison.
mask = df["source_name"] == "GloFAS_September_2018"

if mask.sum() != 1:
    raise ValueError("Expected exactly one GloFAS September record.")

df.loc[mask, "local_observed_specification"] = (
    "30 messages; avg_dis; m3/s; 0-24h average; 42 grid points; "
    "validity dates 2018-09-02 to 2018-10-01; all 30 records "
    "identical to corresponding records in annual 2018 archive"
)

df.loc[mask, "comparison_status"] = "Partially consistent"

df.loc[mask, "discrepancies_and_follow_up"] = (
    "Values verified identical to annual 2018 archive. "
    "Validity dates span 2018-09-02 to 2018-10-01, not the "
    "September calendar month. Exact product release remains unverified."
)

df.to_csv(path, index=False)

print("SPECIFICATION COMPARISON REGISTER UPDATED")
print("File:", path)
print("Total records:", len(df))
print("\nUpdated records:")
print(
    df[df["source_name"].isin([
        "CHIRPS_September_2018",
        "GloFAS_September_2018"
    ])].to_string(index=False)
)
