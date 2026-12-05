#!/usr/bin/env python3
"""
Audit how much the current Lokoja SRTM DEM changes under PyFlwDir's
full-depression-fill scenario.

This is diagnostic only. It does NOT select the final conditioning method
and does NOT write a hydrologically conditioned DEM or flow-direction raster.

PyFlwDir settings for this audit:
- outlets='edge': every valid elevation edge cell is treated as an outlet.
- max_depth=-1: all depressions are filled to their pour points.
- connectivity=8: all eight neighbouring cells are considered.

Run from repository root:
    python scripts/phase3/10_audit_dem_depression_filling.py
"""

from pathlib import Path

import numpy as np
import rasterio
from pyflwdir import dem

INPUT = Path("data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif")
NODATA = -9999.0
FILL_THRESHOLDS_M = (
    0.01, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0
)


def main() -> None:
    if not INPUT.exists():
        raise FileNotFoundError(f"DEM not found: {INPUT}")

    print("Reading elevation DEM:", INPUT)
    with rasterio.open(INPUT) as src:
        if src.count != 1:
            raise ValueError(f"Expected one DEM band; found {src.count}.")
        if src.crs is None or src.crs.to_epsg() != 32632:
            raise ValueError(f"Expected EPSG:32632; got {src.crs}.")
        if not np.isclose(abs(src.transform.a), 30.0, atol=1e-6):
            raise ValueError("Expected 30 m pixel width.")
        if not np.isclose(abs(src.transform.e), 30.0, atol=1e-6):
            raise ValueError("Expected 30 m pixel height.")

        elevation = src.read(1).astype(np.float32, copy=False)
        source_nodata = src.nodata if src.nodata is not None else NODATA
        transform = src.transform
        crs = src.crs
        bounds = src.bounds

    valid = np.isfinite(elevation) & (elevation != np.float32(source_nodata))
    if not valid.any():
        raise ValueError("No valid elevation cells.")

    print("\n=== INPUT ===")
    print("Shape:", elevation.shape)
    print("Valid cells:", int(valid.sum()))
    print("NoData cells:", int((~valid).sum()))
    print("CRS:", crs)
    print("Transform:", transform)
    print("Bounds:", bounds)

    print("\nRunning full-fill diagnostic (max_depth=-1, outlets=edge, "
          "connectivity=8)...")
    filled, d8 = dem.fill_depressions(
        elevtn=elevation,
        outlets="edge",
        nodata=float(source_nodata),
        max_depth=-1.0,
        connectivity=8,
    )

    if filled.shape != elevation.shape or d8.shape != elevation.shape:
        raise RuntimeError("PyFlwDir returned unexpected output dimensions.")

    fill_depth = filled[valid].astype(np.float64) - elevation[valid].astype(
        np.float64
    )

    # Small floating point differences below 1 cm are treated as no change.
    fill_depth[np.abs(fill_depth) < 0.01] = 0.0

    changed = fill_depth > 0.0
    positive = fill_depth[changed]

    print("\n=== FULL-FILL CHANGE AUDIT ===")
    print("Cells changed by at least 1 cm:", int(changed.sum()))
    print(
        "Percentage of valid DEM cells changed:",
        round(100.0 * int(changed.sum()) / int(valid.sum()), 4),
        "%",
    )

    if positive.size:
        print("Maximum fill depth (m):", float(positive.max()))
        print("Mean fill depth among changed cells (m):",
              float(positive.mean()))
        print("Fill-depth percentiles (m):",
              np.percentile(positive, [25, 50, 75, 90, 95, 99]).round(3).tolist())
    else:
        print("No cells required depression filling.")

    print("\n=== CELLS BY FILL-DEPTH THRESHOLD ===")
    for threshold in FILL_THRESHOLDS_M:
        count = int((fill_depth > threshold).sum())
        print(
            f"Depth > {threshold:7.2f} m: {count:>10,} cells "
            f"({100.0 * count / int(valid.sum()):.4f}%)"
        )

    print("\n=== D8 ENCODING CHECK ===")
    codes, counts = np.unique(d8[valid], return_counts=True)
    print("D8 code counts:")
    for code, count in zip(codes.tolist(), counts.tolist()):
        print(f"  {int(code)}: {int(count):,}")

    print(
        "\nThis run is diagnostic only. No conditioned DEM, flow-direction "
        "raster, flow-accumulation raster, or HAND raster has been saved."
    )


if __name__ == "__main__":
    main()
