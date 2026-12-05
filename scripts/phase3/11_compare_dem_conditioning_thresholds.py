#!/usr/bin/env python3
"""
Compare PyFlwDir depression-conditioning sensitivity across pour-point
depth limits. Diagnostic only: no raster outputs are written.

For each max_depth scenario, PyFlwDir fills depressions shallower than the
configured threshold and retains depressions at or above the threshold as
pits. max_depth=-1 means full filling.

Fixed settings:
- D8 flow routing
- outlets='edge'
- connectivity=8
- elevation and horizontal units in metres
- valid DEM edge cells are treated as outlets

Run from repository root:
    python scripts/phase3/11_compare_dem_conditioning_thresholds.py
"""

from datetime import datetime, timezone
import gc
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyflwdir import dem

INPUT = Path("data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif")
OUTPUT_DIR = Path("data/processed/ml")
OUTPUT_CSV = OUTPUT_DIR / "dem_conditioning_threshold_sensitivity.csv"
OUTPUT_JSON = OUTPUT_DIR / "dem_conditioning_threshold_sensitivity_metadata.json"

NODATA_FALLBACK = -9999.0
CONNECTIVITY = 8
OUTLETS = "edge"
THRESHOLDS_M = (1.0, 2.0, 5.0, 10.0, 20.0, -1.0)
REPORT_THRESHOLDS_M = (0.01, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0)


