#!/usr/bin/env python3
"""
Recheck HydroRIVERS against all named Copernicus Niger/Benue polygons using
an expanded extraction window.

The earlier comparison selected HydroRIVERS only within a 5 km grid buffer.
Some named Copernicus polygons lay outside that window, making their nearest
distances incomplete. This script builds a window around both the candidate
grid and all named river polygons before measuring distances.

Run from repository root:
    python scripts/phase3/07_recheck_hydrorivers_expanded_extent.py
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

CRS_METRIC = "EPSG:32632"
EXPANSION_BUFFER_M = 10000
DISTANCE_THRESHOLDS_M = (100, 250, 500, 1000, 2000, 5000, 10000)


def main() -> None:
    for path in (GRID_PATH, HYDRORIVERS_PATH, COPERNICUS_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required input missing: {path}")

    grid = gpd.read_file(GRID_PATH).to_crs(CRS_METRIC)
    grid_union = grid.geometry.union_all()
    grid_bounds = grid.total_bounds
    grid_box = box(*grid_bounds).buffer(5000)

    cop = gpd.read_file(COPERNICUS_PATH)
    cop = cop[
        cop["name"].isin(["Niger", "Benue"])
        & (cop["obj_type"] == "BH140-River")
    ].copy().to_crs(CRS_METRIC)

    if cop.empty:
        raise RuntimeError("No named Copernicus Niger/Benue river polygons.")

    # Include the full named Copernicus polygons and the grid area, then add
    # a 10 km margin so nearby reaches outside either source extent are seen.
    combined = grid_box.union(cop.geometry.union_all())
    query_area = combined.envelope.buffer(EXPANSION_BUFFER_M)

    query_bbox = gpd.GeoSeries(
        [query_area], crs=CRS_METRIC
    ).to_crs("EPSG:4326").total_bounds
    west, south, east, north = query_bbox

    print("=== EXPANDED EXTRACTION WINDOW ===")
    print("WGS84 bbox:", tuple(float(v) for v in query_bbox))
    print("Expansion buffer around combined extent:", EXPANSION_BUFFER_M, "m")

    rivers = gpd.read_file(
        HYDRORIVERS_PATH,
        bbox=(west, south, east, north),
    )
    if rivers.empty:
        raise RuntimeError("No HydroRIVERS reaches found in expanded window.")

    rivers = rivers.to_crs(CRS_METRIC)

    print("\n=== EXPANDED LOCAL HYDRORIVERS NETWORK ===")
    print("Reach count:", len(rivers))
    print("Unique HYRIV_ID:", rivers["HYRIV_ID"].nunique())
    print("Unique MAIN_RIV:", rivers["MAIN_RIV"].nunique())
    print("MAIN_RIV counts:")
    print(rivers["MAIN_RIV"].value_counts().to_string())

    print("\n=== NETWORK GROUP RELATION TO GRID ===")
    group_rows = []
    for main_id, group in rivers.groupby("MAIN_RIV"):
        intersects_grid = group.geometry.intersects(grid_union)
        distances = group.geometry.distance(grid_union)
        row = {
            "MAIN_RIV": int(main_id),
            "reach_count": int(len(group)),
            "sum_LENGTH_KM_attribute": float(group["LENGTH_KM"].sum()),
            "reaches_intersecting_100m_grid": int(intersects_grid.sum()),
            "nearest_distance_to_grid_m": float(distances.min()),
            "reaches_within_1000m_of_grid": int((distances <= 1000).sum()),
            "reaches_within_5000m_of_grid": int((distances <= 5000).sum()),
        }
        group_rows.append(row)
        print(
            f"MAIN_RIV {main_id}: {row['reach_count']} reaches; "
            f"grid intersections={row['reaches_intersecting_100m_grid']}; "
            f"nearest grid distance={row['nearest_distance_to_grid_m']:.1f} m"
        )

    comparison_rows = []
    summary_rows = []

    print("\n=== COMPARISON WITH EACH COPERNICUS RIVER POLYGON ===")
    for cop_index, feature in cop.iterrows():
        distances = rivers.geometry.distance(feature.geometry)
        intersects = rivers.geometry.intersects(feature.geometry)
        ordered = rivers.assign(
            distance_to_copernicus_polygon_m=distances,
            intersects_copernicus_polygon=intersects,
        ).sort_values(
            ["distance_to_copernicus_polygon_m", "HYRIV_ID"]
        )

        summary = {
            "copernicus_feature_index": int(cop_index),
            "river_name": feature["name"],
            "polygon_area_km2": float(feature.geometry.area / 1e6),
            "nearest_HydroRIVERS_distance_m": float(distances.min()),
            "intersecting_HydroRIVERS_reaches": int(intersects.sum()),
            "intersecting_MAIN_RIV_ids": ";".join(
                str(int(v)) for v in sorted(
                    rivers.loc[intersects, "MAIN_RIV"].dropna().unique()
                )
            ),
        }
        for threshold in DISTANCE_THRESHOLDS_M:
            summary[f"reaches_within_{threshold}m"] = int(
                (distances <= threshold).sum()
            )
        summary_rows.append(summary)

        print(
            f"\nFeature {cop_index}: {feature['name']} "
            f"(polygon area {summary['polygon_area_km2']:.3f} km2)"
        )
        print(
            "Nearest HydroRIVERS distance:",
            f"{summary['nearest_HydroRIVERS_distance_m']:.1f} m",
        )
        print("Intersecting reaches:", int(intersects.sum()))
        print("Intersecting MAIN_RIV IDs:",
              summary["intersecting_MAIN_RIV_ids"] or "None")
        for threshold in DISTANCE_THRESHOLDS_M:
            print(
                f"Reaches within {threshold} m:",
                summary[f"reaches_within_{threshold}m"],
            )

        print("Closest 5 reaches:")
        columns = [
            "HYRIV_ID", "MAIN_RIV", "NEXT_DOWN", "LENGTH_KM",
            "CATCH_SKM", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS",
            "ORD_FLOW", "distance_to_copernicus_polygon_m",
        ]
        print(ordered[columns].head(5).round(2).to_string(index=False))

        for _, reach in ordered.iterrows():
            comparison_rows.append({
                "copernicus_feature_index": int(cop_index),
                "copernicus_river_name": feature["name"],
                "HYRIV_ID": int(reach["HYRIV_ID"]),
                "MAIN_RIV": int(reach["MAIN_RIV"]),
                "NEXT_DOWN": int(reach["NEXT_DOWN"]),
                "LENGTH_KM": float(reach["LENGTH_KM"]),
                "CATCH_SKM": float(reach["CATCH_SKM"]),
                "DIS_AV_CMS": float(reach["DIS_AV_CMS"]),
                "ORD_STRA": int(reach["ORD_STRA"]),
                "ORD_CLAS": int(reach["ORD_CLAS"]),
                "ORD_FLOW": int(reach["ORD_FLOW"]),
                "distance_to_copernicus_polygon_m": float(
                    reach["distance_to_copernicus_polygon_m"]
                ),
                "intersects_copernicus_polygon": bool(
                    reach["intersects_copernicus_polygon"]
                ),
            })

    comparison_path = (
        OUTPUT_DIR / "hydrorivers_copernicus_expanded_comparison.csv"
    )
    feature_summary_path = (
        OUTPUT_DIR / "hydrorivers_copernicus_expanded_summary.csv"
    )
    network_summary_path = (
        OUTPUT_DIR / "hydrorivers_expanded_network_summary.csv"
    )

    pd.DataFrame(comparison_rows).to_csv(comparison_path, index=False)
    pd.DataFrame(summary_rows).to_csv(feature_summary_path, index=False)
    pd.DataFrame(group_rows).to_csv(network_summary_path, index=False)

    print("\n=== OUTPUTS ===")
    print(comparison_path)
    print(feature_summary_path)
    print(network_summary_path)
    print(
        "\nCaution: distance is measured to Copernicus event-product river "
        "polygons. It is a spatial consistency check, not proof of channel "
        "identity or centreline positional accuracy."
    )


if __name__ == "__main__":
    main()
