#!/usr/bin/env python3
"""Audit the downloaded CHIRPS v3 DAILY_RNL 1981-2010 five-year stacks.

Expected input directory:
  data/raw/chirps/v3_rnl_climatology_1981_2010/

Expected files:
  chirps_v3_lokoja_daily_rnl_1981_1985.tif ... 2006_2010.tif
  chirps_v3_lokoja_daily_rnl_1981_2010_manifest.csv

Outputs:
  chirps_v3_rnl_1981_2010_raster_audit.csv
  chirps_v3_rnl_1981_2010_band_index.csv
  chirps_v3_rnl_1981_2010_raster_audit.json

Requires rasterio and numpy. No resampling or data modification is performed.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from affine import Affine

CHUNKS = [(1981, 1985), (1986, 1990), (1991, 1995),
          (1996, 2000), (2001, 2005), (2006, 2010)]
EXPECTED_CRS = "EPSG:4326"
EXPECTED_WIDTH = 8
EXPECTED_HEIGHT = 8
EXPECTED_PIXELS = 64
EXPECTED_TRANSFORM = Affine(
    0.050000228714092564, 0.0, 6.550029961546126,
    0.0, -0.050000228714092564, 8.00003659425481,
)
COLLECTION_ID = "UCSB-CHC/CHIRPS/V3/DAILY_RNL"


def date_labels(start_year: int, end_year: int) -> list[str]:
    current = date(start_year, 1, 1)
    stop = date(end_year + 1, 1, 1)
    labels: list[str] = []
    while current < stop:
        labels.append(current.strftime("%Y%m%d"))
        current += timedelta(days=1)
    return labels


def load_manifest(path: Path) -> dict[tuple[int, int], dict[str, str]]:
    rows: dict[tuple[int, int], dict[str, str]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"start_year", "end_year", "expected_days", "actual_images",
                    "unique_date_labels", "duplicate_count", "missing_dates",
                    "unexpected_dates", "band_dates", "validation_status"}
        missing_columns = required.difference(reader.fieldnames or [])
        if missing_columns:
            raise ValueError(f"Manifest is missing columns: {sorted(missing_columns)}")
        for row in reader:
            key = (int(float(row["start_year"])), int(float(row["end_year"])))
            rows[key] = row
    return rows


def norm_band_date(description: str | None) -> str | None:
    if not description:
        return None
    match = re.search(r"(19|20)\d{6}", description)
    return match.group(0) if match else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data/raw/chirps/v3_rnl_climatology_1981_2010"),
        help="Directory containing six GeoTIFFs and the Earth Engine CSV manifest.",
    )
    args = parser.parse_args()
    input_dir = args.input_dir
    input_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = input_dir / "chirps_v3_lokoja_daily_rnl_1981_2010_manifest.csv"
    if not manifest_path.exists():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    try:
        manifest = load_manifest(manifest_path)
    except Exception as exc:
        print(f"ERROR reading manifest: {exc}", file=sys.stderr)
        return 2

    chunk_rows: list[dict[str, Any]] = []
    band_index_rows: list[dict[str, Any]] = []
    all_labels: list[str] = []
    total_band_count = 0
    global_min = math.inf
    global_max = -math.inf
    global_valid_values = 0
    errors: list[str] = []

    for start_year, end_year in CHUNKS:
        filename = f"chirps_v3_lokoja_daily_rnl_{start_year}_{end_year}.tif"
        raster_path = input_dir / filename
        expected_labels = date_labels(start_year, end_year)
        expected_count = len(expected_labels)
        manifest_row = manifest.get((start_year, end_year))

        row: dict[str, Any] = {
            "start_year": start_year,
            "end_year": end_year,
            "filename": filename,
            "expected_bands": expected_count,
            "actual_bands": None,
            "date_labels_match_manifest": False,
            "crs": None,
            "width": None,
            "height": None,
            "grid_match": False,
            "valid_pixel_min_per_band": None,
            "valid_pixel_max_per_band": None,
            "negative_values": 0,
            "nonfinite_valid_values": 0,
            "minimum_mm_day": None,
            "maximum_mm_day": None,
            "manifest_status": manifest_row.get("validation_status") if manifest_row else "MISSING",
            "status": "FAIL",
            "errors": [],
        }

        if manifest_row is None:
            row["errors"].append("Missing manifest row")
        else:
            manifest_dates = [x for x in manifest_row.get("band_dates", "").split("|") if x]
            try:
                expected_from_manifest = int(float(manifest_row["expected_days"]))
                actual_from_manifest = int(float(manifest_row["actual_images"]))
                unique_from_manifest = int(float(manifest_row["unique_date_labels"]))
                duplicate_count = int(float(manifest_row["duplicate_count"]))
            except (TypeError, ValueError):
                expected_from_manifest = actual_from_manifest = unique_from_manifest = -1
                duplicate_count = -1
                row["errors"].append("Manifest count fields are not numeric")

            if manifest_row.get("validation_status") != "PASS":
                row["errors"].append("Earth Engine date-completeness status is not PASS")
            if expected_from_manifest != expected_count:
                row["errors"].append("Manifest expected day count does not match calendar")
            if actual_from_manifest != expected_count or unique_from_manifest != expected_count:
                row["errors"].append("Earth Engine image/date count is incomplete or duplicated")
            if duplicate_count != 0:
                row["errors"].append("Manifest reports duplicate dates")
            if manifest_row.get("missing_dates", ""):
                row["errors"].append("Manifest reports missing dates")
            if manifest_row.get("unexpected_dates", ""):
                row["errors"].append("Manifest reports unexpected dates")
            if manifest_dates != expected_labels:
                row["errors"].append("Manifest band date labels do not match the expected daily sequence")
            else:
                row["date_labels_match_manifest"] = True

        if not raster_path.exists():
            row["errors"].append("GeoTIFF file is missing")
            errors.append(f"{filename}: missing GeoTIFF")
            chunk_rows.append(row)
            continue

        try:
            with rasterio.open(raster_path) as src:
                row["actual_bands"] = src.count
                row["crs"] = src.crs.to_string() if src.crs else None
                row["width"] = src.width
                row["height"] = src.height
                row["dtype"] = src.dtypes[0] if src.count else None
                row["nodata"] = src.nodata

                if src.count != expected_count:
                    row["errors"].append(
                        f"Band count {src.count} does not equal expected {expected_count}"
                    )
                if row["crs"] != EXPECTED_CRS:
                    row["errors"].append(f"CRS is {row['crs']}, expected {EXPECTED_CRS}")
                if src.width != EXPECTED_WIDTH or src.height != EXPECTED_HEIGHT:
                    row["errors"].append(
                        f"Raster shape is {src.width}x{src.height}, expected 8x8"
                    )

                transform_match = all(
                    abs(a - b) <= 1e-10
                    for a, b in zip(tuple(src.transform)[:6], tuple(EXPECTED_TRANSFORM)[:6])
                )
                row["grid_match"] = transform_match
                if not transform_match:
                    row["errors"].append("Affine transform differs from the existing Lokoja grid")

                if src.count == expected_count:
                    pixel_counts: list[int] = []
                    negative_count = 0
                    nonfinite_count = 0
                    chunk_min = math.inf
                    chunk_max = -math.inf
                    descriptions = src.descriptions
                    desc_dates = [norm_band_date(d) for d in descriptions]
                    descriptions_present = all(x is not None for x in desc_dates)
                    if descriptions_present and desc_dates != expected_labels:
                        row["errors"].append("GeoTIFF band descriptions do not match daily date order")

                    for band_number, label in enumerate(expected_labels, start=1):
                        values = src.read(band_number, masked=False)
                        valid_mask = src.read_masks(band_number) > 0
                        valid = values[valid_mask]
                        pixel_counts.append(int(valid.size))
                        if valid.size:
                            finite = np.isfinite(valid)
                            nonfinite_count += int((~finite).sum())
                            finite_values = valid[finite]
                            if finite_values.size:
                                negative_count += int((finite_values < 0).sum())
                                chunk_min = min(chunk_min, float(finite_values.min()))
                                chunk_max = max(chunk_max, float(finite_values.max()))

                        band_index_rows.append({
                            "date": f"{label[:4]}-{label[4:6]}-{label[6:8]}",
                            "date_label": label,
                            "source_collection": COLLECTION_ID,
                            "product_variant": "CHIRPS v3 DAILY_RNL",
                            "units": "mm/day",
                            "shard_file": filename,
                            "band_number_1_based": band_number,
                        })

                    min_pixels = min(pixel_counts) if pixel_counts else 0
                    max_pixels = max(pixel_counts) if pixel_counts else 0
                    row["valid_pixel_min_per_band"] = min_pixels
                    row["valid_pixel_max_per_band"] = max_pixels
                    row["negative_values"] = negative_count
                    row["nonfinite_valid_values"] = nonfinite_count
                    row["minimum_mm_day"] = None if math.isinf(chunk_min) else chunk_min
                    row["maximum_mm_day"] = None if chunk_max == -math.inf else chunk_max

                    if min_pixels != EXPECTED_PIXELS or max_pixels != EXPECTED_PIXELS:
                        row["errors"].append("At least one daily band does not contain all 64 AOI pixels")
                    if negative_count:
                        row["errors"].append("Negative rainfall values detected")
                    if nonfinite_count:
                        row["errors"].append("Non-finite valid rainfall values detected")

                    if chunk_min != math.inf:
                        global_min = min(global_min, chunk_min)
                    if chunk_max != -math.inf:
                        global_max = max(global_max, chunk_max)
                    global_valid_values += sum(pixel_counts)
                    total_band_count += src.count
                    all_labels.extend(expected_labels)

        except Exception as exc:
            row["errors"].append(f"Raster read failed: {exc}")

        row["status"] = "PASS" if not row["errors"] else "FAIL"
        if row["errors"]:
            errors.extend(f"{filename}: {message}" for message in row["errors"])
        chunk_rows.append(row)

    expected_all = date_labels(1981, 2010)
    if all_labels != expected_all:
        errors.append("Combined chunk date sequence is not exactly 1981-01-01 through 2010-12-31")
    if len(all_labels) != len(set(all_labels)):
        errors.append("Duplicate daily dates found across chunks")
    if total_band_count != len(expected_all):
        errors.append(f"Combined band count {total_band_count} != expected {len(expected_all)}")

    overall_status = "PASS" if not errors and all(r["status"] == "PASS" for r in chunk_rows) else "FAIL"

    csv_path = input_dir / "chirps_v3_rnl_1981_2010_raster_audit.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        fieldnames = [
            "start_year", "end_year", "filename", "expected_bands", "actual_bands",
            "date_labels_match_manifest", "crs", "width", "height", "grid_match",
            "valid_pixel_min_per_band", "valid_pixel_max_per_band", "negative_values",
            "nonfinite_valid_values", "minimum_mm_day", "maximum_mm_day",
            "manifest_status", "status", "errors",
        ]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in chunk_rows:
            item = dict(row)
            item["errors"] = " | ".join(item["errors"])
            writer.writerow(item)

    index_path = input_dir / "chirps_v3_rnl_1981_2010_band_index.csv"
    with index_path.open("w", encoding="utf-8", newline="") as stream:
        fieldnames = ["date", "date_label", "source_collection", "product_variant",
                      "units", "shard_file", "band_number_1_based"]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(band_index_rows)

    report = {
        "report_name": "NigeriaFloodWatch CHIRPS v3 DAILY_RNL 1981-2010 raster audit",
        "source_collection": COLLECTION_ID,
        "product_variant": "CHIRPS v3 DAILY_RNL",
        "band": "precipitation",
        "units": "mm/day",
        "reference_period": {"start": "1981-01-01", "end_inclusive": "2010-12-31"},
        "expected_daily_images": len(expected_all),
        "actual_bands_read": total_band_count,
        "expected_days_by_chunk": {
            f"{start}-{end}": len(date_labels(start, end)) for start, end in CHUNKS
        },
        "chunks": chunk_rows,
        "grid": {
            "crs": EXPECTED_CRS,
            "width": EXPECTED_WIDTH,
            "height": EXPECTED_HEIGHT,
            "transform": list(tuple(EXPECTED_TRANSFORM)[:6]),
            "valid_pixels_expected_per_daily_band": EXPECTED_PIXELS,
        },
        "global_minimum_mm_day": None if math.isinf(global_min) else global_min,
        "global_maximum_mm_day": None if global_max == -math.inf else global_max,
        "valid_pixel_values_checked": global_valid_values,
        "overall_status": overall_status,
        "errors": errors,
        "outputs": {
            "chunk_audit_csv": csv_path.name,
            "daily_band_index_csv": index_path.name,
        },
        "interpretation": (
            "PASS confirms the six downloaded GeoTIFF stacks contain the complete daily "
            "1981-2010 RNL sequence on the existing Lokoja grid. It does not establish "
            "historical operational availability of CHIRPS v3 before its 2025 introduction."
        ),
    }

    json_path = input_dir / "chirps_v3_rnl_1981_2010_raster_audit.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("CHIRPS v3 DAILY_RNL 1981-2010 raster audit")
    print(f"Expected daily images: {len(expected_all)}")
    print(f"GeoTIFF bands read: {total_band_count}")
    print(f"Chunks: {sum(1 for r in chunk_rows if r['status'] == 'PASS')}/{len(CHUNKS)} passed")
    print(f"Overall status: {overall_status}")
    print(f"Chunk audit: {csv_path}")
    print(f"Daily band index: {index_path}")
    print(f"JSON report: {json_path}")
    if errors:
        print("Issues:")
        for error in errors[:30]:
            print(f" - {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
