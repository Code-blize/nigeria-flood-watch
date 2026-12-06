#!/usr/bin/env python3
"""Audit downloaded CHIRPS v2 preliminary original daily GeoTIFFs.

Checks:
- expected file/date coverage (default 2018-08-03 through 2018-09-30)
- manifest status, byte counts and HTTP Last-Modified metadata
- GeoTIFF readability, CRS/grid consistency and band count
- Lokoja sample-AOI values (valid/masked pixels, non-finite and negative values)

This is a local QA step only. It does NOT prove first-publication time, and it does
NOT validate daily-to-pentad totals; that requires the matching preliminary pentad
rasters in a separate step.

Run from the repository root:
  python scripts/preprocessing/audit_chirps_v2_prelim_daily.py

Or specify the data folder:
  python scripts/preprocessing/audit_chirps_v2_prelim_daily.py \
    --data-dir data/raw/chirps/v2_prelim_original_daily/2018
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.windows import from_bounds

DEFAULT_DIR = Path("data/raw/chirps/v2_prelim_original_daily/2018")
DEFAULT_START = date(2018, 8, 3)
DEFAULT_END = date(2018, 9, 30)
# Exact Lokoja 20 km sample-AOI bounds used for the existing CHIRPS sample grid.
DEFAULT_AOI = (6.550029961546126, 7.60003476454207,
               6.9500317912588665, 8.00003659425481)
FILE_RE = re.compile(r"^chirps-v2\.0\.(\d{4})\.(\d{2})\.(\d{2})\.tif$")


def date_range(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def json_safe(value: Any):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, Path):
        return str(value)
    return str(value)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    p.add_argument("--start-date", default=DEFAULT_START.isoformat())
    p.add_argument("--end-date", default=DEFAULT_END.isoformat())
    p.add_argument("--aoi-bounds", nargs=4, type=float, default=DEFAULT_AOI,
                   metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    p.add_argument("--expected-valid-pixels", type=int, default=64)
    args = p.parse_args()

    try:
        start = date.fromisoformat(args.start_date)
        end = date.fromisoformat(args.end_date)
    except ValueError as exc:
        p.error(f"Dates must use YYYY-MM-DD: {exc}")
    if start > end:
        p.error("--start-date must be on or before --end-date")

    data_dir = args.data_dir.expanduser().resolve()
    manifest_path = data_dir / "download_manifest.csv"
    expected_dates = list(date_range(start, end))
    expected_names = {f"chirps-v2.0.{d:%Y.%m.%d}.tif" for d in expected_dates}
    expected_manifest_names = {name + ".gz" for name in expected_names}

    manifest_rows: dict[str, dict[str, str]] = {}
    manifest_errors: list[str] = []
    if not manifest_path.exists():
        manifest_errors.append(f"Manifest not found: {manifest_path}")
    else:
        with manifest_path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                name = row.get("filename", "")
                if name in manifest_rows:
                    manifest_errors.append(f"Duplicate manifest filename: {name}")
                manifest_rows[name] = row

    tif_paths = sorted(data_dir.glob("chirps-v2.0.*.*.*.tif"))
    actual_names = {x.name for x in tif_paths}
    missing_tifs = sorted(expected_names - actual_names)
    unexpected_tifs = sorted(actual_names - expected_names)
    missing_manifest = sorted(expected_manifest_names - set(manifest_rows))
    unexpected_manifest = sorted(set(manifest_rows) - expected_manifest_names)

    per_file: list[dict[str, Any]] = []
    common_grid = None
    grid_mismatches: list[str] = []
    unreadable: list[dict[str, str]] = []
    invalid_count = 0
    last_modified_counter: Counter[str] = Counter()

    west, south, east, north = args.aoi_bounds
    for path in tif_paths:
        match = FILE_RE.match(path.name)
        if not match:
            continue
        day = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        row: dict[str, Any] = {"date": day.isoformat(), "filename": path.name}
        manifest = manifest_rows.get(path.name + ".gz", {})
        row["manifest_status"] = manifest.get("status", "")
        row["server_last_modified"] = manifest.get("server_last_modified", "")
        row["server_etag"] = manifest.get("server_etag", "")
        row["downloaded_at_utc"] = manifest.get("downloaded_at_utc", "")
        if row["server_last_modified"]:
            last_modified_counter[row["server_last_modified"]] += 1

        compressed_path = data_dir / (path.name + ".gz")
        if compressed_path.exists():
            actual_gz_size = compressed_path.stat().st_size
            row["compressed_size_bytes_actual"] = actual_gz_size
            try:
                expected_gz_size = int(manifest.get("http_content_length_bytes") or "")
                row["http_content_length_matches"] = (actual_gz_size == expected_gz_size)
            except ValueError:
                row["http_content_length_matches"] = None
        else:
            row["compressed_file_present"] = False
            row["http_content_length_matches"] = None

        try:
            with rasterio.open(path) as src:
                row.update({
                    "readable": True,
                    "crs": str(src.crs) if src.crs else None,
                    "width": src.width,
                    "height": src.height,
                    "band_count": src.count,
                    "dtype": list(src.dtypes),
                    "nodata": src.nodata,
                    "transform": list(src.transform)[:6],
                    "bounds": [src.bounds.left, src.bounds.bottom,
                               src.bounds.right, src.bounds.top],
                    "resolution": list(src.res),
                })
                grid_key = (str(src.crs), src.width, src.height, src.count,
                            tuple(src.transform), tuple(src.dtypes), src.nodata)
                if common_grid is None:
                    common_grid = grid_key
                elif grid_key != common_grid:
                    grid_mismatches.append(path.name)

                if src.count != 1:
                    row["aoi_check_error"] = f"Expected 1 band, found {src.count}"
                else:
                    win = from_bounds(west, south, east, north, transform=src.transform)
                    win = win.round_offsets().round_lengths()
                    if win.width <= 0 or win.height <= 0:
                        raise ValueError(f"AOI produced empty raster window: {win}")
                    arr = src.read(1, window=win, masked=True)
                    raw = np.asarray(arr.data)
                    mask = np.ma.getmaskarray(arr)
                    valid = ~mask
                    finite = np.isfinite(raw)
                    bad_nonfinite = int(np.count_nonzero(valid & ~finite))
                    finite_valid = valid & finite
                    negatives = int(np.count_nonzero(finite_valid & (raw < 0)))
                    vals = raw[finite_valid]
                    row.update({
                        "aoi_window_shape": [int(arr.shape[0]), int(arr.shape[1])],
                        "aoi_window_bounds": list(src.window_bounds(win)),
                        "aoi_pixel_count": int(arr.size),
                        "aoi_valid_pixels": int(np.count_nonzero(finite_valid)),
                        "aoi_masked_pixels": int(np.count_nonzero(mask)),
                        "aoi_nonfinite_unmasked": bad_nonfinite,
                        "aoi_negative_finite_values": negatives,
                        "aoi_min_mm_day": float(np.min(vals)) if vals.size else None,
                        "aoi_max_mm_day": float(np.max(vals)) if vals.size else None,
                        "aoi_mean_mm_day": float(np.mean(vals)) if vals.size else None,
                    })
                    row["aoi_valid_pixel_count_matches_expected"] = (
                        int(np.count_nonzero(finite_valid)) == args.expected_valid_pixels
                    )
                    if (bad_nonfinite or negatives or vals.size == 0 or
                        int(np.count_nonzero(finite_valid)) != args.expected_valid_pixels):
                        invalid_count += 1
        except Exception as exc:
            row["readable"] = False
            row["error"] = f"{type(exc).__name__}: {exc}"
            unreadable.append({"filename": path.name, "error": row["error"]})
            invalid_count += 1
        per_file.append(row)

    metadata_summary = None
    if common_grid is not None:
        crs, width, height, bands, transform, dtypes, nodata = common_grid
        metadata_summary = {
            "crs": crs, "width": width, "height": height,
            "band_count": bands, "transform": list(transform),
            "dtypes": list(dtypes), "nodata": nodata,
        }

    statuses = Counter(r.get("status", "") for r in manifest_rows.values())
    report = {
        "report_name": "CHIRPS v2 preliminary original daily raster audit",
        "source_branch": "global_daily/tifs/p05 (original; not fixed)",
        "audit_created_utc": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "data_directory": str(data_dir),
        "expected_period": [start.isoformat(), end.isoformat()],
        "expected_file_count": len(expected_dates),
        "actual_geotiff_count": len(tif_paths),
        "manifest_row_count": len(manifest_rows),
        "manifest_status_counts": dict(statuses),
        "missing_geotiffs": missing_tifs,
        "unexpected_geotiffs": unexpected_tifs,
        "missing_manifest_entries": missing_manifest,
        "unexpected_manifest_entries": unexpected_manifest,
        "manifest_errors": manifest_errors,
        "common_grid": metadata_summary,
        "grid_mismatch_files": grid_mismatches,
        "unreadable_files": unreadable,
        "files_with_aoi_value_qa_issues": invalid_count,
        "last_modified_value_counts": dict(last_modified_counter),
        "aoi_bounds_wsen": list(args.aoi_bounds),
        "expected_valid_pixels_in_aoi": args.expected_valid_pixels,
        "daily_raster_checks": per_file,
        "interpretation_limits": [
            "Successful download and TIFF readability do not prove correct product values.",
            "HTTP Last-Modified is current server object metadata; it is not proof of first-publication time.",
            "This audit does not validate daily sums against preliminary pentad totals.",
            "The AOI value checks cover only the Lokoja sample window, not every global raster pixel."
        ]
    }

    report_path = data_dir / "daily_raster_audit_report.json"
    csv_path = data_dir / "daily_raster_audit_by_date.csv"
    report_path.write_text(json.dumps(report, indent=2, default=json_safe), encoding="utf-8")
    if per_file:
        fields = sorted({key for item in per_file for key in item})
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(per_file)

    print("CHIRPS v2 preliminary original daily audit")
    print(f"Expected dates: {start} through {end} ({len(expected_dates)})")
    print(f"GeoTIFFs found: {len(tif_paths)} | manifest rows: {len(manifest_rows)}")
    print(f"Manifest statuses: {dict(statuses)}")
    print(f"Missing GeoTIFFs: {len(missing_tifs)} | unexpected: {len(unexpected_tifs)}")
    print(f"Unreadable GeoTIFFs: {len(unreadable)} | grid mismatches: {len(grid_mismatches)}")
    print(f"Files with AOI QA issues: {invalid_count}")
    print(f"Common grid: {metadata_summary}")
    print(f"Report: {report_path}")
    print(f"Per-date audit: {csv_path}")

    hard_fail = bool(missing_tifs or unexpected_tifs or missing_manifest or
                     unexpected_manifest or manifest_errors or unreadable or
                     grid_mismatches or invalid_count)
    return 1 if hard_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
