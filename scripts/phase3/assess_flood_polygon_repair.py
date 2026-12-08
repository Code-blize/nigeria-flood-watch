from pathlib import Path
import geopandas as gpd
import pandas as pd
import shapely
from shapely.ops import unary_union
from shapely.validation import explain_validity

try:
    from shapely import make_valid
except ImportError:
    from shapely.validation import make_valid

SOURCE = Path(
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp"
)
OUTPUT = Path(
    "data/processed/ml/flood_polygon_make_valid_dry_run.csv"
)


def polygon_parts(geom):
    """Extract polygon components and count discarded non-polygon parts."""
    if geom is None or geom.is_empty:
        return [], 0
    if geom.geom_type == "Polygon":
        return [geom], 0
    if geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        polygons, non_polygons = [], 0
        for part in geom.geoms:
            found, other_count = polygon_parts(part)
            polygons.extend(found)
            non_polygons += other_count
        return polygons, non_polygons
    return [], 1


def main():
    if not SOURCE.is_file():
        raise FileNotFoundError(f"Flood polygon source not found: {SOURCE}")

    source = gpd.read_file(SOURCE).reset_index(drop=True)
    projected = source.to_crs("EPSG:32632").reset_index(drop=True)
    records = []

    for i, original in enumerate(source.geometry):
        original_valid = (
            original is not None and not original.is_empty and original.is_valid
        )
        reason = (
            "Valid" if original_valid else
            "NULL_OR_EMPTY" if original is None or original.is_empty else
            explain_validity(original)
        )
        original_area = float(projected.geometry.iloc[i].area)

        candidate = original if original_valid else make_valid(original)
        parts, non_polygon_count = polygon_parts(candidate)

        repaired = None
        if parts:
            repaired = parts[0] if len(parts) == 1 else unary_union(parts)

        if repaired is None or repaired.is_empty:
            repaired_type = "NO_POLYGONAL_COMPONENT"
            repaired_valid = False
            repaired_area = None
        else:
            repaired_type = repaired.geom_type
            repaired_valid = bool(repaired.is_valid)
            repaired_area = float(
                gpd.GeoSeries([repaired], crs=source.crs)
                .to_crs("EPSG:32632")
                .iloc[0]
                .area
            )

        area_diff = (
            repaired_area - original_area
            if repaired_area is not None else None
        )
        abs_diff_pct = (
            abs(area_diff) / original_area * 100
            if area_diff is not None and original_area > 0 else None
        )

        records.append({
            "source_feature_index": i,
            "original_geometry_type": (
                original.geom_type if original is not None else "NULL"
            ),
            "original_valid": original_valid,
            "original_validity_reason": reason,
            "make_valid_result_type": candidate.geom_type,
            "repaired_geometry_type": repaired_type,
            "polygon_part_count": len(parts),
            "non_polygon_component_count": non_polygon_count,
            "repaired_valid": repaired_valid,
            "original_area_m2": original_area,
            "repaired_area_m2": repaired_area,
            "area_difference_m2": area_diff,
            "absolute_area_difference_pct": abs_diff_pct,
        })

    audit = pd.DataFrame(records)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    audit.to_csv(OUTPUT, index=False)

    originally_invalid = audit.loc[~audit["original_valid"]]
    no_polygon = audit["repaired_geometry_type"].eq("NO_POLYGONAL_COMPONENT")

    print("MAKE_VALID DRY-RUN RESULTS")
    print("Shapely version:", shapely.__version__)
    print("Original features:", len(source))
    print("Originally invalid:", len(originally_invalid))
    print("Repaired and valid:", int(audit["repaired_valid"].sum()))
    print("Features with no polygonal output:", int(no_polygon.sum()))
    print("Features still invalid:", int((~audit["repaired_valid"]).sum()))
    print(
        "Features with multiple polygon parts:",
        int((audit["polygon_part_count"] > 1).sum()),
    )
    print(
        "Total non-polygon components:",
        int(audit["non_polygon_component_count"].sum()),
    )

    print("\nRepaired geometry types:")
    print(audit["repaired_geometry_type"].value_counts().to_string())

    print("\nArea-change summary for originally invalid features:")
    cols = ["area_difference_m2", "absolute_area_difference_pct"]
    print(originally_invalid[cols].describe().to_string())

    print("\nLargest 10 relative area differences:")
    cols = [
        "source_feature_index", "original_validity_reason",
        "repaired_geometry_type", "polygon_part_count",
        "original_area_m2", "repaired_area_m2",
        "absolute_area_difference_pct",
    ]
    print(
        originally_invalid.nlargest(10, "absolute_area_difference_pct")[cols]
        .to_string(index=False)
    )

    print("\nDiagnostic CSV:", OUTPUT)
    print("Original shapefile was not modified.")
    print("No repaired geometry file was written.")


if __name__ == "__main__":
    main()
