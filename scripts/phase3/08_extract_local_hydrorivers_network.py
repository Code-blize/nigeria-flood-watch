#!/usr/bin/env python3
"""
Extract the HydroRIVERS reaches that intersect a true 5 km buffer around the
Lokoja 100 m prediction grid.

The earlier bbox-only subset included reaches in the rectangular corners
outside the actual buffered study area. This script applies an exact
geometry intersection after reading the bounded regional subset.

Output is a candidate major-channel network, not a complete inventory of
all local streams. HydroRIVERS v1.0 is derived from HydroSHEDS at 15
arc-second (~500 m) resolution and applies catchment/discharge thresholds.

Run from repository root:
    python scripts/phase3/08_extract_local_hydrorivers_network.py
"""

from datetime import datetime, timezone
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

GRID_PATH = Path("data/processed/ml/candidate_grids/grid_100m.gpkg")
HYDRORIVERS_PATH = Path(
    "data/raw/hydrorivers/extracted/"
    "HydroRIVERS_v10_af_shp/HydroRIVERS_v10_af.shp"
)
OUTPUT_DIR = Path("data/processed/ml/features/static")
OUTPUT_GPKG = OUTPUT_DIR / "lokoja_hydrorivers_5km_buffer_candidate.gpkg"
OUTPUT_CSV = OUTPUT_DIR / "lokoja_hydrorivers_network_summary.csv"
OUTPUT_JSON = OUTPUT_DIR / "lokoja_hydrorivers_network_metadata.json"

TARGET_CRS = "EPSG:32632"
BUFFER_M = 5000


