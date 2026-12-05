#!/usr/bin/env python3
"""
Calculate centroid-to-nearest-HydroRIVERS-channel distance for every
100 m Lokoja candidate grid cell.

The source network is the selected HydroRIVERS v1.0 candidate network within
the exact 5 km buffer around the prediction grid.

Feature:
    distance_to_hydrorivers_channel_m

Distance is calculated in EPSG:32632 from each grid-cell centroid to the
nearest mapped HydroRIVERS line geometry. The nearest HYRIV_ID and MAIN_RIV
are retained for traceability. This is distance to the mapped candidate
network, not a complete distance to every real-world waterway.

Run from repository root:
    python scripts/phase3/09_calculate_hydrorivers_distance.py
"""

from datetime import datetime, timezone
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

GRID_PATH = Path("data/processed/ml/candidate_grids/grid_100m.gpkg")
RIVERS_PATH = Path(
    "data/processed/ml/features/static/"
    "lokoja_hydrorivers_5km_buffer_candidate.gpkg"
)
OUTPUT_DIR = Path("data/processed/ml/features/static")
OUTPUT_CSV = OUTPUT_DIR / "distance_to_hydrorivers_channel_m.csv"
OUTPUT_METADATA = OUTPUT_DIR / "distance_to_hydrorivers_channel_metadata.json"

CRS = "EPSG:32632"
EXPECTED_GRID_CELLS = 320626


