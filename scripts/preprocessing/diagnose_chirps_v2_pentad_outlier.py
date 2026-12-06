#!/usr/bin/env python3
"""Diagnose the single CHIRPS v2 preliminary pentad/daily mismatch.

Target:
  Pentad: 2018-09-11 through 2018-09-15
  Current audit outlier: AOI row 0, column 0

Reads existing original preliminary daily GeoTIFFs and the matching
preliminary pentad GeoTIFF. It does not download, modify, or overwrite
any source raster.

Run from the NigeriaFloodWatch repository root:
  python scripts/preprocessing/diagnose_chirps_v2_pentad_outlier.py

Outputs:
  data/raw/chirps/v2_prelim_original_pentad/2018/
    sep11_15_pixel_diagnostic.csv
    sep11_15_pixel_diagnostic.json
"""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import from_bounds

ROOT = Path.cwd()
DAILY_DIR = ROOT / "data/raw/chirps/v2_prelim_original_daily/2018"
DAILY_MANIFEST = DAILY_DIR / "download_manifest.csv"
PENTAD_DIR = ROOT / "data/raw/chirps/v2_prelim_original_pentad/2018"
PENTAD_MANIFEST = PENTAD_DIR / "pentad_download_manifest.csv"

PENTAD_START = "2018-09-11"
PENTAD_END = "2018-09-15"
PENTAD_PATH = PENTAD_DIR / "chirps-v2.0.2018.09.3.tif"

AOI_BOUNDS_WGS84 = (
    6.550029961546126,
    7.60003476454207,
    6.9500317912588665,
    8.00003659425481,
)


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def read_manifest(path: Path, key: str) -> dict[str, dict[str, str]]:
    if not path.exists():
        fail(f"Manifest not found: {path}")
    df = pd.read_csv(path, dtype=str).fillna("")
    if key not in df.columns:
        fail(f"Manifest {path.name} has no '{key}' column. Found: {list(df.columns)}")
    return {str(row[key]): row for row in df.to_dict("records")}


def get_window(ds: rasterio.io.DatasetReader):
    window = from_bounds(*AOI_BOUNDS_WGS84, transform=ds.transform)
    return window.round_offsets().round_lengths()


def matches_grid(ds: rasterio.io.DatasetReader, reference: dict[str, Any]) -> bool:
    return (
        ds.crs == reference["crs"]
        and ds.width == reference["width"]
        and ds.height == reference["height"]
        and np.allclose(tuple(ds.transform), tuple(reference["transform"]), rtol=0, atol=1e-10)
    )


