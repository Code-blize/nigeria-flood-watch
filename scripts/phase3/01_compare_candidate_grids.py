from pathlib import Path
import math

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

# Run from the repository root:
# python scripts/phase3/01_compare_candidate_grids.py

CRS = "EPSG:32632"
LGA_PATH = Path("data/processed/lokoja_lga_boundary.geojson")
EVENT_AOI_PATH = Path("data/processed/lokoja_local_analysis_extent.geojson")
FLOOD_2018_PATH = Path("data/processed/lokoja_2018_flood_extent.geojson")
OUTPUT_DIR = Path("data/processed/ml/candidate_grids")


def load_union(path: Path, label: str):
    if not path.exists():
        raise FileNotFoundError(f"{label} not found: {path}")

    layer = gpd.read_file(path)
    if layer.empty:
        raise ValueError(f"{label} is empty: {path}")
    if layer.crs is None:
        raise ValueError(f"{label} has no CRS: {path}")

    layer = layer.to_crs(CRS)
    geometries = layer.geometry.dropna()
    geometries = geometries[~geometries.is_empty]

    if geometries.empty:
        raise ValueError(f"{label} has no usable geometries: {path}")

    invalid_count = int((~geometries.is_valid).sum())
    if invalid_count:
        raise ValueError(
            f"{label} contains {invalid_count} invalid geometries. "
            "Stop and inspect these before grid comparison; raw data were not changed."
        )

    return geometries.union_all()


def build_candidate_grid(size_m: int, lga, event_aoi, flood_2018):
    minx, miny, maxx, maxy = lga.bounds

    # Snap the grid origin to multiples of the cell size in EPSG:32632.
    x0 = math.floor(minx / size_m) * size_m
    y0 = math.floor(miny / size_m) * size_m
    x1 = math.ceil(maxx / size_m) * size_m
    y1 = math.ceil(maxy / size_m) * size_m

    records = []
    geometries = []

    for row, y in enumerate(range(y0, y1, size_m)):
        for col, x in enumerate(range(x0, x1, size_m)):
            geom = box(x, y, x + size_m, y + size_m)
            if geom.intersects(lga):
                records.append({
                    "cell_id": f"g{size_m}_r{row:05d}_c{col:05d}",
                    "row": row,
                    "col": col,
                    "cell_size_m": size_m,
                    "grid_origin_x": x0,
                    "grid_origin_y": y0,
                })
                geometries.append(geom)

    grid = gpd.GeoDataFrame(records, geometry=geometries, crs=CRS)

    # These are coverage/overlap diagnostics only, NOT flood labels.
    cell_area = float(size_m * size_m)
    grid["lga_cover_pct"] = (
        grid.geometry.intersection(lga).area / cell_area * 100
    ).round(3)
    grid["event_aoi_cover_pct"] = (
        grid.geometry.intersection(event_aoi).area / cell_area * 100
    ).round(3)
    grid["flood2018_overlap_pct"] = (
        grid.geometry.intersection(flood_2018).area / cell_area * 100
    ).round(3)

    summary = {
        "grid_size_m": size_m,
        "candidate_cells_intersecting_lga": len(grid),
        "cells_at_least_50pct_in_lga": int((grid["lga_cover_pct"] >= 50).sum()),
        "cells_intersecting_2018_event_aoi": int((grid["event_aoi_cover_pct"] > 0).sum()),
        "cells_overlapping_2018_flood_polygons": int((grid["flood2018_overlap_pct"] > 0).sum()),
        "cells_with_2018_flood_overlap_ge_10pct": int((grid["flood2018_overlap_pct"] >= 10).sum()),
        "median_lga_cover_pct": float(grid["lga_cover_pct"].median()),
        "grid_origin_x": x0,
        "grid_origin_y": y0,
        "crs": CRS,
    }

    output_path = OUTPUT_DIR / f"grid_{size_m}m.gpkg"
    grid.to_file(output_path, layer=f"grid_{size_m}m", driver="GPKG")
    print(f"Saved: {output_path}")
    print(summary)

    return summary


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    lga = load_union(LGA_PATH, "Lokoja LGA boundary")
    event_aoi = load_union(EVENT_AOI_PATH, "EMSR314 event AOI")
    flood_2018 = load_union(FLOOD_2018_PATH, "2018 observed flood polygons")

    print(f"CRS: {CRS}")
    print(f"LGA area: {lga.area / 1_000_000:,.2f} km²")
    print(f"EMSR314 AOI area: {event_aoi.area / 1_000_000:,.2f} km²")
    print("Creating candidate grids. Flood overlap is a coverage check, not a dry/wet label.")

    summaries = [
        build_candidate_grid(100, lga, event_aoi, flood_2018),
        build_candidate_grid(250, lga, event_aoi, flood_2018),
    ]

    summary_path = OUTPUT_DIR / "candidate_grid_comparison.csv"
    pd.DataFrame(summaries).to_csv(summary_path, index=False)
    print(f"\nComparison table: {summary_path}")
    print(pd.DataFrame(summaries).to_string(index=False))


if __name__ == "__main__":
    main()
