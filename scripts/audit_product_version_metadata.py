from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from eccodes import codes_grib_new_from_file, codes_get, codes_release

base = Path("data/processed/flood_evidence")

grib_paths = [
    Path(f"data/raw/glofas/multiyear/{year}/data.grib")
    for year in range(2015, 2021)
]

grib_paths += [
    Path("data/raw/glofas/september_2018/data.grib"),
    Path("data/raw/glofas/api_validation/data.grib"),
    Path("data/raw/glofas/extracted/data.grib"),
]

keys = [
    "centre", "subCentre", "edition",
    "class", "stream", "type", "expver",
    "dataType", "generatingProcessIdentifier",
    "productDefinitionTemplateNumber",
    "localDefinitionNumber",
    "experimentVersionNumber",
    "productionStatusOfProcessedData",
    "typeOfProcessedData",
    "shortName", "name", "units",
]

def get_value(gid, key):
    try:
        return codes_get(gid, key)
    except Exception:
        return ""

records = []

for path in grib_paths:
    if not path.exists():
        continue

    with path.open("rb") as f:
        gid = codes_grib_new_from_file(f)

        if gid is None:
            continue

        try:
            record = {"file": str(path)}
            for key in keys:
                record[key] = get_value(gid, key)
            records.append(record)
        finally:
            codes_release(gid)

grib_output = base / "product_version_grib_metadata.csv"
pd.DataFrame(records).to_csv(grib_output, index=False)

# Search for original metadata sidecars and documentation.
search_roots = [
    Path("data/raw/sentinel1"),
    Path("data/raw/chirps"),
    Path("data/raw/srtm"),
    Path("data/raw/glofas"),
    Path("data/raw/leeds"),
    Path("data/raw/EMSR314_02_extracted"),
]

metadata_extensions = {
    ".xml", ".json", ".txt", ".yaml", ".yml",
    ".md", ".manifest", ".safe"
}

sidecars = []

for root in search_roots:
    if not root.exists():
        continue

    for path in root.rglob("*"):
        if path.is_file() and (
            path.suffix.lower() in metadata_extensions
            or path.name.lower().startswith("manifest")
        ):
            sidecars.append({
                "file": str(path),
                "size_bytes": path.stat().st_size
            })

sidecar_output = base / "product_version_metadata_files.csv"
pd.DataFrame(sidecars).to_csv(sidecar_output, index=False)

print("\nVERSION METADATA AUDIT COMPLETE")
print("GRIB metadata:", grib_output)
print("GRIB records:", len(records))
print("\nGRIB metadata summary:")
if records:
    print(pd.DataFrame(records).to_string(index=False))

print("\nMetadata sidecar inventory:", sidecar_output)
print("Metadata files found:", len(sidecars))

for item in sidecars:
    print(item["file"])
