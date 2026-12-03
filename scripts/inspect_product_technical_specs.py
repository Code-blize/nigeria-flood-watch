from pathlib import Path
import json
import pandas as pd
import rasterio
from rasterio.vsi import vsi_path
from eccodes import codes_grib_new_from_file, codes_get, codes_release

base = Path("data/processed/flood_evidence")
metadata = pd.read_csv(
    base / "source_spatial_temporal_metadata.csv",
    dtype=str
).fillna("")

# 1. Inspect GeoTIFF files
raster_records = []

for _, row in metadata.iterrows():
    location = row["location"]

    if "!" in location:
        archive, member = location.split("!/", 1)
        if not archive.lower().endswith(".zip"):
            continue
        raster_path = vsi_path(f"/vsizip/{archive}/{member}")
    else:
        raster_path = location

    if not raster_path.lower().endswith((".tif", ".tiff")):
        continue

    try:
        with rasterio.open(raster_path) as src:
            raster_records.append({
                "source_file": row["source_file"],
                "location": location,
                "crs": str(src.crs),
                "width": src.width,
                "height": src.height,
                "band_count": src.count,
                "data_types": "|".join(src.dtypes),
                "resolution": str(src.res),
                "bounds": str(tuple(src.bounds)),
                "nodata_values": str(src.nodatavals),
                "band_descriptions": json.dumps(src.descriptions),
                "band_units": json.dumps(src.units),
                "metadata_tags": json.dumps(src.tags()),
                "status": "Inspected"
            })
    except Exception as exc:
        raster_records.append({
            "source_file": row["source_file"],
            "location": location,
            "status": f"ERROR: {exc}"
        })

raster_output = base / "product_raster_technical_specs.csv"
pd.DataFrame(raster_records).to_csv(raster_output, index=False)

# 2. Inspect GloFAS GRIB files
grib_paths = [
    Path(f"data/raw/glofas/multiyear/{year}/data.grib")
    for year in range(2015, 2021)
]

grib_paths += [
    Path("data/raw/glofas/september_2018/data.grib"),
    Path("data/raw/glofas/api_validation/data.grib"),
    Path("data/raw/glofas/extracted/data.grib"),
]

def get_value(gid, key):
    try:
        return codes_get(gid, key)
    except Exception:
        return ""

grib_records = []

for path in grib_paths:
    if not path.exists():
        continue

    messages = []

    with path.open("rb") as f:
        while True:
            gid = codes_grib_new_from_file(f)
            if gid is None:
                break

            try:
                keys = [
                    "dataDate", "validityDate", "shortName", "name",
                    "units", "stepType", "startStep", "endStep",
                    "numberOfPoints", "gridType", "Ni", "Nj",
                    "iDirectionIncrementInDegrees",
                    "jDirectionIncrementInDegrees",
                    "centre", "subCentre", "edition",
                    "productDefinitionTemplateNumber",
                    "typeOfLevel", "dataType",
                    "generatingProcessIdentifier"
                ]
                messages.append({k: get_value(gid, k) for k in keys})
            finally:
                codes_release(gid)

    if not messages:
        grib_records.append({
            "file": str(path),
            "message_count": 0,
            "status": "No readable messages"
        })
        continue

    df = pd.DataFrame(messages)

    def unique(key):
        return " | ".join(
            df[key].dropna().astype(str).unique().tolist()
        )

    grib_records.append({
        "file": str(path),
        "message_count": len(df),
        "first_data_date": unique("dataDate"),
        "first_validity_date": unique("validityDate"),
        "variables": unique("shortName"),
        "variable_names": unique("name"),
        "units": unique("units"),
        "step_type": unique("stepType"),
        "start_step": unique("startStep"),
        "end_step": unique("endStep"),
        "grid_points": unique("numberOfPoints"),
        "grid_type": unique("gridType"),
        "grid_Ni": unique("Ni"),
        "grid_Nj": unique("Nj"),
        "grid_spacing_i": unique("iDirectionIncrementInDegrees"),
        "grid_spacing_j": unique("jDirectionIncrementInDegrees"),
        "centre": unique("centre"),
        "subcentre": unique("subCentre"),
        "GRIB_edition": unique("edition"),
        "product_definition_template": unique(
            "productDefinitionTemplateNumber"
        ),
        "level_type": unique("typeOfLevel"),
        "data_type": unique("dataType"),
        "generating_process": unique("generatingProcessIdentifier"),
        "status": "Inspected"
    })

grib_output = base / "product_grib_technical_specs.csv"
pd.DataFrame(grib_records).to_csv(grib_output, index=False)

print("\nTECHNICAL SPECIFICATION INSPECTION COMPLETE")
print("Raster report:", raster_output)
print("Raster records:", len(raster_records))
print("GRIB report:", grib_output)
print("GRIB records:", len(grib_records))

print("\nGRIB SUMMARY:")
if grib_records:
    print(pd.DataFrame(grib_records)[
        ["file", "message_count", "variables", "units", "status"]
    ].to_string(index=False))

print("\nRASTER ERRORS:")
errors = [
    r for r in raster_records
    if r.get("status") != "Inspected"
]
print(pd.DataFrame(errors).to_string(index=False) if errors else "None")