def main() -> None:
    for path in (GRID_PATH, RIVERS_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required input not found: {path}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Reading candidate prediction grid...")
    grid = gpd.read_file(GRID_PATH)
    if grid.empty:
        raise ValueError("Prediction grid is empty.")
    if "cell_id" not in grid.columns:
        raise ValueError("Prediction grid has no cell_id field.")
    if grid["cell_id"].isna().any():
        raise ValueError("Prediction grid contains null cell_id values.")
    if grid["cell_id"].duplicated().any():
        raise ValueError("Prediction grid cell_id values are not unique.")
    if len(grid) != EXPECTED_GRID_CELLS:
        raise ValueError(
            f"Expected {EXPECTED_GRID_CELLS:,} grid cells; found {len(grid):,}."
        )

    grid = grid.to_crs(CRS)
    if grid.geometry.isna().any() or grid.geometry.is_empty.any():
        raise ValueError("Prediction grid contains missing/empty geometry.")
    if (~grid.geometry.is_valid).any():
        raise ValueError("Prediction grid contains invalid geometry.")

    print("Reading selected HydroRIVERS candidate network...")
    rivers = gpd.read_file(RIVERS_PATH)
    if rivers.empty:
        raise ValueError("Selected HydroRIVERS network is empty.")

    required_river_fields = {"HYRIV_ID", "MAIN_RIV"}
    missing = required_river_fields.difference(rivers.columns)
    if missing:
        raise ValueError(f"River network is missing fields: {sorted(missing)}")
    if rivers["HYRIV_ID"].isna().any():
        raise ValueError("River network contains null HYRIV_ID values.")
    if rivers["HYRIV_ID"].duplicated().any():
        raise ValueError("River network contains duplicate HYRIV_ID values.")
    if rivers.geometry.isna().any() or rivers.geometry.is_empty.any():
        raise ValueError("River network contains missing/empty geometry.")
    if (~rivers.geometry.is_valid).any():
        raise ValueError("River network contains invalid geometry.")

    rivers = rivers.to_crs(CRS).reset_index(drop=True)

    print("\n=== INPUT CHECKS ===")
    print("Grid cells:", len(grid))
    print("Unique grid cell IDs:", grid["cell_id"].nunique())
    print("River reaches:", len(rivers))
    print("Unique HYRIV_ID:", rivers["HYRIV_ID"].nunique())
    print("River network MAIN_RIV IDs:",
          sorted(int(v) for v in rivers["MAIN_RIV"].dropna().unique()))
    print("Working CRS:", CRS)

    # Use centroids because the feature is explicitly defined for the
    # representative point of each 100 m grid cell.
    centroids = grid[["cell_id", "geometry"]].copy()
    centroids["geometry"] = centroids.geometry.centroid
    centroids = centroids.set_geometry("geometry")

    river_lookup = rivers[["HYRIV_ID", "MAIN_RIV", "geometry"]].copy()

    print("\nCalculating nearest-channel distances with GeoPandas spatial index...")
    nearest = gpd.sjoin_nearest(
        centroids,
        river_lookup,
        how="left",
        distance_col="distance_to_hydrorivers_channel_m",
    )

    if nearest["HYRIV_ID"].isna().any():
        missing_cells = int(nearest["HYRIV_ID"].isna().sum())
        raise RuntimeError(
            f"No nearest river reach assigned for {missing_cells} grid cells."
        )

    # sjoin_nearest can return multiple equal-distance ties. Pick the
    # smallest HYRIV_ID deterministically after sorting by distance and ID.
    nearest["HYRIV_ID"] = pd.to_numeric(
        nearest["HYRIV_ID"], errors="raise"
    ).astype("int64")
    nearest["MAIN_RIV"] = pd.to_numeric(
        nearest["MAIN_RIV"], errors="coerce"
    ).astype("Int64")

    nearest = nearest.sort_values(
        ["cell_id", "distance_to_hydrorivers_channel_m", "HYRIV_ID"],
        kind="mergesort",
    )
    nearest = nearest.drop_duplicates(subset=["cell_id"], keep="first")

    output = nearest[
        [
            "cell_id",
            "distance_to_hydrorivers_channel_m",
            "HYRIV_ID",
            "MAIN_RIV",
        ]
    ].copy()

    output = output.rename(
        columns={
            "HYRIV_ID": "nearest_HYRIV_ID",
            "MAIN_RIV": "nearest_MAIN_RIV",
        }
    ).sort_values("cell_id").reset_index(drop=True)

    if len(output) != EXPECTED_GRID_CELLS:
        raise RuntimeError(
            f"Expected one row per {EXPECTED_GRID_CELLS:,} cells; "
            f"got {len(output):,}."
        )
    if output["cell_id"].duplicated().any():
        raise RuntimeError("Output contains duplicate cell IDs.")
    if output["distance_to_hydrorivers_channel_m"].isna().any():
        raise RuntimeError("Output contains null distances.")
    if (output["distance_to_hydrorivers_channel_m"] < 0).any():
        raise RuntimeError("Negative distance found.")

    output.to_csv(OUTPUT_CSV, index=False)

    distances = output["distance_to_hydrorivers_channel_m"].to_numpy()
    summary = {
        "feature_name": "distance_to_hydrorivers_channel_m",
        "definition": (
            "Euclidean distance from each 100 m grid-cell centroid to the "
            "nearest mapped HydroRIVERS line in the selected local candidate "
            "network."
        ),
        "unit": "m",
        "grid": str(GRID_PATH),
        "source_network": str(RIVERS_PATH),
        "source_dataset": "HydroRIVERS v1.0 Africa",
        "source_crs": "EPSG:4326",
        "processing_crs": CRS,
        "source_native_resolution": "15 arc-seconds (~500 m)",
        "distance_method": "GeoPandas sjoin_nearest using projected line geometry",
        "representative_point": "100 m grid-cell centroid",
        "selected_network_rule": (
            "HydroRIVERS reaches intersecting exact 5 km buffer around "
            "union of prediction grid cells"
        ),
        "tie_rule": (
            "If multiple reaches have equal nearest distance, retain the "
            "lowest HYRIV_ID for deterministic one-row-per-cell output."
        ),
        "grid_cell_count": int(len(output)),
        "output_row_count": int(len(output)),
        "unique_cell_ids": int(output["cell_id"].nunique()),
        "valid_distance_count": int(np.isfinite(distances).sum()),
        "minimum_distance_m": float(np.min(distances)),
        "maximum_distance_m": float(np.max(distances)),
        "mean_distance_m": float(np.mean(distances)),
        "median_distance_m": float(np.median(distances)),
        "distance_percentiles_m": {
            str(p): float(np.percentile(distances, p))
            for p in (2, 25, 50, 75, 98)
        },
        "cells_within_100m": int((distances <= 100).sum()),
        "cells_within_500m": int((distances <= 500).sum()),
        "cells_within_1000m": int((distances <= 1000).sum()),
        "cells_within_2000m": int((distances <= 2000).sum()),
        "cells_within_5000m": int((distances <= 5000).sum()),
        "nearest_MAIN_RIV_ids": [
            int(v) for v in sorted(
                output["nearest_MAIN_RIV"].dropna().unique()
            )
        ],
        "nearest_HYRIV_ID_count": int(
            output["nearest_HYRIV_ID"].nunique()
        ),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_csv": str(OUTPUT_CSV),
        "limitations": [
            "HydroRIVERS is a candidate major-channel network, not a complete "
            "local waterway inventory.",
            "The source hydrography is approximately 500 m resolution.",
            "Small streams may be absent from HydroRIVERS.",
            "Distances are to mapped channel lines, not riverbanks or "
            "water-surface edges.",
            "The nearest mapped reach is not proof of the hydrologically "
            "connected or dominant river affecting a cell."
        ],
    }
    OUTPUT_METADATA.write_text(json.dumps(summary, indent=2))

    print("\n=== DISTANCE FEATURE CREATED ===")
    print("Output:", OUTPUT_CSV)
    print("Metadata:", OUTPUT_METADATA)
    print("Rows:", len(output))
    print("Unique cell IDs:", output["cell_id"].nunique())
    print("Valid distances:", int(np.isfinite(distances).sum()))
    print("Minimum (m):", round(float(distances.min()), 3))
    print("Maximum (m):", round(float(distances.max()), 3))
    print("Mean (m):", round(float(distances.mean()), 3))
    print("Median (m):", round(float(np.median(distances)), 3))
    print("Percentiles (2,25,50,75,98):",
          np.percentile(distances, [2, 25, 50, 75, 98]).round(3).tolist())
    print("Cells within 100 m:", int((distances <= 100).sum()))
    print("Cells within 500 m:", int((distances <= 500).sum()))
    print("Cells within 1 km:", int((distances <= 1000).sum()))
    print("Cells within 2 km:", int((distances <= 2000).sum()))
    print("Cells within 5 km:", int((distances <= 5000).sum()))
    print("Nearest MAIN_RIV IDs:", summary["nearest_MAIN_RIV_ids"])
    print("Nearest HYRIV_ID count:", summary["nearest_HYRIV_ID_count"])


if __name__ == "__main__":
    main()
