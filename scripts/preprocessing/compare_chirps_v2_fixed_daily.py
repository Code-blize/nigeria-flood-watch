#!/usr/bin/env python3
"""Compare CHIRPS v2 original preliminary daily files with the later fixed branch
for 2018-09-11..2018-09-15, focusing on the known one-pixel pentad discrepancy.

This is a diagnostic only. The fixed branch must NOT replace the original
preliminary files in a strict historical as-issued hindcast unless its actual
availability at the prediction cutoff is independently established.

Run from the repository root:
    python scripts/preprocessing/compare_chirps_v2_fixed_daily.py

Outputs:
    data/raw/chirps/v2_prelim_original_pentad/2018/
      fixed_daily_comparison.csv
      fixed_daily_comparison.json
      fixed_daily_downloads/   (downloaded fixed GeoTIFFs)
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import requests
from rasterio.windows import from_bounds

LOG = logging.getLogger("chirps_fixed_daily_compare")

ROOT = Path.cwd()
ORIGINAL_DIR = ROOT / "data/raw/chirps/v2_prelim_original_daily/2018"
PENTAD_DIR = ROOT / "data/raw/chirps/v2_prelim_original_pentad/2018"
DOWNLOAD_DIR = PENTAD_DIR / "fixed_daily_downloads"
CSV_OUT = PENTAD_DIR / "fixed_daily_comparison.csv"
JSON_OUT = PENTAD_DIR / "fixed_daily_comparison.json"

DATES = [f"2018-09-{day:02d}" for day in range(11, 16)]
PENTAD_FILE = PENTAD_DIR / "chirps-v2.0.2018.09.3.tif"
AOI_BOUNDS = (6.550029961546126, 7.60003476454207,
              6.9500317912588665, 8.00003659425481)  # west, south, east, north
OUTLIER_LON = 6.57500278018415
OUTLIER_LAT = 7.974999373778701

# Verified CHC directory layout (checked against the provider's live index):
# prelim/global_daily/fixed/tifs/2018/<filename>.tif.gz
# Unlike the original branch, the fixed branch does NOT include a p05 folder.
# CHC's own README says this fixed branch was introduced in November 2018.
# These files are a later diagnostic/correction, NOT as-issued Sep 2018 data.
FIXED_BASE_CANDIDATES = [
    "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/prelim/global_daily/fixed/tifs/2018",
]
CHC_FIXED_BRANCH_README = (
    "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/prelim/global_daily/aaa.readme.txt"
)
CHC_FIXED_2018_DIRECTORY = (
    "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/prelim/global_daily/fixed/tifs/2018/"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_file(session: requests.Session, date: str) -> tuple[bytes, dict[str, Any], str]:
    y, m, d = date.split("-")
    stem = f"chirps-v2.0.{y}.{m}.{d}.tif"
    attempts: list[dict[str, Any]] = []
    for base in FIXED_BASE_CANDIDATES:
        for suffix in (".gz", ""):
            url = f"{base}/{stem}{suffix}"
            try:
                response = session.get(url, timeout=(15, 90))
                attempts.append({"url": url, "status_code": response.status_code})
                if response.status_code == 200:
                    payload = response.content
                    if suffix == ".gz":
                        payload = gzip.decompress(payload)
                    headers = {
                        "url": url,
                        "http_status": response.status_code,
                        "last_modified": response.headers.get("Last-Modified"),
                        "etag": response.headers.get("ETag"),
                        "content_length": response.headers.get("Content-Length"),
                        "downloaded_bytes": len(response.content),
                        "sha256_of_downloaded_object": sha256_bytes(response.content),
                        "sha256_of_geotiff_bytes": sha256_bytes(payload),
                        "compressed": suffix == ".gz",
                    }
                    return payload, headers, url
                if response.status_code in (429, 500, 502, 503, 504):
                    time.sleep(2.0)
            except requests.RequestException as exc:
                attempts.append({"url": url, "error": str(exc)})
    raise RuntimeError(
        f"Could not locate fixed preliminary daily file for {date}. "
        f"Checked URLs: {json.dumps(attempts, ensure_ascii=False)}"
    )


def get_aoi_window(dataset: rasterio.io.DatasetReader):
    window = from_bounds(*AOI_BOUNDS, transform=dataset.transform)
    return window.round_offsets().round_lengths()


def open_array(path: Path) -> tuple[np.ndarray, dict[str, Any], Any]:
    with rasterio.open(path) as ds:
        arr = ds.read(1, masked=True)
        metadata = {
            "crs": str(ds.crs),
            "width": ds.width,
            "height": ds.height,
            "transform": list(ds.transform),
            "dtype": ds.dtypes[0],
            "nodata": ds.nodata,
        }
        return arr, metadata, ds.transform


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for required in (ORIGINAL_DIR, PENTAD_FILE):
        if not required.exists():
            LOG.error("Required input not found: %s", required)
            return 2
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({"User-Agent": "NigeriaFloodWatch-CHIRPS-QA/1.0"})

    fixed_local: dict[str, Path] = {}
    download_meta: dict[str, dict[str, Any]] = {}
    try:
        for i, date in enumerate(DATES, 1):
            LOG.info("[%d/%d] Fetching fixed preliminary daily %s", i, len(DATES), date)
            payload, meta, _ = fetch_file(session, date)
            path = DOWNLOAD_DIR / f"chirps-v2.0.{date}.tif"
            path.write_bytes(payload)
            # Confirm that the returned bytes are a readable GeoTIFF.
            with rasterio.open(path) as ds:
                ds.read(1, window=((0, min(1, ds.height)), (0, min(1, ds.width))))
                meta["raster_crs"] = str(ds.crs)
                meta["raster_shape"] = [ds.height, ds.width]
                meta["raster_transform"] = list(ds.transform)
            fixed_local[date] = path
            download_meta[date] = meta
            time.sleep(0.4)  # be polite to the public CHC host
    except Exception as exc:
        LOG.error("Acquisition stopped: %s", exc)
        return 3

    with rasterio.open(PENTAD_FILE) as pentad_ds:
        pentad_full = pentad_ds.read(1, masked=True)
        window = get_aoi_window(pentad_ds)
        pentad_aoi = pentad_ds.read(1, window=window, masked=True)
        transform = pentad_ds.transform
        pentad_meta = {
            "crs": str(pentad_ds.crs),
            "width": pentad_ds.width,
            "height": pentad_ds.height,
            "transform": list(pentad_ds.transform),
            "nodata": pentad_ds.nodata,
            "aoi_window": {
                "row_off": int(window.row_off),
                "col_off": int(window.col_off),
                "height": int(window.height),
                "width": int(window.width),
            },
            "server_file": str(PENTAD_FILE),
        }

    fixed_daily_aoi: dict[str, np.ndarray] = {}
    original_daily_aoi: dict[str, np.ndarray] = {}
    grid_mismatches: list[str] = []
    original_meta: dict[str, Any] = {}
    for date in DATES:
        original_path = ORIGINAL_DIR / f"chirps-v2.0.{date}.tif"
        if not original_path.exists():
            LOG.error("Original daily file missing: %s", original_path)
            return 4
        with rasterio.open(original_path) as ds:
            original_daily_aoi[date] = ds.read(1, window=window, masked=True)
            original_meta[date] = {
                "crs": str(ds.crs),
                "transform": list(ds.transform),
                "shape": [ds.height, ds.width],
            }
            if str(ds.crs) != pentad_meta["crs"] or not np.allclose(
                np.asarray(ds.transform), np.asarray(pentad_meta["transform"]), atol=1e-9
            ):
                grid_mismatches.append(f"original:{date}")
        with rasterio.open(fixed_local[date]) as ds:
            if str(ds.crs) != pentad_meta["crs"] or not np.allclose(
                np.asarray(ds.transform), np.asarray(pentad_meta["transform"]), atol=1e-9
            ):
                grid_mismatches.append(f"fixed:{date}")
            fixed_daily_aoi[date] = ds.read(1, window=window, masked=True)

    orig_stack = np.ma.stack([original_daily_aoi[d] for d in DATES])
    fixed_stack = np.ma.stack([fixed_daily_aoi[d] for d in DATES])
    orig_sum = np.ma.sum(orig_stack, axis=0)
    fixed_sum = np.ma.sum(fixed_stack, axis=0)
    valid = (~np.ma.getmaskarray(orig_sum) & ~np.ma.getmaskarray(fixed_sum)
             & ~np.ma.getmaskarray(pentad_aoi))
    orig_diff = np.asarray(orig_sum.filled(np.nan) - pentad_aoi.filled(np.nan))
    fixed_diff = np.asarray(fixed_sum.filled(np.nan) - pentad_aoi.filled(np.nan))

    rows: list[dict[str, Any]] = []
    for r in range(pentad_aoi.shape[0]):
        for c in range(pentad_aoi.shape[1]):
            lon, lat = rasterio.transform.xy(transform, int(window.row_off) + r,
                                              int(window.col_off) + c, offset="center")
            row: dict[str, Any] = {
                "aoi_row": r,
                "aoi_col": c,
                "pixel_center_lon": lon,
                "pixel_center_lat": lat,
                "pentad_mm": float(pentad_aoi[r, c]) if not np.ma.is_masked(pentad_aoi[r, c]) else None,
                "original_daily_sum_mm": float(orig_sum[r, c]) if not np.ma.is_masked(orig_sum[r, c]) else None,
                "fixed_daily_sum_mm": float(fixed_sum[r, c]) if not np.ma.is_masked(fixed_sum[r, c]) else None,
                "original_minus_pentad_mm": float(orig_diff[r, c]) if np.isfinite(orig_diff[r, c]) else None,
                "fixed_minus_pentad_mm": float(fixed_diff[r, c]) if np.isfinite(fixed_diff[r, c]) else None,
            }
            for date in DATES:
                key = date.replace("-", "")
                ov = original_daily_aoi[date][r, c]
                fv = fixed_daily_aoi[date][r, c]
                row[f"original_{key}_mm"] = float(ov) if not np.ma.is_masked(ov) else None
                row[f"fixed_{key}_mm"] = float(fv) if not np.ma.is_masked(fv) else None
            rows.append(row)

    with CSV_OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    outlier_row = min(rows, key=lambda x: abs(x["original_minus_pentad_mm"] or 0))
    for row in rows:
        if abs(row["original_minus_pentad_mm"] or 0) > 0.01:
            outlier_row = row
            break

    def stats(diff: np.ndarray) -> dict[str, Any]:
        values = diff[valid]
        abs_values = np.abs(values)
        return {
            "valid_pixels": int(values.size),
            "mean_signed_difference_mm": float(np.mean(values)),
            "mean_absolute_difference_mm": float(np.mean(abs_values)),
            "max_absolute_difference_mm": float(np.max(abs_values)),
            "rmse_mm": float(np.sqrt(np.mean(values ** 2))),
            "p50_abs_difference_mm": float(np.percentile(abs_values, 50)),
            "p95_abs_difference_mm": float(np.percentile(abs_values, 95)),
            "pixels_with_abs_difference_gt_0_01_mm": int(np.sum(abs_values > 0.01)),
        }

    # Find exact global row/column for the known diagnostic coordinate.
    with rasterio.open(PENTAD_FILE) as ds:
        global_row, global_col = ds.index(OUTLIER_LON, OUTLIER_LAT)

    report = {
        "report_name": "CHIRPS v2 fixed preliminary daily comparison for 2018-09-11 through 2018-09-15",
        "created_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "purpose": "Diagnostic only: test whether the later fixed daily branch resolves the one-pixel mismatch against the September 11-15 preliminary pentad.",
        "strict_hindcast_warning": "Do not use the later fixed branch as an as-issued predictor without independent evidence that this exact vintage was available by the historical prediction cutoff.",
        "pentad": pentad_meta,
        "fixed_daily_source_candidates": FIXED_BASE_CANDIDATES,
        "provider_documentation": {
            "readme_url": CHC_FIXED_BRANCH_README,
            "fixed_2018_directory_url": CHC_FIXED_2018_DIRECTORY,
            "provider_note": (
                "CHC states the fixed daily branch was added starting in November 2018; "
                "it adjusts residuals so daily sums equal pentad totals. This later branch "
                "is for diagnostic comparison only and is not an as-issued September 2018 vintage."
            ),
        },
        "fixed_downloads": download_meta,
        "original_daily_metadata": original_meta,
        "grid_mismatches": grid_mismatches,
        "original_daily_sum_vs_preliminary_pentad": stats(orig_diff),
        "fixed_daily_sum_vs_preliminary_pentad": stats(fixed_diff),
        "known_outlier_pixel": {
            "lon": OUTLIER_LON,
            "lat": OUTLIER_LAT,
            "global_row": int(global_row),
            "global_col": int(global_col),
            "diagnostic_csv_row": outlier_row,
        },
        "interpretation": "This script tests whether the later fixed daily files differ at the known outlier and whether the AOI daily sum aligns with the same preliminary pentad. It does not establish historical first-publication time or explain the processing cause.",
        "outputs": {
            "csv": str(CSV_OUT),
            "fixed_daily_download_directory": str(DOWNLOAD_DIR),
        },
    }
    JSON_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("Original daily vs pentad: %s", json.dumps(report["original_daily_sum_vs_preliminary_pentad"]))
    LOG.info("Fixed daily vs pentad:   %s", json.dumps(report["fixed_daily_sum_vs_preliminary_pentad"]))
    LOG.info("Grid mismatches: %s", grid_mismatches)
    LOG.info("CSV: %s", CSV_OUT)
    LOG.info("JSON: %s", JSON_OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
