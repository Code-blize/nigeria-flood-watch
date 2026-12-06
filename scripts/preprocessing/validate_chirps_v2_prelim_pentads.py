#!/usr/bin/env python3
"""Download and validate CHIRPS v2 preliminary pentads against original daily files.

This is a project-root script for NigeriaFloodWatch. It uses only the original
CHIRPS v2 preliminary daily branch and the original preliminary pentad branch;
it does not use final or fixed daily products.

Default inputs:
  data/raw/chirps/v2_prelim_original_daily/2018/*.tif
  data/raw/chirps/v2_prelim_original_daily/2018/download_manifest.csv

Default outputs:
  data/raw/chirps/v2_prelim_original_pentad/2018/*.tif[.gz]
  data/raw/chirps/v2_prelim_original_pentad/2018/pentad_download_manifest.csv
  data/raw/chirps/v2_prelim_original_pentad/2018/pentad_daily_sum_comparison.csv
  data/raw/chirps/v2_prelim_original_pentad/2018/pentad_pixel_differences.csv
  data/raw/chirps/v2_prelim_original_pentad/2018/pentad_validation_report.json

Run from repository root:
  python scripts/preprocessing/validate_chirps_v2_prelim_pentads.py

Use --force-download to replace locally cached pentad files.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio.windows import Window, from_bounds

BASE_URL = "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/prelim/global_pentad/tifs/"
EXPECTED_DAILY_BRANCH = "global_daily/tifs/p05/2018 (original daily)"
EXPECTED_PENTAD_BRANCH = "prelim/global_pentad/tifs (preliminary pentad; not final)"
AOI_BOUNDS_WGS84 = (6.550029961546126, 7.60003476454207,
                    6.9500317912588665, 8.00003659425481)


class HrefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            for key, value in attrs:
                if key.lower() == "href" and value:
                    self.hrefs.append(value)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pentad_windows() -> list[dict[str, str | int]]:
    """Return all complete pentads covered by the Aug 3-Sep 30 daily stack."""
    rows: list[dict[str, str | int]] = []
    for year, month in [(2018, 8), (2018, 9)]:
        if month == 8:
            pentad_numbers = range(2, 7)  # August 1-5 is incomplete in local daily inputs.
        else:
            pentad_numbers = range(1, 7)
        for k in pentad_numbers:
            start_day = (k - 1) * 5 + 1
            days_in_month = (date(year, month + 1, 1) - timedelta(days=1)).day
            end_day = days_in_month if k == 6 else k * 5
            start = date(year, month, start_day)
            end = date(year, month, end_day)
            rows.append({
                "year": year,
                "month": month,
                "pentad_number": k,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "nominal_release_date": (end + timedelta(days=2)).isoformat(),
                "filename_stem": f"chirps-v2.0.{year}.{month:02d}.{k}",
            })
    return rows


def candidate_urls(stem: str) -> list[str]:
    names = [stem + ".tif.gz", stem + ".tif"]
    urls: list[str] = []
    for name in names:
        urls.append(urljoin(BASE_URL, name))
        # Fallbacks only: some CHC products have nested time directories.
        urls.append(urljoin(BASE_URL, f"2018/{name}"))
        urls.append(urljoin(BASE_URL, f"p05/2018/{name}"))
    return urls


def directory_file_map(session: requests.Session) -> dict[str, str]:
    """Try to read the CHC Apache index so the script can use its exact links."""
    try:
        response = session.get(BASE_URL, timeout=(20, 60))
        response.raise_for_status()
        parser = HrefParser()
        parser.feed(response.text)
        result: dict[str, str] = {}
        for href in parser.hrefs:
            name = Path(urlparse(href).path).name
            if name.startswith("chirps-v2.0.2018.") and (name.endswith(".tif.gz") or name.endswith(".tif")):
                result[name] = urljoin(BASE_URL, href)
        return result
    except requests.RequestException as exc:
        print(f"Directory index not available ({exc}); will try the documented filename pattern.")
        return {}


def request_with_retries(session: requests.Session, url: str, *, stream: bool = False) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(1, 5):
        try:
            response = session.get(url, timeout=(30, 180), stream=stream)
            if response.status_code in (429, 500, 502, 503, 504):
                response.close()
                raise requests.HTTPError(f"HTTP {response.status_code} (retryable)")
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt < 4:
                time.sleep(2 * attempt)
    raise RuntimeError(f"Unable to retrieve {url}: {last_error}")


def download_one(session: requests.Session, row: dict[str, Any], out_dir: Path,
                 exact_links: dict[str, str], force: bool) -> dict[str, Any]:
    stem = str(row["filename_stem"])
    candidates: list[str] = []
    for name in (stem + ".tif.gz", stem + ".tif"):
        if name in exact_links:
            candidates.append(exact_links[name])
    candidates.extend(candidate_urls(stem))
    # Preserve order while removing duplicates.
    candidates = list(dict.fromkeys(candidates))

    result: dict[str, Any] = {
        **row,
        "source_product": EXPECTED_PENTAD_BRANCH,
        "source_url": None,
        "filename": None,
        "server_last_modified": None,
        "server_etag": None,
        "http_content_length_bytes": None,
        "downloaded_at_utc": None,
        "compressed_or_source_size_bytes": None,
        "source_sha256": None,
        "tif_path": None,
        "status": "not_attempted",
        "error": None,
    }

    for url in candidates:
        parsed_name = Path(urlparse(url).path).name
        suffix = ".tif.gz" if parsed_name.endswith(".tif.gz") else ".tif"
        tif_name = stem + ".tif"
        source_path = out_dir / (stem + suffix)
        tif_path = out_dir / tif_name
        try:
            was_cached = tif_path.exists() and not force
            headers: dict[str, str] = {}
            if not was_cached:
                response = request_with_retries(session, url, stream=True)
                if response.status_code != 200:
                    response.close()
                    continue
                content_type = response.headers.get("Content-Type", "").lower()
                first_chunk = next(response.iter_content(chunk_size=1024 * 1024), b"")
                # Avoid accepting HTML error pages returned with HTTP 200.
                if not first_chunk or first_chunk.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                    response.close()
                    continue
                with source_path.open("wb") as f:
                    f.write(first_chunk)
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                headers = dict(response.headers)
                response.close()
                if suffix == ".tif.gz":
                    try:
                        with gzip.open(source_path, "rb") as src, tif_path.open("wb") as dst:
                            while True:
                                block = src.read(1024 * 1024)
                                if not block:
                                    break
                                dst.write(block)
                    except (OSError, EOFError) as exc:
                        source_path.unlink(missing_ok=True)
                        tif_path.unlink(missing_ok=True)
                        raise RuntimeError(f"Downloaded object is not a valid gzip stream: {exc}")
                else:
                    # The source and extracted raster are the same file.
                    if source_path != tif_path:
                        source_path.replace(tif_path)
                    headers = dict(headers)
            else:
                # A cached raster is reused; HEAD supplies current server object metadata.
                try:
                    head = session.head(url, allow_redirects=True, timeout=(20, 60))
                    head_status = head.status_code
                    headers = dict(head.headers) if head_status == 200 else {}
                    head.close()
                    if head_status != 200:
                        continue
                except requests.RequestException:
                    continue

            # Open and verify the downloaded/cached raster before accepting this URL.
            with rasterio.open(tif_path) as ds:
                if ds.count != 1 or ds.width < 1 or ds.height < 1:
                    raise RuntimeError(f"Unexpected raster shape/band count: {ds.width}x{ds.height}, bands={ds.count}")
                if ds.crs is None:
                    raise RuntimeError("Pentad raster has no CRS")

            # Source archive checksum where retained; otherwise checksum the TIFF.
            checksum_path = source_path if source_path.exists() else tif_path
            result.update({
                "source_url": url,
                "filename": parsed_name,
                "server_last_modified": headers.get("Last-Modified"),
                "server_etag": headers.get("ETag"),
                "http_content_length_bytes": headers.get("Content-Length"),
                "downloaded_at_utc": None if was_cached else datetime.now(timezone.utc).isoformat(),
                "compressed_or_source_size_bytes": checksum_path.stat().st_size,
                "source_sha256": sha256_file(checksum_path),
                "tif_path": str(tif_path),
                "status": ("cached_and_readable" if was_cached and headers.get("Last-Modified")
                           else "cached_and_readable_metadata_unavailable" if was_cached
                           else "downloaded_and_readable"),
                "error": None,
            })
            return result
        except Exception as exc:
            result["error"] = str(exc)
            # Try the next path/extension if this candidate failed.
            continue

    if (out_dir / (stem + ".tif")).exists():
        # Do not silently pass through a cached file if its format cannot be read.
        try:
            with rasterio.open(out_dir / (stem + ".tif")) as ds:
                if ds.count == 1 and ds.crs is not None:
                    result.update({
                        "filename": stem + ".tif (cached)",
                        "tif_path": str(out_dir / (stem + ".tif")),
                        "source_sha256": sha256_file(out_dir / (stem + ".tif")),
                        "status": "cached_and_readable_metadata_unavailable",
                    })
                    return result
        except Exception as exc:
            result["error"] = str(exc)
    result["status"] = "download_failed"
    if not result["error"]:
        result["error"] = "No candidate source URL returned a readable TIFF. Check the CHC directory structure and filename." 
    return result


def same_grid(a: rasterio.io.DatasetReader, b: rasterio.io.DatasetReader) -> bool:
    return (
        a.crs == b.crs
        and a.width == b.width
        and a.height == b.height
        and np.allclose(tuple(a.transform), tuple(b.transform), rtol=0, atol=1e-10)
    )


def parse_last_modified(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    try:
        return datetime.strptime(str(value), "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=timezone.utc).date().isoformat()
    except ValueError:
        return None


def compare_pentads(rows: list[dict[str, Any]], daily_dir: Path, daily_manifest_path: Path,
                    output_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    daily_manifest = pd.read_csv(daily_manifest_path, dtype=str).fillna("")
    daily_meta = {r["date"]: r for r in daily_manifest.to_dict("records")}
    summary: list[dict[str, Any]] = []
    pixel_rows: list[dict[str, Any]] = []

    for row in rows:
        if row["status"] not in {"downloaded_and_readable", "cached_and_readable", "cached_and_readable_metadata_unavailable"}:
            summary.append({**row, "comparison_status": "SKIPPED_PENTAD_UNAVAILABLE"})
            continue

        start = date.fromisoformat(str(row["window_start"]))
        end = date.fromisoformat(str(row["window_end"]))
        daily_dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        daily_sum: np.ndarray | None = None
        daily_valid: np.ndarray | None = None
        expected_grid: dict[str, Any] | None = None
        daily_modified: list[str] = []
        daily_errors: list[str] = []

        for day in daily_dates:
            day_text = day.isoformat()
            daily_path = daily_dir / f"chirps-v2.0.{day.year}.{day.month:02d}.{day.day:02d}.tif"
            if not daily_path.exists():
                daily_errors.append(f"missing daily raster {daily_path.name}")
                continue
            try:
                with rasterio.open(daily_path) as ds:
                    if ds.count != 1:
                        daily_errors.append(f"{daily_path.name}: expected one band, found {ds.count}")
                        continue
                    if expected_grid is None:
                        expected_grid = {
                            "crs": ds.crs,
                            "width": ds.width,
                            "height": ds.height,
                            "transform": ds.transform,
                        }
                    elif (ds.crs != expected_grid["crs"] or ds.width != expected_grid["width"]
                          or ds.height != expected_grid["height"]
                          or not np.allclose(tuple(ds.transform), tuple(expected_grid["transform"]), rtol=0, atol=1e-10)):
                        daily_errors.append(f"{daily_path.name}: grid mismatch within daily series")
                        continue
                    window = from_bounds(*AOI_BOUNDS_WGS84, transform=ds.transform).round_offsets().round_lengths()
                    arr = ds.read(1, window=window, masked=True)
                    values = np.asarray(arr.filled(np.nan), dtype=np.float64)
                    valid = (~np.ma.getmaskarray(arr)) & np.isfinite(values)
                    if daily_sum is None:
                        daily_sum = np.zeros(values.shape, dtype=np.float64)
                        daily_valid = np.ones(values.shape, dtype=bool)
                    if values.shape != daily_sum.shape:
                        daily_errors.append(f"{daily_path.name}: AOI window shape mismatch {values.shape}")
                        continue
                    daily_sum[valid] += values[valid]
                    daily_valid &= valid
                mod = daily_meta.get(day_text, {}).get("server_last_modified", "")
                if mod:
                    daily_modified.append(mod)
            except Exception as exc:
                daily_errors.append(f"{daily_path.name}: {exc}")

        if daily_sum is None or daily_valid is None or daily_errors:
            summary.append({
                **row,
                "comparison_status": "FAILED_DAILY_INPUTS",
                "daily_input_errors": "; ".join(daily_errors),
                "daily_valid_pixels": int(daily_valid.sum()) if daily_valid is not None else 0,
            })
            continue

        pentad_path = Path(str(row["tif_path"]))
        try:
            with rasterio.open(pentad_path) as pds:
                if pds.count != 1:
                    raise RuntimeError(f"Expected one pentad band, found {pds.count}")
                with rasterio.open(daily_dir / f"chirps-v2.0.{start.year}.{start.month:02d}.{start.day:02d}.tif") as dds:
                    if not same_grid(pds, dds):
                        raise RuntimeError("Pentad grid does not match daily grid")
                    pwindow = from_bounds(*AOI_BOUNDS_WGS84, transform=pds.transform).round_offsets().round_lengths()
                    parr = pds.read(1, window=pwindow, masked=True)
                pvalues = np.asarray(parr.filled(np.nan), dtype=np.float64)
                pvalid = (~np.ma.getmaskarray(parr)) & np.isfinite(pvalues)
                valid = daily_valid & pvalid
                if not np.any(valid):
                    raise RuntimeError("No valid pixels available for comparison")
                diff = daily_sum[valid] - pvalues[valid]
                abs_diff = np.abs(diff)
                stats = {
                    "valid_pixels_compared": int(valid.sum()),
                    "daily_sum_min_mm": float(np.min(daily_sum[valid])),
                    "daily_sum_max_mm": float(np.max(daily_sum[valid])),
                    "pentad_min_mm": float(np.min(pvalues[valid])),
                    "pentad_max_mm": float(np.max(pvalues[valid])),
                    "mean_signed_difference_mm_daily_minus_pentad": float(np.mean(diff)),
                    "mean_absolute_difference_mm": float(np.mean(abs_diff)),
                    "max_absolute_difference_mm": float(np.max(abs_diff)),
                    "rmse_mm": float(np.sqrt(np.mean(diff ** 2))),
                    "absolute_difference_percentiles_mm": {
                        "p50": float(np.percentile(abs_diff, 50)),
                        "p90": float(np.percentile(abs_diff, 90)),
                        "p95": float(np.percentile(abs_diff, 95)),
                        "p99": float(np.percentile(abs_diff, 99)),
                    },
                    "pixels_with_abs_difference_le_0_01_mm": int(np.sum(abs_diff <= 0.01)),
                    "pixels_with_abs_difference_le_0_1_mm": int(np.sum(abs_diff <= 0.1)),
                    "pixels_with_abs_difference_le_1_mm": int(np.sum(abs_diff <= 1.0)),
                    "exactly_equal_pixels": int(np.sum(diff == 0.0)),
                }
                for idx, (flat_index, value) in enumerate(zip(np.flatnonzero(valid), diff)):
                    rr, cc = np.unravel_index(int(flat_index), valid.shape)
                    pixel_rows.append({
                        "window_start": row["window_start"],
                        "window_end": row["window_end"],
                        "pentad_number": row["pentad_number"],
                        "aoi_row": int(rr),
                        "aoi_col": int(cc),
                        "daily_sum_mm": float(daily_sum[rr, cc]),
                        "pentad_mm": float(pvalues[rr, cc]),
                        "difference_daily_minus_pentad_mm": float(value),
                        "absolute_difference_mm": float(abs(value)),
                    })

            pentad_lm = row.get("server_last_modified")
            pentad_lm_date = parse_last_modified(pentad_lm)
            nominal_date = str(row["nominal_release_date"])
            daily_lm_dates = sorted({parse_last_modified(v) for v in daily_modified if parse_last_modified(v)})
            timing_flag = "LAST_MODIFIED_ON_OR_BEFORE_NOMINAL_RELEASE"
            if pentad_lm_date is None:
                timing_flag = "PENTAD_LAST_MODIFIED_UNAVAILABLE"
            elif pentad_lm_date > nominal_date:
                timing_flag = "PENTAD_LAST_MODIFIED_AFTER_NOMINAL_RELEASE"
            if row["window_start"] == "2018-08-16":
                timing_flag += "; REVIEW_AUG_16_20_DAILY_REVISION"

            summary.append({
                **row,
                "comparison_status": "COMPARED",
                "daily_last_modified_dates": ";".join(daily_lm_dates),
                "pentad_last_modified_date_utc": pentad_lm_date,
                "timing_flag": timing_flag,
                **stats,
            })
        except Exception as exc:
            summary.append({**row, "comparison_status": "FAILED_PENTAD_COMPARISON", "comparison_error": str(exc)})

    return summary, pixel_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force-download", action="store_true", help="Re-download all 11 pentad source files.")
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[2]
    daily_dir = project_root / "data/raw/chirps/v2_prelim_original_daily/2018"
    daily_manifest = daily_dir / "download_manifest.csv"
    output_dir = project_root / "data/raw/chirps/v2_prelim_original_pentad/2018"
    output_dir.mkdir(parents=True, exist_ok=True)

    if not daily_dir.is_dir():
        print(f"ERROR: daily input directory not found: {daily_dir}", file=sys.stderr)
        return 2
    if not daily_manifest.is_file():
        print(f"ERROR: daily download manifest not found: {daily_manifest}", file=sys.stderr)
        return 2

    session = requests.Session()
    session.headers.update({"User-Agent": "NigeriaFloodWatch-CHIRPS-validation/1.0 (research use)"})
    exact_links = directory_file_map(session)
    pentads = pentad_windows()
    print("CHIRPS v2 Preliminary pentad vs original daily validation")
    print(f"Daily input branch: {EXPECTED_DAILY_BRANCH}")
    print(f"Pentad source branch: {EXPECTED_PENTAD_BRANCH}")
    print(f"Complete pentads expected: {len(pentads)}")
    if exact_links:
        print(f"Found {len(exact_links)} matching 2018 pentad file links in the CHC directory index.")

    download_rows: list[dict[str, Any]] = []
    for i, pentad in enumerate(pentads, start=1):
        print(f"[{i}/{len(pentads)}] {pentad['window_start']} to {pentad['window_end']} (pentad {pentad['pentad_number']})")
        result = download_one(session, pentad, output_dir, exact_links, args.force_download)
        download_rows.append(result)
        print(f"    {result['status']}: {result.get('filename') or result.get('error')}")
        time.sleep(1)

    download_manifest_path = output_dir / "pentad_download_manifest.csv"
    pd.DataFrame(download_rows).to_csv(download_manifest_path, index=False)

    compared, pixel_rows = compare_pentads(download_rows, daily_dir, daily_manifest, output_dir)
    comparison_path = output_dir / "pentad_daily_sum_comparison.csv"
    pixels_path = output_dir / "pentad_pixel_differences.csv"
    pd.DataFrame(compared).to_csv(comparison_path, index=False)
    pd.DataFrame(pixel_rows).to_csv(pixels_path, index=False)

    compared_rows = [r for r in compared if r.get("comparison_status") == "COMPARED"]
    report = {
        "report_name": "CHIRPS v2 preliminary pentad versus original daily consistency audit",
        "project": "NigeriaFloodWatch",
        "audit_created_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "daily_source_branch": EXPECTED_DAILY_BRANCH,
        "pentad_source_branch": EXPECTED_PENTAD_BRANCH,
        "daily_product_variant": "CHIRPS v2 preliminary original daily; not fixed",
        "pentad_product_variant": "CHIRPS v2 preliminary pentad; not final",
        "aoi_bounds_wsen": list(AOI_BOUNDS_WGS84),
        "expected_complete_pentads": len(pentads),
        "pentad_download_status_counts": {str(k): int(v) for k, v in pd.Series([r["status"] for r in download_rows]).value_counts().items()},
        "pentads_compared": len(compared_rows),
        "pentads_not_compared": len(pentads) - len(compared_rows),
        "comparison_interpretation": "Differences are reported as the sum of original daily preliminary estimates minus the matching preliminary pentad raster. Numerical consistency does not establish historical first-publication time.",
        "availability_interpretation": "HTTP Last-Modified is retained as current server object metadata. It is not, by itself, proof of the original first-publication timestamp. Compare it with the nominal pentad release date and the daily manifest.",
        "pentads": compared,
        "outputs": {
            "download_manifest": str(download_manifest_path.relative_to(project_root)),
            "comparison_csv": str(comparison_path.relative_to(project_root)),
            "pixel_difference_csv": str(pixels_path.relative_to(project_root)),
        },
        "limitations": [
            "August 1-5 is excluded because August 1 and 2 are absent from the downloaded daily series.",
            "Any pentad with missing or invalid daily inputs is not compared.",
            "Server Last-Modified metadata does not prove the first publication or historical availability of an object.",
            "The August 16-20 daily files have a documented November 20, 2018 Last-Modified anomaly and require separate provenance resolution.",
        ],
    }
    report_path = output_dir / "pentad_validation_report.json"
    report_path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")

    print("\nSummary")
    print(f"Pentads downloaded/readable: {sum(r['status'] in {'downloaded_and_readable','cached_and_readable','cached_and_readable_metadata_unavailable'} for r in download_rows)}/{len(pentads)}")
    print(f"Pentads compared: {len(compared_rows)}/{len(pentads)}")
    print(f"Download manifest: {download_manifest_path}")
    print(f"Comparison table: {comparison_path}")
    print(f"Pixel differences: {pixels_path}")
    print(f"Report: {report_path}")

    failed = [r for r in download_rows if r["status"] == "download_failed"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