def main() -> None:
    if not DAILY_DIR.exists():
        fail(f"Daily raster directory not found: {DAILY_DIR}")
    if not PENTAD_PATH.exists():
        fail(f"Pentad raster not found: {PENTAD_PATH}")

    daily_meta = read_manifest(DAILY_MANIFEST, "date")
    pentad_meta = read_manifest(PENTAD_MANIFEST, "filename")

    dates = pd.date_range(PENTAD_START, PENTAD_END, freq="D")
    daily_arrays: list[np.ndarray] = []
    daily_valid_masks: list[np.ndarray] = []
    daily_headers: list[dict[str, Any]] = []
    grid_reference: dict[str, Any] | None = None
    ao_window = None

    for ts in dates:
        day = ts.strftime("%Y-%m-%d")
        name = f"chirps-v2.0.{ts.year}.{ts.month:02d}.{ts.day:02d}.tif"
        path = DAILY_DIR / name
        if not path.exists():
            fail(f"Missing daily raster: {path}")

        with rasterio.open(path) as ds:
            if ds.count != 1:
                fail(f"{name}: expected one band, found {ds.count}")
            if grid_reference is not None and not matches_grid(ds, grid_reference):
                fail(f"{name}: grid differs from the other daily rasters")
            if grid_reference is None:
                grid_reference = {
                    "crs": ds.crs,
                    "width": ds.width,
                    "height": ds.height,
                    "transform": ds.transform,
                }
                ao_window = get_window(ds)

            arr = ds.read(1, window=ao_window, masked=True)
            values = np.asarray(arr.filled(np.nan), dtype=np.float64)
            valid = (~np.ma.getmaskarray(arr)) & np.isfinite(values)
            daily_arrays.append(values)
            daily_valid_masks.append(valid)

        meta = daily_meta.get(day, {})
        daily_headers.append({
            "date": day,
            "filename": name,
            "server_last_modified": meta.get("server_last_modified", ""),
            "server_etag": meta.get("server_etag", ""),
        })

    with rasterio.open(PENTAD_PATH) as pds:
        if pds.count != 1:
            fail(f"Pentad raster must have one band; found {pds.count}")
        if grid_reference is None or not matches_grid(pds, grid_reference):
            fail("Pentad raster grid does not match daily raster grid")
        pwindow = get_window(pds)
        parr = pds.read(1, window=pwindow, masked=True)
        pentad_values = np.asarray(parr.filled(np.nan), dtype=np.float64)
        pentad_valid = (~np.ma.getmaskarray(parr)) & np.isfinite(pentad_values)
        transform = pds.transform
        pds_grid = {
            "crs": str(pds.crs),
            "width": pds.width,
            "height": pds.height,
            "transform": list(tuple(pds.transform)),
        }

    stack = np.stack(daily_arrays, axis=0)
    valid_stack = np.stack(daily_valid_masks, axis=0)
    daily_valid_count = valid_stack.sum(axis=0)
    all_daily_valid = daily_valid_count == len(dates)
    valid = all_daily_valid & pentad_valid

    daily_sum = np.sum(np.where(valid_stack, stack, 0.0), axis=0)
    difference = daily_sum - pentad_values
    abs_difference = np.abs(difference)

    if daily_sum.shape != pentad_values.shape:
        fail(f"AOI shape mismatch: daily {daily_sum.shape}, pentad {pentad_values.shape}")

    rows: list[dict[str, Any]] = []
    h, w = daily_sum.shape
    for r in range(h):
        for c in range(w):
            # Convert the AOI-window pixel centre to geographic coordinates.
            global_col = float(ao_window.col_off) + c + 0.5
            global_row = float(ao_window.row_off) + r + 0.5
            lon, lat = transform * (global_col, global_row)
            row: dict[str, Any] = {
                "aoi_row": r,
                "aoi_col": c,
                "pixel_center_lon": float(lon),
                "pixel_center_lat": float(lat),
                "daily_valid_days": int(daily_valid_count[r, c]),
                "all_daily_inputs_valid": bool(all_daily_valid[r, c]),
                "pentad_valid": bool(pentad_valid[r, c]),
            }
            for i, ts in enumerate(dates):
                row[f"rain_{ts.strftime('%Y%m%d')}_mm"] = (
                    float(stack[i, r, c]) if valid_stack[i, r, c] else None
                )
            row["daily_sum_mm"] = float(daily_sum[r, c]) if all_daily_valid[r, c] else None
            row["pentad_mm"] = float(pentad_values[r, c]) if pentad_valid[r, c] else None
            row["difference_daily_minus_pentad_mm"] = (
                float(difference[r, c]) if valid[r, c] else None
            )
            row["absolute_difference_mm"] = (
                float(abs_difference[r, c]) if valid[r, c] else None
            )
            rows.append(row)

    out_csv = PENTAD_DIR / "sep11_15_pixel_diagnostic.csv"
    out_json = PENTAD_DIR / "sep11_15_pixel_diagnostic.json"
    df = pd.DataFrame(rows)
    df.to_csv(out_csv, index=False, float_format="%.10f")

    outlier = df[(df["aoi_row"] == 0) & (df["aoi_col"] == 0)].iloc[0].to_dict()
    valid_abs = df.loc[df["absolute_difference_mm"].notna(), "absolute_difference_mm"].to_numpy()
    valid_diff = df.loc[df["difference_daily_minus_pentad_mm"].notna(),
                        "difference_daily_minus_pentad_mm"].to_numpy()

    pentad_entry = pentad_meta.get(PENTAD_PATH.name, {})
    summary = {
        "report_name": "CHIRPS v2 preliminary pentad outlier diagnostic",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "daily_source_branch": "global_daily/tifs/p05 (original daily; not fixed)",
        "pentad_source_branch": "prelim/global_pentad/tifs (preliminary; not final)",
        "pentad_window": {"start": PENTAD_START, "end": PENTAD_END},
        "pentad_file": str(PENTAD_PATH),
        "pentad_server_last_modified": pentad_entry.get("server_last_modified", ""),
        "pentad_server_etag": pentad_entry.get("server_etag", ""),
        "daily_file_server_metadata": daily_headers,
        "grid": pds_grid,
        "aoi_shape": [int(h), int(w)],
        "valid_pixels": int(valid.sum()),
        "invalid_daily_or_pentad_pixels": int((~valid).sum()),
        "comparison_statistics": {
            "mean_signed_difference_mm_daily_minus_pentad": float(np.mean(valid_diff)) if len(valid_diff) else None,
            "mean_absolute_difference_mm": float(np.mean(valid_abs)) if len(valid_abs) else None,
            "max_absolute_difference_mm": float(np.max(valid_abs)) if len(valid_abs) else None,
            "rmse_mm": float(np.sqrt(np.mean(valid_diff ** 2))) if len(valid_diff) else None,
            "pixels_abs_difference_gt_0_01_mm": int(np.sum(valid_abs > 0.01)),
        },
        "known_outlier_aoi_row0_col0": outlier,
        "interpretation_note": (
            "AOI row/column are indices within the 8x8 Lokoja AOI window. "
            "This diagnostic identifies the five daily contributions and exact location "
            "of the previously detected one-pixel difference; it does not determine why "
            "the source products differ."
        ),
        "outputs": {
            "pixel_csv": str(out_csv),
            "diagnostic_json": str(out_json),
        },
    }

    out_json.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    print("CHIRPS v2 preliminary pentad outlier diagnostic")
    print(f"Pentad: {PENTAD_START} through {PENTAD_END}")
    print(f"Valid pixels: {valid.sum()} / {h*w}")
    print(f"Outlier cell (AOI row 0, col 0):")
    daily_outlier_values = [outlier["rain_" + ts.strftime("%Y%m%d") + "_mm"] for ts in dates]
    print(f"  Daily values: {daily_outlier_values}")
    print(f"  Daily sum: {outlier['daily_sum_mm']} mm")
    print(f"  Pentad: {outlier['pentad_mm']} mm")
    print(f"  Difference: {outlier['difference_daily_minus_pentad_mm']} mm")
    print(f"CSV: {out_csv}")
    print(f"JSON: {out_json}")


if __name__ == "__main__":
    main()
