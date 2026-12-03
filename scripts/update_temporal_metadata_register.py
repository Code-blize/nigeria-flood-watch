import pandas as pd
from pathlib import Path
import shutil

base = Path("data/processed/flood_evidence")
path = base / "source_metadata_register.csv"
backup = base / "source_metadata_register_before_step_3_5_5.csv"

df = pd.read_csv(path)

if len(df) != 26:
    raise ValueError(f"Expected 26 records, found {len(df)}")

# Preserve the previous register before making changes.
shutil.copy2(path, backup)

updates = {
    "CHIRPS_September_2018": (
        "September 2018; monthly raster verified as the exact "
        "pixel-by-pixel sum of 30 daily accumulation rasters; "
        "original daily product variant remains unverified"
    ),
    "GloFAS_September_2018": (
        "30 daily records; validity dates 2018-09-02 to "
        "2018-10-01; records verified identical to corresponding "
        "records in annual 2018 archive"
    ),
    "GloFAS_2015_2020": (
        "2015-01-01 to 2020-12-31; 2,192 daily records across "
        "six annual archives; complete annual date coverage verified"
    ),
}

for name, temporal_coverage in updates.items():
    mask = df["source_name"] == name

    if mask.sum() != 1:
        raise ValueError(
            f"Expected exactly one record for {name}; found {mask.sum()}"
        )

    df.loc[mask, "temporal_coverage"] = temporal_coverage

df.to_csv(path, index=False)

# Reload and verify the saved register.
check = pd.read_csv(path)

assert len(check) == 26
assert check["source_name"].is_unique

print("TEMPORAL METADATA REGISTER UPDATED")
print("File:", path)
print("Backup:", backup)
print("Records:", len(check))
print("\nUpdated records:")
print(
    check[check["source_name"].isin(updates)][
        ["source_name", "acquisition_date", "event_date", "temporal_coverage"]
    ].to_string(index=False)
)
print("\nREGISTER VERIFICATION PASSED")