def main() -> None:
    if not INPUT.exists():
        raise FileNotFoundError(f"Input DEM not found: {INPUT}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Reading DEM:", INPUT)
    with rasterio.open(INPUT) as src:
        if src.count != 1:
            raise ValueError("Expected a single-band elevation raster.")
        if src.crs is None or src.crs.to_epsg() != 32632:
            raise ValueError(f"Expected EPSG:32632; found {src.crs}.")
        if not np.isclose(abs(src.transform.a), 30.0, atol=1e-6):
            raise ValueError("Expected 30 m pixel width.")
        if not np.isclose(abs(src.transform.e), 30.0, atol=1e-6):
            raise ValueError("Expected 30 m pixel height.")

        elevation = src.read(1).astype(np.float32, copy=False)
        source_nodata = (
            src.nodata if src.nodata is not None else NODATA_FALLBACK
        )
        transform = src.transform
        raster_shape = elevation.shape
        bounds = tuple(float(v) for v in src.bounds)
        crs = src.crs.to_string()

    valid = np.isfinite(elevation) & (
        elevation != np.float32(source_nodata)
    )
    valid_count = int(valid.sum())
    if valid_count == 0:
        raise ValueError("No valid DEM cells.")

    print("\n=== DEM ===")
    print("Shape:", raster_shape)
    print("Valid cells:", f"{valid_count:,}")
    print("NoData cells:", f"{int((~valid).sum()):,}")
    print("CRS:", crs)
    print("Bounds:", bounds)
    print("Settings: connectivity=8, outlets='edge'")

    results = []

    for threshold in THRESHOLDS_M:
        label = "full_fill" if threshold < 0 else f"{threshold:g}_m"
        print(f"\n=== CONDITIONING SCENARIO: {label} ===")
        print("Running PyFlwDir fill_depressions...")

        filled, d8 = dem.fill_depressions(
            elevtn=elevation,
            outlets=OUTLETS,
            nodata=float(source_nodata),
            max_depth=float(threshold),
            connectivity=CONNECTIVITY,
        )

        if filled.shape != elevation.shape or d8.shape != elevation.shape:
            raise RuntimeError(
                f"Unexpected output shape for scenario {label}."
            )

        delta = (
            filled[valid].astype(np.float64)
            - elevation[valid].astype(np.float64)
        )
        # Ignore float-rounding noise below 1 cm.
        delta[np.abs(delta) < 0.01] = 0.0
        positive = delta[delta > 0.0]

        row = {
            "scenario": label,
            "max_depth_parameter_m": float(threshold),
            "connectivity": CONNECTIVITY,
            "outlets": OUTLETS,
            "valid_dem_cells": valid_count,
            "cells_changed_at_least_0_01m": int(positive.size),
            "percent_valid_cells_changed": (
                float(positive.size / valid_count * 100.0)
            ),
            "maximum_fill_depth_m": (
                float(positive.max()) if positive.size else 0.0
            ),
            "mean_fill_depth_changed_cells_m": (
                float(positive.mean()) if positive.size else 0.0
            ),
            "d8_pit_code_0_cells": int((d8[valid] == 0).sum()),
            "d8_pit_code_255_cells": int((d8[valid] == 255).sum()),
            "d8_total_pit_cells": int(
                np.isin(d8[valid], np.array([0, 255], dtype=np.uint8)).sum()
            ),
            "d8_nodata_code_247_cells_within_valid_dem": int(
                (d8[valid] == 247).sum()
            ),
        }

        if positive.size:
            percentiles = np.percentile(
                positive, [25, 50, 75, 90, 95, 99]
            )
            for name, value in zip(
                ("p25", "p50", "p75", "p90", "p95", "p99"),
                percentiles,
            ):
                row[f"fill_depth_{name}_m"] = float(value)
        else:
            for name in ("p25", "p50", "p75", "p90", "p95", "p99"):
                row[f"fill_depth_{name}_m"] = 0.0

        for report_threshold in REPORT_THRESHOLDS_M:
            key = f"cells_filled_more_than_{str(report_threshold).replace('.', 'p')}m"
            row[key] = int((delta > report_threshold).sum())

        results.append(row)

        print("Cells changed >= 1 cm:", f"{positive.size:,}")
        print(
            "Percentage changed:",
            f"{row['percent_valid_cells_changed']:.4f}%",
        )
        print("Maximum fill depth (m):",
              f"{row['maximum_fill_depth_m']:.3f}")
        print("Mean fill depth among changed cells (m):",
              f"{row['mean_fill_depth_changed_cells_m']:.3f}")
        print("D8 pit-code 0 cells:", f"{row['d8_pit_code_0_cells']:,}")
        print("D8 pit-code 255 cells:", f"{row['d8_pit_code_255_cells']:,}")
        print("Total D8 pit cells (0 + 255):", f"{row['d8_total_pit_cells']:,}")

        # Release scenario arrays before the next full-raster run.
        del filled, d8, delta, positive
        gc.collect()

    frame = pd.DataFrame(results)
    frame.to_csv(OUTPUT_CSV, index=False)

    metadata = {
        "purpose": (
            "Diagnostic sensitivity analysis of DEM depression conditioning; "
            "does not select or approve a final hydrological conditioning method."
        ),
        "input_dem": str(INPUT),
        "input_dataset": "USGS/SRTMGL1_003",
        "input_crs": crs,
        "input_bounds": bounds,
        "input_shape_rows_cols": list(raster_shape),
        "input_valid_cell_count": valid_count,
        "horizontal_resolution_m": 30.0,
        "vertical_unit_assumption": "metres, based on source export metadata",
        "library": "PyFlwDir",
        "library_version": "0.5.12",
        "algorithm": "Wang-Liu depression filling with D8 flow directions",
        "outlets": OUTLETS,
        "connectivity": CONNECTIVITY,
        "max_depth_scenarios_m": list(THRESHOLDS_M),
        "full_fill_sentinel": -1.0,
        "interpretation": (
            "For positive max_depth values, depressions with pour-point depth "
            "greater than or equal to the threshold are retained as pits. "
            "A negative value fully fills depressions."
        ),
        "minimum_reported_change_m": 0.01,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_csv": str(OUTPUT_CSV),
        "limitations": [
            "Valid DEM edges are assumed to be drainage outlets by this setup.",
            "The 5 km DEM buffer may truncate upstream contributing areas.",
            "Depressions can represent real terrain, water bodies, artifacts, "
            "or data noise; this audit does not classify their cause.",
            "A threshold cannot be selected from fill-depth statistics alone.",
            "D8 zero-code counts are reported as diagnostics and are not "
            "automatically interpreted as independent real-world sinks."
        ],
    }
    OUTPUT_JSON.write_text(json.dumps(metadata, indent=2))

    print("\n=== SENSITIVITY SUMMARY ===")
    display_cols = [
        "scenario",
        "cells_changed_at_least_0_01m",
        "percent_valid_cells_changed",
        "maximum_fill_depth_m",
        "mean_fill_depth_changed_cells_m",
        "d8_pit_code_0_cells",
        "d8_pit_code_255_cells",
        "d8_total_pit_cells",
    ]
    print(frame[display_cols].round(4).to_string(index=False))

    print("\n=== SAVED DIAGNOSTIC OUTPUTS ===")
    print(OUTPUT_CSV)
    print(OUTPUT_JSON)
    print(
        "\nNo conditioned DEM, flow-direction raster, flow-accumulation "
        "raster, or HAND raster was saved."
    )


if __name__ == "__main__":
    main()
