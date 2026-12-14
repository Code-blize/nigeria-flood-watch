#!/usr/bin/env python3
"""Audit whether EMSR314 AOI / image-footprint metadata supports a 2018 assessed-area mask.

Run from the NigeriaFloodWatch repository root:
    python scripts/phase3/18_assess_emsr314_assessment_mask.py

This is an evidence/geometry audit only. It does NOT alter the existing Task 7
label audit, training samples, Phase 4 readiness audit, or Task 2 outputs.
It reports cell-level positive/negative candidates under the project's existing
5%, 10%, 25% positive-overlap and 90% assessed-coverage rules.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next(
    (p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
     if all((p / marker).is_dir() for marker in ROOT_MARKERS)),
    None,
)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/ and scripts/).")

CRS = "EPSG:32632"
SOURCE_ID = "2"  # Verified in EMSR314 source table as COSMO-SkyMed.
POSITIVE_THRESHOLDS = (0.05, 0.10, 0.25)
NEGATIVE_COVERAGE_THRESHOLD = 0.90
GEOMETRY_TOLERANCE_PCT = 0.50

PATHS = {
    "aoi": ROOT / "data/processed/lokoja_local_analysis_extent.geojson",
    "image_footprints": ROOT / "data/raw/EMSR314_02_extracted/EMSR314_02LOKOJA_DEL_v1_image_footprint_a.shp",
    "flood_polygons_repaired": ROOT / "data/processed/ml/derived/emsr314_2018_flood_polygons_repaired.gpkg",
    "flood_polygons_raw": ROOT / "data/raw/EMSR314_02_extracted/EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp",
    "grid": ROOT / "data/processed/ml/candidate_grids/grid_100m.gpkg",
}
OUT_JSON = ROOT / "data/processed/ml/emsr314_2018_assessed_mask_audit.json"
OUT_CSV = ROOT / "reports/phase4/emsr314_2018_assessed_mask_cell_audit.csv"
OUT_MD = ROOT / "reports/phase4/EMSR314_2018_ASSESSED_MASK_AUDIT.md"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def union_geometry(frame: gpd.GeoDataFrame, name: str):
    geoms = frame.geometry.dropna()
    geoms = geoms[~geoms.is_empty]
    if geoms.empty:
        raise ValueError(f"{name} contains no usable geometries.")
    if (~geoms.is_valid).any():
        raise ValueError(f"{name} contains invalid geometries; repair/audit them first.")
    return geoms.union_all()


def read_vector(path: Path, description: str) -> gpd.GeoDataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Missing {description}: {path.relative_to(ROOT)}")
    frame = gpd.read_file(path)
    if frame.empty:
        raise ValueError(f"{description} is empty: {path.relative_to(ROOT)}")
    if frame.crs is None:
        raise ValueError(f"{description} has no CRS: {path.relative_to(ROOT)}")
    return frame


def read_flood_polygons() -> tuple[gpd.GeoDataFrame, str]:
    """Prefer the existing repaired layer; otherwise repair the original in memory."""
    repaired_path = PATHS["flood_polygons_repaired"]
    raw_path = PATHS["flood_polygons_raw"]
    if repaired_path.is_file():
        frame = gpd.read_file(repaired_path, layer="flood_polygons_repaired")
        source_description = str(repaired_path.relative_to(ROOT))
    elif raw_path.is_file():
        frame = gpd.read_file(raw_path)
        # The raw vector audit found invalid geometries. Repair only in memory;
        # never overwrite or otherwise modify the original evidence file.
        import shapely
        if (~frame.geometry.is_valid).any():
            frame.geometry = frame.geometry.map(
                lambda geom: shapely.make_valid(geom) if geom is not None and not geom.is_empty else geom
            )
        source_description = (
            str(raw_path.relative_to(ROOT)) + " (make_valid applied in memory to invalid geometries)"
        )
    else:
        raise FileNotFoundError(
            "Neither repaired nor raw EMSR314 flood polygons were found. Expected one of:\n"
            f"- {repaired_path.relative_to(ROOT)}\n- {raw_path.relative_to(ROOT)}"
        )
    if frame.empty or frame.crs is None:
        raise ValueError("EMSR314 flood polygon layer is empty or has no CRS.")
    if frame.geometry.isna().any() or frame.geometry.is_empty.any():
        raise ValueError("EMSR314 flood polygon layer contains null or empty geometries.")
    if (~frame.geometry.is_valid).any():
        raise ValueError("One or more flood geometries remain invalid after repair.")
    return frame, source_description


def pct(numerator: float, denominator: float) -> float:
    return 100.0 * numerator / denominator if denominator > 0 else float("nan")


def main() -> int:
    print("Repository:", ROOT)
    required_paths = ("aoi", "image_footprints", "grid")
    for key in required_paths:
        path = PATHS[key]
        if not path.is_file():
            raise FileNotFoundError(f"Required {key} input is missing: {path.relative_to(ROOT)}")

    aoi_gdf = read_vector(PATHS["aoi"], "EMSR314 analysis AOI")
    footprint_gdf = read_vector(PATHS["image_footprints"], "EMSR314 image-footprint layer")
    flood_gdf, flood_source_description = read_flood_polygons()
    grid_gdf = read_vector(PATHS["grid"], "100 m candidate grid")

    required_footprint_fields = {"obj_type", "or_src_id"}
    if not required_footprint_fields.issubset(footprint_gdf.columns):
        raise ValueError(
            "Image-footprint layer must contain obj_type and or_src_id; found "
            f"{list(footprint_gdf.columns)}"
        )
    if "dmg_src_id" not in flood_gdf.columns:
        raise ValueError("Flood polygons do not contain dmg_src_id.")
    if "cell_id" not in grid_gdf.columns:
        raise ValueError("100 m grid does not contain cell_id.")

    # Reproject every layer to the established metric modelling CRS.
    aoi_gdf = aoi_gdf.to_crs(CRS)
    footprint_gdf = footprint_gdf.to_crs(CRS)
    flood_gdf = flood_gdf.to_crs(CRS)
    grid_gdf = grid_gdf.to_crs(CRS)

    aoi = union_geometry(aoi_gdf, "EMSR314 analysis AOI")
    source_footprints = footprint_gdf.loc[
        footprint_gdf["or_src_id"].astype(str).str.strip().eq(SOURCE_ID)
    ].copy()
    if source_footprints.empty:
        raise ValueError("No image-footprint records link to COSMO-SkyMed source ID 2.")

    obj_type = source_footprints["obj_type"].astype(str).str.strip().str.lower()
    image_rows = source_footprints.loc[obj_type.eq("image footprint")]
    not_analysed_rows = source_footprints.loc[~obj_type.eq("image footprint")]
    if image_rows.empty:
        raise ValueError("No Image Footprint polygon exists for COSMO-SkyMed source ID 2.")
    if not_analysed_rows.empty:
        raise ValueError("No Not Analysed polygon exists for COSMO-SkyMed source ID 2; do not infer coverage.")

    image_union = union_geometry(image_rows, "COSMO-SkyMed image footprint")
    not_analysed_union = union_geometry(not_analysed_rows, "COSMO-SkyMed not-analysed area")

    # The AOI is the mapped analysis extent. Only the image-covered part not
    # explicitly marked Not Analysed is eligible to support a dry assessment.
    image_inside_aoi = aoi.intersection(image_union)
    not_analysed_inside_aoi = aoi.intersection(not_analysed_union)
    coverage_union = image_union.union(not_analysed_union)
    unclassified_gap = aoi.difference(coverage_union)
    assessed_mask = image_inside_aoi.difference(not_analysed_union)

    aoi_area = float(aoi.area)
    image_coverage_pct = pct(float(image_inside_aoi.area), aoi_area)
    not_analysed_pct = pct(float(not_analysed_inside_aoi.area), aoi_area)
    gap_pct = pct(float(unclassified_gap.area), aoi_area)
    assessed_mask_pct = pct(float(assessed_mask.area), aoi_area)

    # Verify polygon lineage and quantify any observed-event geometry outside
    # the derived assessed mask before generating cell labels.
    flood_source_ids = set(flood_gdf["dmg_src_id"].astype(str).str.strip().unique())
    if flood_source_ids != {SOURCE_ID}:
        raise ValueError(f"Expected every flood polygon to have dmg_src_id=2; found {sorted(flood_source_ids)}")
    if len(flood_gdf) != 1509:
        raise ValueError(f"Expected 1,509 repaired flood polygons; found {len(flood_gdf):,}")
    flood_union = union_geometry(flood_gdf, "repaired COSMO-SkyMed observed-event polygons")
    flood_outside_mask = flood_union.difference(assessed_mask)
    flood_outside_mask_pct = pct(float(flood_outside_mask.area), float(flood_union.area))
    flood_in_mask = flood_union.intersection(assessed_mask)

    # Compute cell-wise coverage and mapped-flood overlap. These are candidate
    # labels only until the geometric coverage checks below pass and are reviewed.
    cells = grid_gdf[["cell_id", "geometry"]].copy()
    cells["assessed_coverage_pct"] = (
        cells.geometry.intersection(assessed_mask).area / cells.geometry.area * 100.0
    ).clip(0, 100).round(6)
    cells["flood_overlap_pct"] = (
        cells.geometry.intersection(flood_in_mask).area / cells.geometry.area * 100.0
    ).clip(0, 100).round(6)

    for threshold in POSITIVE_THRESHOLDS:
        suffix = int(round(threshold * 100))
        cells[f"positive_candidate_{suffix}pct"] = cells["flood_overlap_pct"] >= threshold * 100.0

    cells["negative_candidate_90pct"] = (
        cells["assessed_coverage_pct"].ge(NEGATIVE_COVERAGE_THRESHOLD * 100.0)
        & cells["flood_overlap_pct"].le(1e-9)
    )
    cells["label_state_at_10pct"] = np.select(
        [
            cells["flood_overlap_pct"].ge(10.0),
            cells["negative_candidate_90pct"],
        ],
        ["POSITIVE_CANDIDATE", "ASSESSED_NOT_FLOODED_CANDIDATE"],
        default="UNKNOWN",
    )

    # Geometry-level acceptance conditions. A material unclassified AOI gap or
    # mapped flood outside the valid observation area prevents label promotion.
    geometry_checks = {
        "cosmo_source_id_2_present": True,
        "image_footprint_present": not image_rows.empty,
        "not_analysed_polygon_present": not not_analysed_rows.empty,
        "aoi_covered_by_image_or_explicit_not_analysed_area": gap_pct <= GEOMETRY_TOLERANCE_PCT,
        "mapped_flood_extent_inside_assessed_mask": flood_outside_mask_pct <= GEOMETRY_TOLERANCE_PCT,
        "valid_assessed_area_nonzero": assessed_mask.area > 0,
    }
    mask_audit_pass = all(geometry_checks.values())

    status_counts = cells["label_state_at_10pct"].value_counts().to_dict()
    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "GEOMETRY_AUDIT_PASS_CANDIDATE_MASK_READY_FOR_REVIEW" if mask_audit_pass else "GEOMETRY_AUDIT_BLOCKED",
        "interpretation": (
            "This report tests the EMSR314 assessed-area interpretation. It does not by itself "
            "change the official Task 7 labels or the Phase 4 readiness gate."
        ),
        "crs": CRS,
        "event_id": "LOKOJA_FLOOD_2018",
        "target_observation_time_utc": "2018-09-20T05:25:00+00:00",
        "hypothetical_prediction_time_utc": "2018-09-17T05:25:00+00:00",
        "prediction_time_status": "HYPOTHETICAL_BACK_CALCULATED_NOT_AN_OBSERVED_OPERATIONAL_ISSUE_TIME",
        "source_id": SOURCE_ID,
        "source_name": "COSMO-SkyMed",
        "source_footprint_records": len(source_footprints),
        "image_footprint_records": len(image_rows),
        "not_analysed_records": len(not_analysed_rows),
        "aoi_area_km2": round(aoi_area / 1_000_000.0, 6),
        "image_coverage_pct_of_aoi": round(image_coverage_pct, 6),
        "explicit_not_analysed_pct_of_aoi": round(not_analysed_pct, 6),
        "unclassified_aoi_gap_pct": round(gap_pct, 6),
        "derived_assessed_mask_pct_of_aoi": round(assessed_mask_pct, 6),
        "flood_polygon_count": len(flood_gdf),
        "flood_polygon_input": flood_source_description,
        "flood_area_outside_assessed_mask_pct": round(flood_outside_mask_pct, 6),
        "grid_rows": len(cells),
        "positive_candidates_5pct": int(cells["positive_candidate_5pct"].sum()),
        "positive_candidates_10pct": int(cells["positive_candidate_10pct"].sum()),
        "positive_candidates_25pct": int(cells["positive_candidate_25pct"].sum()),
        "assessed_not_flooded_candidates_90pct": int(cells["negative_candidate_90pct"].sum()),
        "unknown_at_10pct": int((cells["label_state_at_10pct"] == "UNKNOWN").sum()),
        "label_state_counts_at_10pct": {str(k): int(v) for k, v in status_counts.items()},
        "geometry_checks": geometry_checks,
        "tolerance_pct": GEOMETRY_TOLERANCE_PCT,
        "input_sha256": {
            "aoi": sha256(PATHS["aoi"]),
            "image_footprints": sha256(PATHS["image_footprints"]),
            "flood_polygons": sha256(
                PATHS["flood_polygons_repaired"]
                if PATHS["flood_polygons_repaired"].is_file()
                else PATHS["flood_polygons_raw"]
            ),
            "grid": sha256(PATHS["grid"]),
        },
        "outputs": {
            "cell_audit_csv": str(OUT_CSV.relative_to(ROOT)),
            "report_markdown": str(OUT_MD.relative_to(ROOT)),
            "mask_geometry": "Not exported; this script is a non-mutating audit.",
        },
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    cells.drop(columns="geometry").to_csv(OUT_CSV, index=False)

    lines = [
        "# EMSR314 2018 Assessed-Mask Audit", "",
        f"**Status:** `{summary['status']}`", "",
        "## Coverage geometry", "",
        f"- AOI area: **{summary['aoi_area_km2']:.3f} km²**",
        f"- COSMO-SkyMed image footprint coverage: **{summary['image_coverage_pct_of_aoi']:.3f}%**",
        f"- Explicit Not Analysed coverage: **{summary['explicit_not_analysed_pct_of_aoi']:.3f}%**",
        f"- Unclassified AOI gap: **{summary['unclassified_aoi_gap_pct']:.3f}%**",
        f"- Derived assessed mask: **{summary['derived_assessed_mask_pct_of_aoi']:.3f}%**",
        f"- Flood polygon area outside derived mask: **{summary['flood_area_outside_assessed_mask_pct']:.6f}%**",
        f"- Flood polygon source: `{summary['flood_polygon_input']}`", "",
        "## Cell audit", "",
        f"- Grid cells: **{summary['grid_rows']:,}**",
        f"- Positive candidates (5% / 10% / 25% overlap): **{summary['positive_candidates_5pct']:,} / {summary['positive_candidates_10pct']:,} / {summary['positive_candidates_25pct']:,}**",
        f"- Assessed-not-flooded candidates (at least 90% coverage): **{summary['assessed_not_flooded_candidates_90pct']:,}**",
        f"- Unknown at 10% threshold: **{summary['unknown_at_10pct']:,}**", "",
        "## Geometry checks", "",
    ]
    for key, passed in geometry_checks.items():
        lines.append(f"- {'PASS' if passed else 'FAIL'} — `{key}`")
    lines += [
        "", "## Interpretation", "",
        "The derived mask is the overlap of the EMSR314 AOI with the COSMO-SkyMed image footprint, excluding areas explicitly marked Not Analysed. "
        "A candidate dry label is retained only when at least 90% of the cell is in that assessed mask and the cell has no mapped flood overlap. "
        "These labels are candidates until the geometry checks pass and the product interpretation is accepted in the project evidence register. "
        "The 17 September 2018 prediction time remains hypothetical; it is not an observed operational forecast issuance.", "",
        "## Reproducibility", "", "```bash",
        "python scripts/phase3/18_assess_emsr314_assessment_mask.py", "```", "",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    print("\nEMSR314 ASSESSED-MASK AUDIT")
    print("Status:", summary["status"])
    print("Image coverage / no-data / unclassified gap:",
          f"{image_coverage_pct:.3f}% / {not_analysed_pct:.3f}% / {gap_pct:.3f}%")
    print("Flood area outside assessed mask:", f"{flood_outside_mask_pct:.6f}%")
    print("Positive candidates at 5%, 10%, 25%:",
          f"{summary['positive_candidates_5pct']:,} / {summary['positive_candidates_10pct']:,} / {summary['positive_candidates_25pct']:,}")
    print("Assessed-not-flooded candidates (90% coverage):",
          f"{summary['assessed_not_flooded_candidates_90pct']:,}")
    print("Outputs:")
    print("-", OUT_JSON.relative_to(ROOT))
    print("-", OUT_CSV.relative_to(ROOT))
    print("-", OUT_MD.relative_to(ROOT))
    return 0 if mask_audit_pass else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
