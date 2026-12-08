#!/usr/bin/env python3
"""Join the existing seven-cell GloFAS spatial inventory to HydroBASINS UP_AREA.

This script deliberately does NOT rerun GloFAS grid extraction, point-in-polygon
intersections, or river overlays. It reuses the existing spatial-verification
inventory and the already-exported HydroBASINS attribute table.

Run from the repository root:
    python scripts/phase3/14_build_glofas_upstream_area_context.py

Expected inputs:
    data/processed/spatial_verification/lokoja_spatial_verification_inventory.csv
    data/processed/hydrobasins_combined_upstream_attributes_lokoja.csv

Output:
    data/processed/glofas/glofas_candidate_upstream_area_context.csv
"""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd


def find_repository_root(script_path: Path) -> Path:
    """Find the project root by its docs/ and data/ directories.

    This works whether the script is stored in scripts/phase3/ or was
    accidentally placed deeper under data/.
    """
    for candidate in (script_path.resolve().parent, *script_path.resolve().parents):
        if (candidate / "docs").is_dir() and (candidate / "data").is_dir():
            return candidate
    raise RuntimeError(
        "Could not locate the repository root. Expected a parent directory "
        "containing both 'docs' and 'data'. Save this script inside the "
        "nigeria-flood-watch repository and rerun it."
    )


ROOT = find_repository_root(Path(__file__))
SPATIAL_INVENTORY = (
    ROOT / "data/processed/spatial_verification/"
    "lokoja_spatial_verification_inventory.csv"
)
HYDROBASINS_ATTRIBUTES = (
    ROOT / "data/processed/"
    "hydrobasins_combined_upstream_attributes_lokoja.csv"
)
OUTPUT = (
    ROOT / "data/processed/glofas/"
    "glofas_candidate_upstream_area_context.csv"
)
EXPECTED_CELLS = [
    "cell_4", "cell_11", "cell_18", "cell_14",
    "cell_19", "cell_25", "cell_32",
]


def require_columns(frame: pd.DataFrame, required: set[str], label: str) -> None:
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValueError(f"{label} is missing required columns: {missing}")


def parse_single_hybas_id(value: object) -> str | None:
    """Return the sole point-intersecting basin ID; reject ambiguous matches."""
    if pd.isna(value) or str(value).strip() in {"", "None", "nan"}:
        return None
    values = [part.strip() for part in str(value).replace(";", "|").split("|")
              if part.strip() and part.strip() not in {"None", "nan"}]
    if len(values) > 1:
        raise ValueError(
            "A GloFAS point intersects more than one target HydroBASINS polygon; "
            f"review this cell rather than assigning one arbitrarily: {value}"
        )
    return values[0] if values else None