def main() -> None:
    for path in (GRID_PATH, HYDRORIVERS_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required input not found: {path}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Reading prediction grid...")
    grid = gpd.read_file(GRID_PATH)
    if grid.empty:
        raise ValueError("Prediction grid is empty.")
    grid = grid.to_crs(TARGET_CRS)

    grid_union = grid.geometry.union_all()
    buffered_study_area = grid_union.buffer(BUFFER_M)

    # Read the source subset using a bounding box, then apply exact
    # buffered-study-area intersection after reprojection.
    bounds_wgs84 = gpd.GeoSeries(
        [buffered_study_area], crs=TARGET_CRS
    ).to_crs("EPSG:4326").total_bounds
    west, south, east, north = bounds_wgs84

    print("Reading HydroRIVERS source subset...")
    candidates = gpd.read_file(
        HYDRORIVERS_PATH,
        bbox=(west, south, east, north),
    )

    if candidates.empty:
        raise RuntimeError("No HydroRIVERS features in buffered grid extent.")

    candidates = candidates.to_crs(TARGET_CRS)

    required_fields = {
        "HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM",
        "CATCH_SKM", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS", "ORD_FLOW",
    }
    missing = required_fields.difference(candidates.columns)
    if missing:
        raise ValueError(f"HydroRIVERS fields missing: {sorted(missing)}")

    exact_mask = candidates.geometry.intersects(buffered_study_area)
    local = candidates.loc[exact_mask].copy()

    if local.empty:
        raise RuntimeError(
            "No HydroRIVERS reaches intersect the exact 5 km grid buffer."
        )

    if local["HYRIV_ID"].duplicated().any():
        duplicates = local.loc[
            local["HYRIV_ID"].duplicated(), "HYRIV_ID"
        ].tolist()
        raise ValueError(f"Duplicate HYRIV_ID values: {duplicates[:10]}")

    if (~local.geometry.is_valid).any() or local.geometry.is_empty.any():
        raise ValueError("Invalid or empty geometry found in local network.")

    local["distance_to_prediction_grid_m"] = (
        local.geometry.distance(grid_union)
    )
    local["intersects_prediction_grid"] = (
        local.geometry.intersects(grid_union)
    )
    local["geometry_length_km_epsg32632"] = (
        local.geometry.length / 1000.0
    )

    local = local.sort_values(
        ["MAIN_RIV", "HYRIV_ID"]
    ).reset_index(drop=True)

    print("\n=== EXACT LOCAL NETWORK ===")
    print("Prediction grid cells:", len(grid))
    print("Buffer distance (m):", BUFFER_M)
    print("HydroRIVERS features read by bounding box:", len(candidates))
    print("HydroRIVERS reaches intersecting exact buffer:", len(local))
    print("Unique HYRIV_ID:", local["HYRIV_ID"].nunique())
    print("Unique MAIN_RIV:", local["MAIN_RIV"].nunique())
    print("Invalid geometries:", int((~local.geometry.is_valid).sum()))
    print("Empty geometries:", int(local.geometry.is_empty.sum()))
    print("Reaches intersecting prediction grid:",
          int(local["intersects_prediction_grid"].sum()))
    print("Nearest distance to grid (m):",
          round(float(local["distance_to_prediction_grid_m"].min()), 2))
    print("Farthest distance to grid (m):",
          round(float(local["distance_to_prediction_grid_m"].max()), 2))

    print("\n=== NETWORK GROUPS ===")
    grouped = local.groupby("MAIN_RIV", dropna=False)
    summary_rows = []

    for main_id, group in grouped:
        row = {
            "MAIN_RIV": int(main_id),
            "reach_count": int(len(group)),
            "intersecting_grid_reach_count": int(
                group["intersects_prediction_grid"].sum()
            ),
            "sum_source_LENGTH_KM": float(group["LENGTH_KM"].sum()),
            "sum_projected_geometry_length_KM": float(
                group["geometry_length_km_epsg32632"].sum()
            ),
            "minimum_grid_distance_m": float(
                group["distance_to_prediction_grid_m"].min()
            ),
            "maximum_grid_distance_m": float(
                group["distance_to_prediction_grid_m"].max()
            ),
            "min_CATCH_SKM": float(group["CATCH_SKM"].min()),
            "max_CATCH_SKM": float(group["CATCH_SKM"].max()),
            "min_DIS_AV_CMS": float(group["DIS_AV_CMS"].min()),
            "max_DIS_AV_CMS": float(group["DIS_AV_CMS"].max()),
            "HYRIV_IDs": ";".join(str(int(v)) for v in group["HYRIV_ID"]),
        }
        summary_rows.append(row)

        print(
            f"MAIN_RIV {main_id}: {len(group)} reaches; "
            f"{row['intersecting_grid_reach_count']} intersect grid; "
            f"nearest distance {row['minimum_grid_distance_m']:.1f} m"
        )

    print("\n=== LOCAL ATTRIBUTE SUMMARY ===")
    for field in [
        "LENGTH_KM", "CATCH_SKM", "DIS_AV_CMS",
        "ORD_STRA", "ORD_CLAS", "ORD_FLOW",
    ]:
        print(f"\n{field}")
        print(local[field].describe().round(3).to_string())

    local.to_file(
        OUTPUT_GPKG,
        layer="hydrorivers_local_candidate",
        driver="GPKG",
    )
    pd.DataFrame(summary_rows).to_csv(OUTPUT_CSV, index=False)

    metadata = {
        "dataset": "HydroRIVERS v1.0 Africa",
        "provider_project": "HydroSHEDS / WWF",
        "source_path": str(HYDRORIVERS_PATH),
        "source_crs": "EPSG:4326",
        "output_crs": TARGET_CRS,
        "source_grid_resolution": "15 arc-seconds (~500 m at equator)",
        "source_selection_criteria": (
            "Upstream catchment area >10 km2 OR long-term average "
            "natural discharge >0.1 m3/s, or both"
        ),
        "study_grid": str(GRID_PATH),
        "buffer_distance_m": BUFFER_M,
        "selection_method": (
            "Full HydroRIVERS reaches whose geometries intersect the exact "
            "5 km buffer around the union of the candidate 100 m grid cells"
        ),
        "bbox_prefilter_wgs84": [
            float(west), float(south), float(east), float(north)
        ],
        "candidate_reaches_read": int(len(candidates)),
        "selected_reaches": int(len(local)),
        "unique_HYRIV_ID": int(local["HYRIV_ID"].nunique()),
        "unique_MAIN_RIV": int(local["MAIN_RIV"].nunique()),
        "selected_MAIN_RIV_ids": [
            int(v) for v in sorted(local["MAIN_RIV"].dropna().unique())
        ],
        "reaches_intersecting_grid": int(
            local["intersects_prediction_grid"].sum()
        ),
        "retrieved_or_processed_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "outputs": {
            "geopackage": str(OUTPUT_GPKG),
            "summary_csv": str(OUTPUT_CSV),
        },
        "limitations": [
            "HydroRIVERS is a candidate mapped major-channel network, not a "
            "complete inventory of local waterways.",
            "Its source hydrography is approximately 500 m resolution.",
            "Small streams below product extraction thresholds may be absent.",
            "MAIN_RIV is a network outlet identifier, not a river-name field.",
            "Spatial overlap with Copernicus event-product polygons is a "
            "consistency check, not proof of local centreline accuracy."
        ],
        "use_recommendation": (
            "Candidate source for a feature explicitly named "
            "distance_to_HydroRIVERS_channel_m after local visual review."
        ),
    }
    OUTPUT_JSON.write_text(json.dumps(metadata, indent=2))

    print("\n=== SAVED OUTPUTS ===")
    print(OUTPUT_GPKG)
    print(OUTPUT_CSV)
    print(OUTPUT_JSON)


if __name__ == "__main__":
    main()
