#!/usr/bin/env python3
"""Download CHIRPS v2 preliminary *original* daily GeoTIFFs for the Lokoja study.

Default interval: 2018-08-03 through 2018-09-30 inclusive.
This supplies the 30-day antecedent rainfall window for every September 2018 date.

Important: downloads from global_daily/tifs/p05 (the original daily branch), NOT
 global_daily/fixed/tifs/p05. CHC documents that the separate fixed branch was
introduced later to adjust daily residuals so daily sums match pentad totals.
The script preserves each .gz file, extracts the GeoTIFF, and records HTTP
Last-Modified/ETag metadata plus SHA-256 checksums. It does not crop or alter data.

Run from the repository root (or pass --output-dir):
    python scripts/preprocessing/download_chirps_v2_prelim_daily.py
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = (
    "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/prelim/"
    "global_daily/tifs/p05/2018"
)
DEFAULT_START = date(2018, 8, 3)
DEFAULT_END = date(2018, 9, 30)
USER_AGENT = "NigeriaFloodWatch-CHIRPS-archive-audit/1.0"
MANIFEST_FIELDS = [
    "date",
    "product_variant",
    "filename",
    "source_url",
    "server_last_modified",
    "server_etag",
    "http_content_length_bytes",
    "downloaded_at_utc",
    "compressed_size_bytes",
    "compressed_sha256",
    "uncompressed_size_bytes",
    "uncompressed_sha256",
    "status",
    "error",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tiff_header_is_valid(path: Path) -> bool:
    with path.open("rb") as stream:
        header = stream.read(4)
    return header in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def date_range(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def download_one(day: date, output_dir: Path, retries: int = 3) -> dict[str, str]:
    filename = f"chirps-v2.0.{day:%Y.%m.%d}.tif.gz"
    url = f"{BASE_URL}/{filename}"
    compressed_path = output_dir / filename
    raster_path = output_dir / filename[:-3]
    tmp_gz = output_dir / f".{filename}.part"
    tmp_tif = output_dir / f".{filename[:-3]}.part"

    record = {field: "" for field in MANIFEST_FIELDS}
    record.update(
        {
            "date": day.isoformat(),
            "product_variant": "CHIRPS_v2_preliminary_original_daily",
            "filename": filename,
            "source_url": url,
            "status": "failed",
        }
    )

    for attempt in range(1, retries + 1):
        try:
            request = Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            )
            with urlopen(request, timeout=90) as response:
                record["server_last_modified"] = response.headers.get("Last-Modified", "")
                record["server_etag"] = response.headers.get("ETag", "")
                record["http_content_length_bytes"] = response.headers.get("Content-Length", "")
                record["downloaded_at_utc"] = datetime.now(timezone.utc).isoformat()
                with tmp_gz.open("wb") as destination:
                    shutil.copyfileobj(response, destination)

            # Verify and extract the gzip stream without altering the archived .gz.
            with gzip.open(tmp_gz, "rb") as source, tmp_tif.open("wb") as destination:
                shutil.copyfileobj(source, destination)

            if not tiff_header_is_valid(tmp_tif):
                raise ValueError("Downloaded payload decompressed, but TIFF header is invalid")

            compressed_size = tmp_gz.stat().st_size
            uncompressed_size = tmp_tif.stat().st_size
            compressed_hash = sha256_file(tmp_gz)
            uncompressed_hash = sha256_file(tmp_tif)

            tmp_gz.replace(compressed_path)
            tmp_tif.replace(raster_path)

            record.update(
                {
                    "compressed_size_bytes": str(compressed_size),
                    "compressed_sha256": compressed_hash,
                    "uncompressed_size_bytes": str(uncompressed_size),
                    "uncompressed_sha256": uncompressed_hash,
                    "status": "downloaded_and_extracted",
                    "error": "",
                }
            )
            return record

        except (HTTPError, URLError, TimeoutError, OSError, EOFError, gzip.BadGzipFile, ValueError) as exc:
            record["error"] = f"attempt {attempt}/{retries}: {type(exc).__name__}: {exc}"
            for temp_path in (tmp_gz, tmp_tif):
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if attempt < retries:
                time.sleep(2 ** (attempt - 1))

    return record


def find_project_root() -> Path:
    """Find the repository root whether the script is copied into it or run by path."""
    candidates = [Path.cwd(), *Path.cwd().parents, Path(__file__).resolve().parent,
                  *Path(__file__).resolve().parents]
    for candidate in candidates:
        if (candidate / ".git").exists() or (
            (candidate / "scripts").is_dir() and (candidate / "data").is_dir()
        ):
            return candidate
    return Path.cwd()


def write_manifest(path: Path, records: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default=DEFAULT_START.isoformat())
    parser.add_argument("--end-date", default=DEFAULT_END.isoformat())
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Output folder; default is data/raw/chirps/v2_prelim_original_daily/2018",
    )
    parser.add_argument("--delay", type=float, default=0.75, help="Seconds between downloads")
    args = parser.parse_args()

    try:
        start = date.fromisoformat(args.start_date)
        end = date.fromisoformat(args.end_date)
    except ValueError as exc:
        parser.error(f"Dates must use YYYY-MM-DD: {exc}")
    if start > end:
        parser.error("--start-date must be on or before --end-date")
    if start.year != 2018 or end.year != 2018:
        parser.error("This script is configured for the CHIRPS v2 2018 archive only")
    if args.delay < 0:
        parser.error("--delay cannot be negative")

    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().resolve()
    else:
        project_root = find_project_root()
        output_dir = project_root / "data/raw/chirps/v2_prelim_original_daily/2018"
    output_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, str]] = []
    days = list(date_range(start, end))
    print(f"Downloading {len(days)} daily CHIRPS v2 preliminary files to: {output_dir}")
    print("Source branch: global_daily/tifs/p05 (original), not global_daily/fixed")

    for index, day in enumerate(days, start=1):
        print(f"[{index}/{len(days)}] {day.isoformat()}", flush=True)
        record = download_one(day, output_dir)
        records.append(record)
        print(f"    {record['status']}", flush=True)
        if record["error"]:
            print(f"    {record['error']}", file=sys.stderr, flush=True)
        if index < len(days) and args.delay:
            time.sleep(args.delay)

    manifest_path = output_dir / "download_manifest.csv"
    write_manifest(manifest_path, records)
    passed = sum(record["status"] == "downloaded_and_extracted" for record in records)
    failed = len(records) - passed
    print(f"\nCompleted: {passed} successful, {failed} failed")
    print(f"Manifest: {manifest_path}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