def main() -> int:
    for path in (SPATIAL_INVENTORY, HYDROBASINS_ATTRIBUTES):
        if not path.exists():
            raise FileNotFoundError(f"Required input not found: {path}")

    spatial = pd.read_csv(SPATIAL_INVENTORY, dtype={
        "cell": "string",
        "intersecting_hydrobasin_ids": "string",
    })
    basins = pd.read_csv(HYDROBASINS_ATTRIBUTES, dtype={
        "HYBAS_ID": "string",
        "NEXT_DOWN": "string",
        "MAIN_BAS": "string",
        "PFAF_ID": "string",
        "branch_name": "string",
        "network_role": "string",
    })

    require_columns(spatial, {
        "cell", "group", "latitude", "longitude", "inside_lga",
        "inside_local_aoi", "intersects_2018_flood",
        "nearest_named_hydrography", "nearest_hydrography_distance_m",
        "intersecting_hydrobasin_count", "intersecting_hydrobasin_ids",
    }, "GloFAS spatial inventory")
    require_columns(basins, {
        "HYBAS_ID", "NEXT_DOWN", "MAIN_BAS", "UP_AREA", "SUB_AREA",
        "PFAF_ID", "branch_name", "network_role",
    }, "HydroBASINS attributes")

    spatial["cell"] = spatial["cell"].astype("string")
    if len(spatial) != len(EXPECTED_CELLS):
        raise ValueError(
            f"Expected {len(EXPECTED_CELLS)} candidate cells, found {len(spatial)}"
        )
    if set(spatial["cell"].tolist()) != set(EXPECTED_CELLS):
        raise ValueError("The existing spatial inventory does not contain the expected seven cells.")

    # Target basin rows only: UP_AREA is copied from the HydroBASINS record
    # corresponding to the already-documented point-intersecting polygon.
    target_basins = basins.loc[
        basins["network_role"].eq("Target basin"),
        ["HYBAS_ID", "NEXT_DOWN", "MAIN_BAS", "UP_AREA", "SUB_AREA",
         "PFAF_ID", "branch_name"],
    ].copy()
    if target_basins["HYBAS_ID"].duplicated().any():
        raise ValueError("Duplicate target-basin IDs in HydroBASINS attributes.")

    spatial["matched_hybas_id"] = spatial["intersecting_hydrobasin_ids"].apply(
        parse_single_hybas_id
    )

    result = spatial.merge(
        target_basins,
        left_on="matched_hybas_id",
        right_on="HYBAS_ID",
        how="left",
        validate="many_to_one",
    )

    unmatched_with_id = result.loc[
        result["matched_hybas_id"].notna() & result["UP_AREA"].isna(), "cell"
    ].tolist()
    if unmatched_with_id:
        raise ValueError(
            "Point-intersecting target basin IDs are missing from the attribute table: "
            f"{unmatched_with_id}"
        )

    result["glofas_grid_resolution"] = "0.05° × 0.05°"
    result["approx_grid_spacing_km"] = 5.5
    result["up_area_units"] = "km2"
    result["sub_area_units"] = "km2"
    result["up_area_scope"] = (
        "HydroBASINS Level-6 target polygon UP_AREA; basin-level cumulative area, "
        "not an area measured for the individual GloFAS grid cell"
    )
    result["assignment_status"] = result["matched_hybas_id"].apply(
        lambda value: (
            "Assigned from existing point-in-polygon match"
            if pd.notna(value)
            else "Unassigned: no intersection in exported 297-feature network"
        )
    )
    result["interpretation_limit"] = result["matched_hybas_id"].apply(
        lambda value: (
            "Catchment context only; polygon intersection and UP_AREA do not prove "
            "the grid value is a river-specific discharge observation or establish "
            "flow-path connectivity"
            if pd.notna(value)
            else "No basin area assigned; absence from this exported network does not "
            "prove the point is outside the wider drainage system"
        )
    )

    result["_order"] = result["cell"].map({cell: i for i, cell in enumerate(EXPECTED_CELLS)})
    result = result.sort_values("_order").drop(columns="_order")

    columns = [
        "cell", "group", "latitude", "longitude", "glofas_grid_resolution",
        "approx_grid_spacing_km", "inside_lga", "inside_local_aoi",
        "intersects_2018_flood", "nearest_named_hydrography",
        "nearest_hydrography_distance_m", "intersecting_hydrobasin_count",
        "matched_hybas_id", "branch_name", "NEXT_DOWN", "MAIN_BAS",
        "PFAF_ID", "UP_AREA", "SUB_AREA", "up_area_units",
        "sub_area_units", "up_area_scope", "assignment_status",
        "interpretation_limit",
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    result[columns].to_csv(OUTPUT, index=False, na_rep="")

    assigned = int(result["UP_AREA"].notna().sum())
    unassigned = int(result["UP_AREA"].isna().sum())
    print("GloFAS upstream-area context created")
    print(f"Candidate cells: {len(result)}")
    print(f"Cells with target HydroBASINS UP_AREA context: {assigned}")
    print(f"Cells left unassigned: {unassigned}")
    print(f"Output: {OUTPUT.relative_to(ROOT)}")
    print("No grid extraction or spatial overlay was performed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # Clear and actionable terminal failure.
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
