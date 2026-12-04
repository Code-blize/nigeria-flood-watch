"""
Inspect EMSR314 image-footprint and source metadata for acquisition dates.

Run from the repository root:
    python scripts/phase3/03_inspect_emsr314_temporal_metadata.py

This is a read-only inspection. It does not alter raw files or event records.
"""

import json
import re
import zipfile
from pathlib import Path

import geopandas as gpd

BASE_DIR = Path("data/raw/EMSR314_02_extracted")
FOOTPRINT_FILE = (
    BASE_DIR / "EMSR314_02LOKOJA_DEL_v1_image_footprint_a.shp"
)
SOURCE_TABLE = BASE_DIR / "EMSR314_02LOKOJA_DEL_v1_source.dbf"
SOURCE_ARCHIVE = Path(
    "data/raw/EMSR314_02LOKOJA_01DELINEATION_MAP_v1_vector.zip"
)
OUTPUT_FILE = Path(
    "data/processed/ml/emsr314_temporal_source_review.json"
)

DATE_PATTERN = re.compile(
    r"\b(?:19|20)\d{2}[-/.]?\d{2}[-/.]?\d{2}"
    r"(?:[ T]\d{2}:\d{2}(?::\d{2})?(?:Z| UTC)?)?\b",
    flags=re.IGNORECASE,
)
RELEVANT_WORDS = re.compile(
    r"date|time|acqui|sensing|sensor|satellite|scene|image|"
    r"source|product|publish|production|map|cosmo|sky|orbit",
    flags=re.IGNORECASE,
)
TEXT_SUFFIXES = {".xml", ".txt", ".csv", ".json", ".md"}


def json_safe(value):
    """Convert common GIS/Python values to JSON-compatible values."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return str(value)


def inspect_footprints():
    if not FOOTPRINT_FILE.exists():
        raise FileNotFoundError(f"Image footprint shapefile not found: {FOOTPRINT_FILE}")

    layer = gpd.read_file(FOOTPRINT_FILE)

    if layer.empty:
        raise ValueError("The EMSR314 image-footprint layer is empty.")
    if layer.crs is None:
        raise ValueError("The EMSR314 image-footprint layer has no CRS.")

    records = []
    for index, row in layer.iterrows():
        attributes = {
            column: json_safe(row[column])
            for column in layer.columns
            if column != layer.geometry.name
        }
        records.append({
            "feature_number": int(index) + 1,
            "attributes": attributes,
            "geometry_type": row.geometry.geom_type if row.geometry else None,
            "geometry_bounds": (
                [float(v) for v in row.geometry.bounds]
                if row.geometry else None
            ),
        })

    return {
        "file": str(FOOTPRINT_FILE),
        "crs": str(layer.crs),
        "feature_count": len(layer),
        "fields": list(layer.columns),
        "records": records,
    }


def scan_text(name, text):
    """Return date-like lines from metadata text."""
    hits = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if DATE_PATTERN.search(line) or RELEVANT_WORDS.search(line):
            hits.append({
                "file": name,
                "line": line_number,
                "text": line.strip()[:500],
            })
    return hits


def inspect_extracted_metadata():
    hits = []

    if not BASE_DIR.exists():
        return hits

    for path in BASE_DIR.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            hits.extend(scan_text(str(path), text))
        except OSError as error:
            hits.append({
                "file": str(path),
                "error": str(error),
            })

    return hits


def inspect_archive_metadata():
    hits = []

    if not SOURCE_ARCHIVE.exists():
        return hits

    with zipfile.ZipFile(SOURCE_ARCHIVE) as archive:
        candidates = [
            name for name in archive.namelist()
            if Path(name).suffix.lower() in TEXT_SUFFIXES
        ]

        for name in candidates:
            info = archive.getinfo(name)

            # Avoid reading unexpectedly large documents into memory.
            if info.file_size > 2_000_000:
                continue

            try:
                text = archive.read(name).decode("utf-8", errors="replace")
                hits.extend(scan_text(f"{SOURCE_ARCHIVE}!/{name}", text))
            except Exception as error:
                hits.append({
                    "file": f"{SOURCE_ARCHIVE}!/{name}",
                    "error": str(error),
                })

    return hits


def inspect_source_table():
    result = {
        "file": str(SOURCE_TABLE),
        "status": "not inspected",
        "fields": [],
        "records": [],
    }

    if not SOURCE_TABLE.exists():
        result["status"] = "source DBF table not found"
        return result

    # GDAL may be able to read a standalone DBF table.
    try:
        table = gpd.read_file(SOURCE_TABLE)
        result["status"] = "read with GeoPandas/GDAL"
        result["fields"] = list(table.columns)

        for _, row in table.iterrows():
            result["records"].append({
                column: json_safe(row[column])
                for column in table.columns
                if column != getattr(table.geometry, "name", "geometry")
            })

        return result
    except Exception as gdal_error:
        result["gdal_read_error"] = str(gdal_error)

    # Optional fallback for a standalone DBF table.
    try:
        from dbfread import DBF

        table = DBF(str(SOURCE_TABLE), load=True)
        result["status"] = "read with dbfread"
        result["fields"] = list(table.field_names)
        result["records"] = [
            {key: json_safe(value) for key, value in record.items()}
            for record in table
        ]
    except ImportError:
        result["status"] = (
            "not parsed: install dbfread if the GDAL read failed"
        )
    except Exception as error:
        result["status"] = "DBF read failed"
        result["dbfread_error"] = str(error)

    return result


def main():
    footprint_report = inspect_footprints()
    source_table_report = inspect_source_table()
    extracted_text_hits = inspect_extracted_metadata()
    archive_text_hits = inspect_archive_metadata()

    report = {
        "purpose": (
            "Check whether EMSR314 footprint/source metadata provides "
            "individual image acquisition times or map/publication dates."
        ),
        "raw_data_modified": False,
        "image_footprints": footprint_report,
        "source_table": source_table_report,
        "metadata_text_hits_in_extracted_folder": extracted_text_hits,
        "metadata_text_hits_in_source_archive": archive_text_hits,
        "interpretation_warning": (
            "Do not assign a footprint date to the flood polygons unless "
            "the source attributes or official metadata explicitly link them."
        ),
    }

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("EMSR314 temporal metadata inspection completed.")
    print(f"Report: {OUTPUT_FILE}")
    print()
    print("IMAGE FOOTPRINT LAYER")
    print("CRS:", footprint_report["crs"])
    print("Features:", footprint_report["feature_count"])
    print("Fields:", footprint_report["fields"])

    for record in footprint_report["records"]:
        print(f"\nFootprint {record['feature_number']}:")
        for field, value in record["attributes"].items():
            print(f"  {field}: {value}")

    print("\nSOURCE TABLE")
    print("Status:", source_table_report["status"])
    print("Fields:", source_table_report["fields"])
    for record in source_table_report["records"]:
        print(record)

    print("\nDATE/TIME REFERENCES IN TEXT METADATA")
    all_hits = extracted_text_hits + archive_text_hits
    if not all_hits:
        print("No date/time references found in scanned text metadata.")
    else:
        for hit in all_hits:
            print(hit)

    print("\nNo raw data or event registers were changed.")


if __name__ == "__main__":
    main()
