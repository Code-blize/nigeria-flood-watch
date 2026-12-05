#!/usr/bin/env python3
"""
Compare local HydroRIVERS reaches with the four named Copernicus EMSR314
Niger/Benue hydrography polygons.

This is a spatial consistency audit, not proof of river identity or
centreline agreement. A zero distance means a HydroRIVERS line intersects
the Copernicus polygon.

Run from repository root:
    python scripts/phase3/06_compare_hydrorivers_copernicus.py
"""

from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

GRID_PATH = Path("data/processed/ml/candidate_grids/grid_100m.gpkg")
HYDRORIVERS_PATH = Path(
    "data/raw/hydrorivers/extracted/"
    "HydroRIVERS_v10_af_shp/HydroRIVERS_v10_af.shp"
)
COPERNICUS_PATH = Path(
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_hydrography_a.shp"
)
OUTPUT_DIR = Path("data/processed/ml")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_CRS = "EPSG:32632"
BUFFER_M = 5000
DISTANCE_THRESHOLDS_M = (100, 250, 500, 1000, 2000)


def main() -> None:
    for path in (GRID_PATH, HYDRORIVERS_PATH, COPERNICUS_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required input not found: {path}")

    grid = gpd.read_file(GRID_PATH).to_crs(TARGET_CRS)
    xmin, ymin, xmax, ymax = grid.total_bounds
    study_buffer = box(
        xmin - BUFFER_M,
        ymin - BUFFER_M,
        xmax + BUFFER_M,
        ymax + BUFFER_M,
    )
    bbox_wgs84 = gpd.GeoSeries(
        [study_buffer], crs=TARGET_CRS
    ).to_crs("EPSG:4326").total_bounds
    west, south, east, north = bbox_wgs84

    print("Reading HydroRIVERS local subset...")
    rivers = gpd.read_file(
        HYDRORIVERS_PATH,
        bbox=(west, south, east, north),
    )
    if rivers.empty:
        raise RuntimeError("No HydroRIVERS reaches found in the study buffer.")

    rivers = rivers.to_crs(TARGET_CRS)
    required_fields = {
        "HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM",
        "CATCH_SKM", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS", "ORD_FLOW",
    }
    missing = required_fields.difference(rivers.columns)
    if missing:
        raise ValueError(f"HydroRIVERS fields missing: {sorted(missing)}")

    named = gpd.read_file(COPERNICUS_PATH)
    named = named[
        named["name"].isin(["Niger", "Benue"])
        & (named["obj_type"] == "BH140-River")
    ].copy()
    named = named.to_crs(TARGET_CRS)

    if named.empty:
        raise RuntimeError("No named Niger/Benue river polygons found.")

    print("\nLOCAL NETWORK")
    print("HydroRIVERS reaches:", len(rivers))
    print("Unique MAIN_RIV identifiers:",
          rivers["MAIN_RIV"].nunique())
    print("Reach counts by MAIN_RIV:")
    print(rivers["MAIN_RIV"].value_counts().to_string())

    matched_rows = []
    summary_rows = []

    for cop_index, cop_row in named.iterrows():
        river_name = cop_row["name"]
        cop_geometry = cop_row.geometry

        distances = rivers.geometry.distance(cop_geometry)
        intersects = rivers.geometry.intersects(cop_geometry)
        overlap_lengths = rivers.geometry.intersection(cop_geometry).length

        temp = rivers.copy()
        temp["copernicus_feature_index"] = int(cop_index)
        temp["copernicus_river_name"] = river_name
        temp["distance_to_copernicus_polygon_m"] = distances
        temp["intersects_copernicus_polygon"] = intersects
        temp["line_length_inside_polygon_m"] = overlap_lengths

        for _, row in temp.iterrows():
            matched_rows.append({
                "copernicus_feature_index": int(cop_index),
                "copernicus_river_name": river_name,
                "HYRIV_ID": row["HYRIV_ID"],
                "MAIN_RIV": row["MAIN_RIV"],
                "NEXT_DOWN": row["NEXT_DOWN"],
                "LENGTH_KM": row["LENGTH_KM"],
                "CATCH_SKM": row["CATCH_SKM"],
                "DIS_AV_CMS": row["DIS_AV_CMS"],
                "ORD_STRA": row["ORD_STRA"],
                "ORD_CLAS": row["ORD_CLAS"],
                "ORD_FLOW": row["ORD_FLOW"],
                "distance_to_copernicus_polygon_m": row[
                    "distance_to_copernicus_polygon_m"
                ],
                "intersects_copernicus_polygon": bool(
                    row["intersects_copernicus_polygon"]
                ),
                "line_length_inside_polygon_m": row[
                    "line_length_inside_polygon_m"
                ],
            })

        ordered = temp.sort_values(
            ["distance_to_copernicus_polygon_m", "HYRIV_ID"]
        )

        summary = {
            "copernicus_feature_index": int(cop_index),
            "river_name": river_name,
            "copernicus_geometry_type": cop_geometry.geom_type,
            "hydrorivers_reaches_compared": len(rivers),
            "nearest_hydrorivers_distance_m": float(distances.min()),
            "intersecting_hydrorivers_reaches": int(intersects.sum()),
            "total_line_length_inside_polygon_m": float(
                overlap_lengths.sum()
            ),
            "unique_main_river_ids_intersecting": int(
                rivers.loc[intersects, "MAIN_RIV"].nunique()
            ),
            "intersecting_MAIN_RIV_ids": ";".join(
                str(v) for v in sorted(
                    rivers.loc[intersects, "MAIN_RIV"].dropna().unique()
                )
            ),
        }

        for threshold in DISTANCE_THRESHOLDS_M:
            summary[f"reaches_within_{threshold}m"] = int(
                (distances <= threshold).sum()
            )

        intersecting = rivers.loc[intersects]
        summary["intersecting_HYRIV_IDs"] = ";".join(
            str(v) for v in intersecting["HYRIV_ID"].tolist()
        )

        summary_rows.append(summary)

        print("\n" + "=" * 65)
        print(f"COPERNICUS FEATURE {cop_index}: {river_name}")
        print("Geometry:", cop_geometry.geom_type)
        print("Nearest HydroRIVERS distance (m):",
              round(float(distances.min()), 3))
        print("Intersecting HydroRIVERS reaches:", int(intersects.sum()))
        print("Intersecting MAIN_RIV IDs:",
              summary["intersecting_MAIN_RIV_ids"])
        for threshold in DISTANCE_THRESHOLDS_M:
            print(
                f"Reaches within {threshold} m: "
                f"{summary[f'reaches_within_{threshold}m']}"
            )

        columns = [
            "HYRIV_ID", "MAIN_RIV", "NEXT_DOWN", "LENGTH_KM",
            "CATCH_SKM", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS",
            "ORD_FLOW", "distance_to_copernicus_polygon_m",
            "intersects_copernicus_polygon",
            "line_length_inside_polygon_m",
        ]
        print("\nClosest 10 reaches:")
        print(ordered[columns].head(10).round(3).to_string(index=False))

        if not intersecting.empty:
            print("\nReaches actually intersecting this polygon:")
            print(
                intersecting[
                    ["HYRIV_ID", "MAIN_RIV", "NEXT_DOWN",
                     "LENGTH_KM", "ORD_STRA", "ORD_CLAS", "ORD_FLOW"]
                ].to_string(index=False)
            )

    comparison_path = (
        OUTPUT_DIR / "hydrorivers_copernicus_feature_comparison.csv"
    )
    summary_path = (
        OUTPUT_DIR / "hydrorivers_copernicus_feature_summary.csv"
    )

    pd.DataFrame(matched_rows).to_csv(comparison_path, index=False)
    pd.DataFrame(summary_rows).to_csv(summary_path, index=False)

    print("\nAUDIT OUTPUTS")
    print(comparison_path)
    print(summary_path)
    print(
        "\nInterpretation: intersections establish spatial overlap with "
        "Copernicus river polygons only; they do not independently establish "
        "river identity or centreline accuracy."
    )


if __name__ == "__main__":
    main()
